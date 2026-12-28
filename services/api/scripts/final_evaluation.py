"""Final evaluation of extraction, concept maps and a 50+ paper batch (#33).

From services/api:

    python -m scripts.final_evaluation lock      # once, after the answer keys were checked
    python -m scripts.final_evaluation verify    # nothing changed since then? (no model)
    python -m scripts.final_evaluation rehearse  # every step with a fake model (no Ollama)
    python -m scripts.final_evaluation run       # the real measurement, with local Qwen

`rehearse` and `run` need PostgreSQL (DATABASE_URL, migrations applied) and Redis (REDIS_URL)
for the batch; `--skip-batch` measures the quality only. Use a separate test database.
`run` also needs the five real papers in local-results/week7_papers; a rehearsal can do without.

The first round is the result. The second only shows whether the scores repeat.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from app.concepts import evaluation as concept_scoring
from app.extraction import evaluation as extraction_scoring
from app.extraction.final_evaluation import (
    API_ROOT,
    FIXTURES,
    KINDS,
    REAL,
    REAL_FOLDER,
    SETTINGS,
    batch_result,
    describe,
    differences,
    key_files,
    missing_real_papers,
    score_papers,
)

from scripts import concept_eval, extraction_eval

FOLDER = API_ROOT.parents[1] / "evaluation" / "week7-final"
LOCK, RESULTS = FOLDER / "lock.json", FOLDER / "results.json"


class PerfectModel:
    """Stands in for Qwen in a rehearsal: it answers from the answer key."""

    model_name = "rehearsal"
    num_ctx = int(SETTINGS["OLLAMA_NUM_CTX"])
    key = None

    def chat_json(self, system, user, schema, **_):
        def answer(item):
            return {"status": "reported", "value": item.value,
                    "evidence": [{"passage_id": f"P{item.page}", "quote": item.evidence}]}

        if hasattr(self.key, "experiments"):
            return {"paper": {
                        **{f: answer(a) for f, a in self.key.paper_answers.items()},
                        **{f: {"status": "not_reported", "reason": why}
                           for f, why in {**self.key.absent, **self.key.ignored}.items()}},
                    "experiments": [{f: answer(a) for f, a in row.items()}
                                    for row in self.key.experiments]}
        labels = {c.id: c.label for c in self.key.concepts}
        if "concepts" not in schema["properties"]:  # the second question: what each one needs
            return {name: [labels[x.prerequisite] for x in self.key.links
                           if labels[x.dependent] == name] for name in schema["properties"]}
        return {"prerequisites": [], "concepts": [
            {"name": c.label, "explanation": "This is the answer of a rehearsal.",
             "explanation_origin": "paper", "relevance": "This is the answer of a rehearsal.",
             "evidence": [{"passage_id": f"P{c.page}", "quote": c.evidence}]}
            for c in self.key.concepts if c.required]}


def measure(kind: str, model) -> dict:
    """One round over all unseen papers of one kind."""
    from app.concepts.builder import ExtractionError as ConceptError
    from app.extraction.builder import ExtractionError
    from app.llm.ollama import LLMError

    scoring = concept_scoring if kind == "concept" else extraction_scoring
    folder = REAL_FOLDER if kind == REAL else FIXTURES
    keys = {key.paper: key for key in map(scoring.load_gold, key_files(kind))}
    seconds, answers = {}, {}

    def build(name):
        print(f"  {name}...", file=sys.stderr, flush=True)
        model.key = keys[name]
        started = time.perf_counter()
        try:
            if kind == "concept":
                answers[name] = concept_eval.build_graph(folder / name, model)
            else:
                found, warnings = extraction_eval.extract(folder / name, model)
                answers[name] = {**found, "warnings": warnings}
        finally:
            seconds[name] = round(time.perf_counter() - started, 1)
        return answers[name]

    empty = {"concepts": [], "edges": []} if kind == "concept" else {"fields": []}
    reports, failed = score_papers(
        list(keys), build, lambda name, found: scoring.evaluate(found, keys[name]), empty,
        (LLMError, ExtractionError, ConceptError))
    return {"attempted": len(keys), "successful": len(keys) - len(failed), "failed": failed,
            "summary": scoring.summarize(reports), "papers": reports, "seconds": seconds,
            "answers": answers}


def check_model(client) -> str:
    """The model must be the one that was locked, not only have the same name."""
    import httpx

    try:
        tags = httpx.get(f"{client.base_url}/api/tags", timeout=10).json()["models"]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        sys.exit(f"Could not read the models of Ollama at {client.base_url}: {exc}")
    return next((m["digest"] for m in tags if m["name"] == client.model_name), "not downloaded")


def run_batch(size: int, real: bool) -> dict:
    """The load test, with all workers killed once and nobody pressing run again."""
    print(f"Batch of {size} papers. All workers are killed once on purpose...", file=sys.stderr)
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "batch.json"
        command = [sys.executable, "-m", "scripts.batch_load_test", "--sizes", str(size),
                   "--crash", "--auto-recover", "--out", str(out),
                   *(["--real"] if real else ["--workers", "2", "--fake-seconds", "0.5"])]
        # The log has a line for every request to the API, so it is only shown after a crash.
        done = subprocess.run(command, check=False, cwd=API_ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                              errors="replace")
        if not out.exists():
            return {"error": f"the batch stopped: {done.stdout.strip()[-500:]}"}
        (batch,) = json.loads(out.read_text(encoding="utf-8"))["batches"]
    return {**batch_result(batch), "details": batch}


def show(results: dict) -> None:
    names = {"extraction": "extraction, invented papers", "concept": "concept maps",
             REAL: "extraction, real papers"}
    for kind, first in results["rounds"][0].items():
        s = first["summary"]
        print(f"\n== {names[kind]}: {first['successful']} of {first['attempted']} papers successful")
        if kind != "concept":
            print(extraction_eval.line("all", s["total"]))
            print(f"  results complete and linked: {s['experiments']['complete']}/"
                  f"{s['experiments']['expected']}; absent fields left empty: "
                  f"{s['absent']['correct']}/{s['absent']['expected']}")
        else:
            print(f"  concepts P {s['concept_precision']} R {s['concept_recall']} "
                  f"F1 {s['concept_f1']}")
            print(f"  links    P {s['link_overall_precision']} R {s['link_recall']} "
                  f"F1 {s['link_overall_f1']}")
        for name, error in first["failed"].items():
            print(f"  FAILED {name}: {error}")
    if len(results["rounds"]) > 1:
        print(f"\nThe second round gave the same scores: {results['same_scores_in_every_round']}")
    if batch := results["batch"]:
        print("\n== batch: " + (batch.get("error") or (
            f"{batch['attempted']} papers attempted, {batch['successful']} successful, "
            f"{batch['failed']} failed (1 blank page was added on purpose)")))


def measure_all(args) -> int:
    real = args.command == "run"
    now, missing = describe(), missing_real_papers()
    kinds = KINDS if missing else (*KINDS, REAL)
    if missing:
        print("Real papers missing or different: " + ", ".join(missing), file=sys.stderr)
    if real:
        if missing:
            sys.exit(f"Download them into {REAL_FOLDER}; the addresses are in "
                     "evaluation/week7-final/real-papers.json.")
        if not LOCK.exists():
            sys.exit("There is no lock. Check the answer keys, then run: "
                     "python -m scripts.final_evaluation lock")
        locked = json.loads(LOCK.read_text(encoding="utf-8"))
        if changed := differences(locked, now):
            sys.exit("Changed after the lock: " + ", ".join(changed))
        if args.out.exists():
            sys.exit(f"{args.out} already exists. The first measurement is the result; use --out "
                     "to save another one next to it.")
        os.environ.update(SETTINGS)
        from app.llm.ollama import OllamaClient

        model = OllamaClient()
        if (digest := check_model(model)) != now["model_digest"]:
            sys.exit(f"{model.model_name} is not the locked model: {digest}")
    else:
        model = PerfectModel()

    started = time.perf_counter()
    results = {"rehearsal": not real, "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
               "model": model.model_name, "system": platform.platform(), "lock": now,
               "rounds": [], "batch": None}
    for number in range(1, args.rounds + 1):
        print(f"Round {number} of {args.rounds}", file=sys.stderr)
        results["rounds"].append({kind: measure(kind, model) for kind in kinds})
    scores = [[r[k]["summary"] for k in kinds] for r in results["rounds"]]
    results["same_scores_in_every_round"] = all(s == scores[0] for s in scores)

    def save():
        results["seconds"] = round(time.perf_counter() - started, 1)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")

    save()  # before the batch, so that an interruption loses nothing
    if not args.skip_batch:
        results["batch"] = run_batch(args.batch_size, real)
        save()
    show(results)
    print(f"\nSaved {args.out} ({results['seconds']} s)"
          + ("" if real else ". This was a REHEARSAL: these are not real scores."))
    batch = results["batch"] or {}
    return int(bool(batch.get("error") or batch.get("problems") or batch.get("not_accounted_for")))


def main():
    parser = argparse.ArgumentParser(description="Final evaluation (#33)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("lock", help="fingerprint the papers, keys, code and settings")
    commands.add_parser("verify", help="check that nothing changed since the lock")
    for name, text, out in (("rehearse", "try every step without a model", None),
                            ("run", "the real measurement", RESULTS)):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--rounds", type=int, default=2)
        sub.add_argument("--batch-size", type=int, default=60)
        sub.add_argument("--skip-batch", action="store_true")
        sub.add_argument("--out", type=Path, default=out, required=out is None)
    args = parser.parse_args()

    if args.command == "lock":
        if RESULTS.exists():
            sys.exit(f"{RESULTS} already exists: the papers are no longer unseen.")
        FOLDER.mkdir(parents=True, exist_ok=True)
        now = describe()
        LOCK.write_text(json.dumps(now, indent=2) + "\n", encoding="utf-8")
        print(f"Locked {len(now['papers'])} papers in {LOCK}")
        if drafts := now["keys_not_checked_by_a_person"]:
            print(f"WARNING: {len(drafts)} answer keys were not checked by a person yet.")
        return
    if args.command == "verify":
        if changed := differences(json.loads(LOCK.read_text(encoding="utf-8")), describe()):
            sys.exit("Changed after the lock: " + ", ".join(changed))
        print("Nothing changed since the lock.")
        return
    if args.rounds < 1:
        parser.error("--rounds must be at least 1")
    sys.exit(measure_all(args))


if __name__ == "__main__":
    main()
