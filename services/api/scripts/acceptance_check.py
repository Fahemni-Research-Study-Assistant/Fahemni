"""Acceptance check of extraction, concept maps and batch recovery: PASS or FAIL (#28).

Needs PostgreSQL (DATABASE_URL, migrations applied) and Redis (REDIS_URL); the full check
also needs Ollama. It deletes only the records it created; still, prefer a separate test
database. From services/api:

    python -m scripts.acceptance_check --quick              # fake model
    python -m scripts.acceptance_check --out accepted.json  # everything, with local Qwen

Exit code 0 means that every check passed.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from app.extraction.acceptance import LIMITS, judge_batch, judge_quotes, judge_scores, result

from scripts.batch_load_test import (
    answer_key,
    delete_records,
    paper_text,
    pdf_bytes,
    start_workers,
    stop_workers,
)
from scripts.extraction_eval import FIELDS

API_ROOT = Path(__file__).resolve().parents[1]
CONCEPT_TEXT = """Report {run}

1. Gradient
The gradient is the vector of partial derivatives of a function.

2. Gradient descent
Gradient descent is a method that lowers the loss by moving against the gradient.

3. Learning rate
The learning rate is the size of each step of gradient descent."""


# --- checks ----------------------------------------------------------------------

def check_services(quick: bool) -> dict:
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from app.database import engine
    from app.extraction import dispatch

    problems = []
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "migrations"))
    with engine.connect() as connection:
        current = set(MigrationContext.configure(connection).get_current_heads())
    if current != set(ScriptDirectory.from_config(config).get_heads()):
        problems.append("database migrations are not up to date: run alembic upgrade head")
    dispatch.extraction_queue().connection.ping()
    detail = "database up to date, Redis answers"
    if not quick:
        from app.llm.ollama import OllamaClient

        model = OllamaClient()
        model.chat_json("Reply with JSON.", 'Reply {"ok": true}.', {
            "type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]})
        detail += f", {model.model_name} answers"
    return result("Services are ready", problems, detail)


def check_user_flow(quick: bool) -> list[dict]:
    """What a student does: upload, start a batch, watch it, read the results and the map."""
    from app.accounts import skip_accounts
    from app.extraction import dispatch
    from app.extraction.evaluation import evaluate, summarize
    from app.main import app
    from fastapi.testclient import TestClient

    os.environ["EXTRACTION_QUEUE"] = f"acceptance-{uuid4().hex}"  # never the app's own queue
    run, numbers, cid, workers, checks = uuid4().hex[:8], {}, None, [], []
    skip_accounts(app)
    with TestClient(app) as client:
        def call(method, url, **kwargs):
            response = client.request(method, url, **kwargs)
            if response.status_code >= 400:
                raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:200]}")
            return response.json()

        def upload(name, text):
            saved = call("POST", "/papers", files={
                "file": (f"{name}.pdf", pdf_bytes(text, f"{run}-{name}"), "application/pdf")})
            if saved["status"] != "stored":
                raise RuntimeError("The test paper already exists; nothing was changed.")
            numbers[saved["paper_id"]] = name
            return saved["paper_id"]

        try:
            for number in range(4):  # number 0 is a blank page
                upload(number, paper_text(number, run) if number else "")
            batch_papers = list(numbers)
            cid = call("POST", "/collections", json={"name": f"Acceptance {run}"})["collection_id"]
            call("POST", f"/collections/{cid}/papers", json={"paper_ids": batch_papers})
            batch = call("POST", f"/collections/{cid}/batches", json={
                "request_key": f"acceptance-{run}", "paper_ids": batch_papers,
                "fields": [{"field_id": k, "description": v} for k, v in FIELDS.items()]})
            url = f"/collections/{cid}/batches/{batch['batch_id']}"
            workers = start_workers(1, 0.2 if quick else None)
            call("POST", f"{url}/run")
            deadline = time.monotonic() + (60 if quick else 600)
            while not (progress := call("GET", f"{url}/progress"))["complete"]:
                if time.monotonic() > deadline:
                    raise RuntimeError(f"The batch did not finish: {progress['counts']}")
                time.sleep(0.5)

            states = {numbers[p["paper_id"]]: p for p in progress["papers"]}
            problems = [f"paper {n} failed: {states[n]['error']}" for n in (1, 2, 3)
                        if states[n]["status"] != "finished"]
            checks.append(result("Uploaded papers go through a batch", problems,
                                 "3 of 3 readable papers finished"))
            blank = states[0]
            problems = [] if blank["status"] == "failed" and blank["error"] \
                else ["the blank paper did not fail with a reason"]
            checks.append(result("An unreadable paper fails alone, with a reason", problems,
                                 blank["error"] or ""))

            again = call("POST", f"{url}/run")["enqueued"]
            saved = call("GET", f"/collections/{cid}/extractions")
            owners = sorted(numbers[r["paper_id"]] for r in saved)
            problems = [] if not again and owners == [1, 2, 3] \
                else [f"{len(again)} papers were started again; results for papers {owners}"]
            checks.append(result("Pressing run again repeats nothing", problems,
                                 "one result per paper"))

            pages = {paper: {p["page_number"]: p["text"]
                             for p in call("GET", f"/papers/{paper}")["passages"]}
                     for paper in {r["paper_id"] for r in saved}}
            checks.append(judge_quotes(saved, pages))
            total = summarize([evaluate(r, answer_key(numbers[r["paper_id"]]))
                               for r in saved])["total"]
            checks.append(judge_scores("Saved values are right", total,
                                       {"precision": 1.0, "recall": 1.0 if quick else 0.85}))

            if not quick:
                paper = upload("concepts", CONCEPT_TEXT.format(run=run))
                graph = call("POST", f"/papers/{paper}/concept-graph")
                problems = [] if len(graph["concepts"]) >= 2 and graph["edges"] \
                    else ["fewer than 2 concepts, or no link"]
                checks.append(result("A concept map is made from an uploaded paper", problems,
                                     f"{len(graph['concepts'])} concepts, {len(graph['edges'])} links"))
        finally:
            stop_workers(workers)
            delete_records(list(numbers), cid)
            dispatch.extraction_queue().delete(delete_jobs=True)
    return checks


def run_script(folder: Path, name: str, *args: str, timeout: int) -> dict:
    """Run another script of this folder and read its JSON report."""
    out = folder / f"{uuid4().hex}.json"
    done = subprocess.run([sys.executable, "-m", f"scripts.{name}", *args, "--out", str(out)],
                          check=False, cwd=API_ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    if not out.exists():
        raise RuntimeError(f"{name} stopped: {(done.stderr or done.stdout).strip()[-300:]}")
    return json.loads(out.read_text(encoding="utf-8"))


def check_batch(folder: Path) -> dict:
    report = run_script(folder, "batch_load_test", "--sizes", "20", "--workers", "2",
                        "--crash", "--auto-recover", timeout=400)
    return judge_batch(report["batches"][0])


def check_scores(folder: Path, kind: str, papers: str) -> dict:
    summary = run_script(folder, f"{kind}_eval", "run", "--set", papers, timeout=900)["summary"]
    scores = summary["total"] if kind == "extraction" else summary
    label = {"dev": "tuning", "check": "check"}[papers]
    return judge_scores(f"{kind.capitalize()} scores, {label} papers", scores, LIMITS[kind, papers])


def attempt(name: str, check, *args) -> list[dict]:
    """A check that cannot run has failed; the others still run."""
    try:
        found = check(*args)
    except Exception as exc:  # noqa: BLE001 - reported as a failed check
        found = result(name, [f"could not run: {type(exc).__name__}: {str(exc)[:300]}"], "")
    found = found if isinstance(found, list) else [found]
    for item in found:
        print(f"{'PASS' if item['passed'] else 'FAIL'}  {item['check']}: {item['detail']}",
              flush=True)
    return found


def main():
    parser = argparse.ArgumentParser(description="Acceptance check (#28)")
    parser.add_argument("--quick", action="store_true",
                        help="use a fake model and skip the quality scores (no Ollama)")
    parser.add_argument("--out", type=Path, help="save the results as JSON")
    args = parser.parse_args()

    started = time.perf_counter()
    checks = attempt("Services are ready", check_services, args.quick)
    if checks[0]["passed"]:
        with tempfile.TemporaryDirectory() as name, ThreadPoolExecutor(1) as pool:
            folder = Path(name)
            # The crash test uses a fake model, so it can run beside the model checks.
            batch = pool.submit(attempt, "Batch recovery", check_batch, folder)
            checks += attempt("User flow", check_user_flow, args.quick)
            if not args.quick:
                for kind, papers in LIMITS:
                    checks += attempt(f"{kind.capitalize()} scores, {papers}", check_scores,
                                      folder, kind, papers)
            checks += batch.result()

    failed = [c for c in checks if not c["passed"]]
    mode = "quick" if args.quick else "full"
    print(f"\n{'NOT ACCEPTED' if failed else 'ACCEPTED'} ({mode} check): "
          f"{len(checks) - len(failed)} of {len(checks)} checks passed "
          f"in {time.perf_counter() - started:.0f} s.")
    if args.out:
        args.out.write_text(json.dumps({"mode": mode, "accepted": not failed, "checks": checks},
                                       indent=2, ensure_ascii=False), encoding="utf-8")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
