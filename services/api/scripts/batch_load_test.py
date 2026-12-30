"""Load test for batch extraction: growing batches through the real queue (#23).

For every size it generates that many different PDFs, uploads them, creates a batch
and presses "run" through the API. Separate worker processes take the jobs from Redis.
Then it checks that every paper has exactly one saved result and reports the speed,
retries and failures. In the last (largest) batch all workers can be killed halfway.

One paper per batch is a blank page. It must fail alone and not stop the others.

Needs PostgreSQL (DATABASE_URL, migrations applied) and Redis (REDIS_URL). It deletes
only the records it created; still, prefer a separate test database. From services/api:

    # queue, database and recovery, with a fake model (0.5 s per paper)
    python -m scripts.batch_load_test --sizes 20 35 60 --workers 4 --crash --out load.json
    # real speed, with local Qwen
    python -m scripts.batch_load_test --real --sizes 20 --out load-qwen.json
    # kill the workers and let the recovery process resume the batch
    python -m scripts.batch_load_test --sizes 60 --workers 4 --crash --auto-recover
"""

import argparse
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pymupdf
from app.extraction.evaluation import GoldExtraction, evaluate, summarize

from scripts.extraction_eval import FIELDS

MODELS = ["AlphaNet", "BetaNet", "GammaNet", "DeltaNet", "OmegaNet", "SigmaNet", "ZetaNet"]
DATASETS = ["StreetSigns", "BirdSongs", "FilmNotes", "CityMaps", "SoilTypes"]
OPTIMIZERS = ["Adam", "SGD", "RMSprop"]
TASKS = ["image classification", "sound classification", "text classification"]
RESULT = re.compile(r"(\w+) reaches ([\d.]+%) accuracy on the (\w+) dataset\.")


# --- papers ------------------------------------------------------------------

def paper_facts(number: int) -> dict:
    """Invented facts of paper `number`: two results, different from its neighbours."""
    rows = [(MODELS[(number + k) % len(MODELS)], DATASETS[number % len(DATASETS)],
             f"{60 + (number * 7 + k * 11) % 39}.{number % 9 + 1}%") for k in range(2)]
    return {"task": TASKS[number % 3], "optimizer": OPTIMIZERS[number % 3], "rows": rows}


def paper_text(number: int, run: str) -> str:
    facts = paper_facts(number)
    results = "\n".join(f"{m} reaches {a} accuracy on the {d} dataset." for m, d, a in facts["rows"])
    return (f"Technical Report {run}-{number}\n\n1. Task\nWe study {facts['task']}.\n\n"
            f"2. Setup\nBoth models are trained with the {facts['optimizer']} optimizer.\n\n"
            f"3. Results\n{results}\n\n4. Conclusion\nThe two models make different mistakes.")


def pdf_bytes(text: str, title: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    if text:
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 790), text, fontsize=11, fontname="helv")
    document.set_metadata({"title": title})  # keeps blank pages different from each other
    return document.tobytes()


def answer_key(number: int) -> GoldExtraction:
    def answer(value, match="equal"):
        return {"value": value, "match": match, "page": 1, "evidence": value}

    facts = paper_facts(number)
    return GoldExtraction.model_validate({
        "paper": f"paper {number}", "title": "generated", "labelled_by": "generator",
        "labelled_on": "generated",
        "paper_answers": {"task": answer(facts["task"], "contains"),
                          "optimizer": answer(facts["optimizer"])},
        "experiments": [{"model": answer(m), "dataset": answer(d), "accuracy": answer(a)}
                        for m, d, a in facts["rows"]]})


# --- workers -----------------------------------------------------------------

class FakeModel:
    """Reads the answers from the generated text. Every tenth paper first gets an error."""

    model_name = "fake-load-test"
    timeout = 60

    def __init__(self, seconds: float):
        self.seconds, self.refused = seconds, set()

    def chat_json(self, system, user, schema):
        from app.llm.ollama import LLMUnavailableError

        number = re.search(r"Technical Report \w+-(\d+)", user).group(1)
        if int(number) % 10 == 9 and number not in self.refused:
            self.refused.add(number)
            raise LLMUnavailableError("Simulated: Ollama is busy.")
        time.sleep(self.seconds)

        def answer(value, quote):
            return {"status": "reported", "value": value,
                    "evidence": [{"passage_id": "P1", "quote": quote}]}

        task = re.search(r"We study ([\w ]+)\.", user)
        optimizer = re.search(r"trained with the (\w+) optimizer", user)
        return {"paper": {"task": answer(task[1], task[0]),
                          "optimizer": answer(optimizer[1], optimizer[0])},
                "experiments": [{"model": answer(m[1], m[0]), "accuracy": answer(m[2], m[0]),
                                 "dataset": answer(m[3], m[0])} for m in RESULT.finditer(user)]}


def work(fake_seconds: float | None) -> None:
    """One worker process. Like `rq worker`, but without fork, so it runs on Windows."""
    from app.extraction import dispatch, worker
    from rq import SimpleWorker
    from rq.timeouts import TimerDeathPenalty

    class PortableWorker(SimpleWorker):
        death_penalty_class = TimerDeathPenalty

    if fake_seconds is not None:
        model = FakeModel(fake_seconds)
        worker.ExtractionModel = lambda: model
    queue = dispatch.extraction_queue()
    PortableWorker([queue], connection=queue.connection).work(logging_level="WARNING")


def start_workers(count: int, fake_seconds: float | None) -> list[subprocess.Popen]:
    command = [sys.executable, "-m", "scripts.batch_load_test", "--worker"]
    if fake_seconds is not None:
        command += ["--fake-seconds", str(fake_seconds)]
    return [subprocess.Popen(command) for _ in range(count)]


def start_recovery(batch_id: str) -> subprocess.Popen:
    """The Compose service `recovery`, but quicker and only for this batch."""
    return subprocess.Popen(
        [sys.executable, "-m", "app.recovery", "--interval", "2", "--batch", batch_id])


def stop_workers(processes: list[subprocess.Popen]) -> None:
    for process in processes:
        process.kill()
    for process in processes:
        process.wait(timeout=30)


# --- one batch ---------------------------------------------------------------

def expire_leases(job_ids: list[str]) -> int:
    """Stand-in for waiting until the killed workers' leases run out."""
    from app.database import SessionLocal
    from app.models import Job
    from app.services import workflow_store as store
    from app.workflow_models import WorkflowJob
    from sqlalchemy import select

    with SessionLocal.begin() as db:
        rows = db.scalars(select(WorkflowJob).join(Job, Job.job_id == WorkflowJob.job_id).where(
            Job.job_id.in_(map(UUID, job_ids)), Job.status == "started")).all()
        for row in rows:
            row.lease_expires_at = store.now(db) - timedelta(seconds=1)
        return len(rows)


def delete_records(paper_ids: list[str], collection_id: str | None) -> None:
    from app.database import SessionLocal
    from app.models import Job, Paper, Passage
    from app.workflow_models import (
        BatchRun,
        Collection,
        CollectionPaper,
        ExtractionEvidence,
        ExtractionField,
        ExtractionRecord,
        WorkflowJob,
    )
    from sqlalchemy import delete, select

    papers = [UUID(p) for p in paper_ids]
    with SessionLocal.begin() as db:
        jobs = list(db.scalars(select(Job.job_id).where(Job.paper_id.in_(papers))))
        steps = [(ExtractionEvidence, ExtractionEvidence.paper_id.in_(papers)),
                 (ExtractionField, ExtractionField.paper_id.in_(papers)),
                 (ExtractionRecord, ExtractionRecord.paper_id.in_(papers)),
                 (WorkflowJob, WorkflowJob.job_id.in_(jobs)), (Job, Job.job_id.in_(jobs))]
        if collection_id:
            cid = UUID(collection_id)
            steps += [(BatchRun, BatchRun.collection_id == cid),
                      (CollectionPaper, CollectionPaper.collection_id == cid),
                      (Collection, Collection.collection_id == cid)]
        steps += [(Passage, Passage.paper_id.in_(papers)), (Paper, Paper.paper_id.in_(papers))]
        for model, condition in steps:
            db.execute(delete(model).where(condition))


def run_size(client, size: int, workers: int, fake_seconds: float | None,
             crash: bool = False, max_seconds: float = 3600, auto: bool = False) -> dict:
    """Run one batch of `size` papers and return its measurements and problems."""
    run, papers, cid = uuid4().hex[:8], {}, None

    def call(method, url, **kwargs):
        response = client.request(method, url, **kwargs)
        if response.status_code >= 400:
            raise RuntimeError(f"{method} {url} failed ({response.status_code}): {response.text}")
        return response.json()

    processes: list[subprocess.Popen] = []
    try:
        started = time.perf_counter()
        for number in range(size):  # number 0 is the blank page
            text = paper_text(number, run) if number else ""
            stored = call("POST", "/papers", files={"file": (
                f"load-{number}.pdf", pdf_bytes(text, f"{run}-{number}"), "application/pdf")})
            if stored["status"] != "stored":
                raise RuntimeError("A generated paper already exists; nothing was changed.")
            papers[stored["paper_id"]] = number
        upload_seconds = time.perf_counter() - started

        cid = call("POST", "/collections", json={"name": f"Load test {run}"})["collection_id"]
        call("POST", f"/collections/{cid}/papers", json={"paper_ids": list(papers)})
        batch = call("POST", f"/collections/{cid}/batches", json={
            "request_key": f"load-{run}", "paper_ids": list(papers),
            "fields": [{"field_id": k, "description": v} for k, v in FIELDS.items()]})
        url = f"/collections/{cid}/batches/{batch['batch_id']}"
        job_ids = [job["job_id"] for job in batch["jobs"]]

        processes = start_workers(workers, fake_seconds)
        started = time.perf_counter()
        call("POST", f"{url}/run")
        polls, interrupted, crashed = [], 0, not crash
        interrupted_ids, killed_at, resumed_after = set(), 0.0, None
        while True:
            before = time.perf_counter()
            progress = call("GET", f"{url}/progress")
            polls.append(time.perf_counter() - before)
            counts = progress["counts"]
            if progress["complete"]:
                if interrupted_ids:
                    resumed_after = round(time.perf_counter() - killed_at, 1)
                break
            if time.perf_counter() - started > max_seconds:
                raise RuntimeError(f"Not finished after {max_seconds} s: {counts}")
            if not crashed and counts["finished"] >= size // 3 and counts["started"]:
                stop_workers(processes)
                killed_at = time.perf_counter()
                if auto:  # nobody presses "run", and the leases run out by themselves
                    left = call("GET", f"{url}/progress")["papers"]
                    interrupted_ids = {p["job_id"] for p in left if p["status"] == "started"}
                    interrupted = len(interrupted_ids)
                    processes = [*start_workers(workers, fake_seconds),
                                 start_recovery(batch["batch_id"])]
                else:
                    interrupted = expire_leases(job_ids)
                    processes = start_workers(workers, fake_seconds)
                    call("POST", f"{url}/run")
                crashed = True
            if interrupted_ids and all(
                    p["status"] == "finished" for p in progress["papers"]
                    if p["job_id"] in interrupted_ids):
                resumed_after = round(time.perf_counter() - killed_at, 1)
                interrupted_ids = set()
            time.sleep(0.2 if fake_seconds is not None else 1)
        seconds = time.perf_counter() - started

        jobs = call("GET", url)["jobs"]
        saved = call("GET", f"/collections/{cid}/extractions?limit=500")
        return report(size, workers, papers, progress, jobs, saved, {
            "upload_seconds": round(upload_seconds, 1), "seconds": round(seconds, 1),
            "papers_per_minute": round(60 * size / seconds, 1),
            "progress_ms_median": round(1000 * statistics.median(polls), 1),
            "progress_ms_max": round(1000 * max(polls), 1),
            "workers_killed": workers if crash else 0, "interrupted_papers": interrupted,
            "recovery": "automatic" if crash and auto else None,
            "interrupted_done_after_seconds": resumed_after})
    finally:
        stop_workers(processes)
        delete_records(list(papers), cid)


def report(size, workers, papers, progress, jobs, saved, timing) -> dict:
    from datetime import datetime

    def seconds(job):
        return (datetime.fromisoformat(job["finished_at"])
                - datetime.fromisoformat(job["started_at"])).total_seconds()

    failed = {papers[p["paper_id"]]: p["error"] for p in progress["papers"]
              if p["status"] == "failed"}
    durations = sorted(seconds(j) for j in jobs if j["status"] == "finished")
    owners = [papers[r["paper_id"]] for r in saved]
    finished = {papers[j["paper_id"]] for j in jobs if j["status"] == "finished"}
    problems = []
    if len(owners) != len(set(owners)):
        problems.append("a paper has more than one saved result")
    if set(owners) != finished:
        problems.append("saved results and finished papers differ")
    if 0 not in failed:
        problems.append("the blank paper did not fail")
    scores = summarize([evaluate(r, answer_key(papers[r["paper_id"]])) for r in saved]) \
        if saved else None
    return {
        "papers": size, "workers": workers, "finished": len(finished), "failed": len(failed),
        "unexpected_failures": {n: e for n, e in failed.items() if n != 0},
        "extra_attempts": sum(j["attempts"] - 1 for j in jobs), **timing,
        "paper_seconds_median": round(statistics.median(durations), 1) if durations else None,
        "paper_seconds_max": round(durations[-1], 1) if durations else None,
        "values": scores and scores["total"], "linked_experiments": scores and scores["experiments"],
        "problems": problems,
    }


def show(r: dict) -> None:
    print(f"\n== {r['papers']} papers, {r['workers']} worker(s)")
    print(f"  finished {r['finished']}, failed {r['failed']} (1 blank page expected), "
          f"extra attempts {r['extra_attempts']}")
    print(f"  {r['seconds']} s = {r['papers_per_minute']} papers/min; per paper median "
          f"{r['paper_seconds_median']} s, max {r['paper_seconds_max']} s; upload {r['upload_seconds']} s")
    print(f"  progress endpoint: median {r['progress_ms_median']} ms, max {r['progress_ms_max']} ms")
    if r["workers_killed"]:
        print(f"  killed {r['workers_killed']} worker(s) with {r['interrupted_papers']} paper(s) "
              "in progress; the batch still finished")
        if r["recovery"]:
            print("  nobody pressed run: the interrupted papers were done "
                  f"{r['interrupted_done_after_seconds']} s after the crash")
    if r["values"]:
        v = r["values"]
        print(f"  values: P {v['precision']} R {v['recall']} F1 {v['f1']}; linked experiments "
              f"{r['linked_experiments']['complete']}/{r['linked_experiments']['expected']}")
    for number, error in r["unexpected_failures"].items():
        print(f"  UNEXPECTED FAILURE paper {number}: {error}")
    for problem in r["problems"]:
        print(f"  PROBLEM: {problem}")


def main():
    parser = argparse.ArgumentParser(description="Batch extraction load test (#23)")
    parser.add_argument("--sizes", type=int, nargs="+", default=[20, 35, 60])
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--real", action="store_true", help="use Ollama instead of the fake model")
    parser.add_argument("--fake-seconds", type=float, help="fake model time per paper (default 0.5)")
    parser.add_argument("--crash", action="store_true",
                        help="kill all workers during the largest batch")
    parser.add_argument("--auto-recover", action="store_true",
                        help="after the crash, let app.recovery resume the batch by itself")
    parser.add_argument("--out", type=Path, help="save the report as JSON")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        return work(args.fake_seconds)
    if args.auto_recover and not args.crash:
        parser.error("--auto-recover needs --crash")
    if min(args.sizes) < 2 or args.workers < 1:
        parser.error("sizes must be at least 2 and workers at least 1")

    from app.accounts import skip_accounts
    from app.extraction import dispatch
    from app.main import app
    from fastapi.testclient import TestClient

    fake = None if args.real else (0.5 if args.fake_seconds is None else args.fake_seconds)
    os.environ["EXTRACTION_QUEUE"] = f"load-test-{uuid4().hex}"  # never the app's own queue
    if not args.real:
        os.environ["EXTRACTION_RETRY_DELAY"] = "1"
        # Recovery waits longer than the longest retry of both kinds before it resumes a paper
        # whose worker died between taking it from the queue and claiming it.
        os.environ["AUDIO_RETRY_DELAY"] = "1"
    if args.auto_recover:  # the shortest lease, so that the test need not wait 5 minutes
        os.environ.setdefault("EXTRACTION_LEASE_SECONDS", "30")
    model = "fake"
    if args.real:
        from app.llm.ollama import OllamaClient

        model = OllamaClient().model_name
    results = []
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        skip_accounts(app)
        with TestClient(app) as client:
            for size in sorted(args.sizes):
                results.append(run_size(client, size, args.workers, fake,
                                        crash=args.crash and size == max(args.sizes),
                                        max_seconds=4 * 3600 if args.real else 300,
                                        auto=args.auto_recover))
                show(results[-1])
                if args.out:  # after every size, so an interruption loses nothing
                    args.out.write_text(json.dumps({
                        "model": model, "system": platform.platform(),
                        "processors": os.cpu_count(), "batches": results}, indent=2),
                        encoding="utf-8")
    finally:
        dispatch.extraction_queue().delete(delete_jobs=True)
    if any(r["problems"] or r["unexpected_failures"] for r in results):
        sys.exit("Load test finished with problems.")


if __name__ == "__main__":
    main()
