"""Rules of the final evaluation, scripts/final_evaluation.py: the lock and the counting (#33).

The lock is a file with fingerprints of the unseen papers, their answer keys, the code and
the model settings. It is written before the first run. A run stops if anything differs, so
nobody can adjust a prompt or a key after seeing the scores without it being visible.
"""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

from app.rag.week6_review import FROZEN_ENV, FROZEN_IDENTITIES, fingerprint
from app.services.pdf_extractor import extract_pdf

API_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = API_ROOT / "tests" / "fixtures"
ROOT = API_ROOT.parents[1]
KINDS = ("extraction", "concept")
# Real papers are scored apart. Only their keys and sources are in the repository.
REAL = "real"
REAL_SOURCES = ROOT / "evaluation" / "week7-final" / "real-papers.json"
REAL_FOLDER = ROOT / "local-results" / "week7_papers"  # ignored by Git
DRAFT = "draft"  # an answer key whose "labelled_by" starts with this was not checked by a person
SETTINGS = {name: value for name, value in FROZEN_ENV.items() if name.startswith("OLLAMA_")}
CODE = ("app/extraction/*.py", "app/concepts/*.py", "app/llm/ollama.py",
        "app/services/pdf_extractor.py", "scripts/extraction_eval.py", "scripts/concept_eval.py",
        "scripts/batch_load_test.py", "scripts/final_evaluation.py")


def key_files(kind: str) -> list[Path]:
    folder = "extraction_eval/real" if kind == REAL else f"{kind}_eval/final"
    return sorted((FIXTURES / folder).glob("*.gold.json"))


def real_sources() -> dict:
    return json.loads(REAL_SOURCES.read_text(encoding="utf-8"))


def missing_real_papers(folder: Path = REAL_FOLDER) -> list[str]:
    """Real papers that are not in the folder, or are not the same file."""
    return [name for name, source in real_sources().items() if not (folder / name).is_file()
            or hashlib.sha256((folder / name).read_bytes()).hexdigest() != source["sha256"]]


def paper_fingerprint(pdf: Path) -> str:
    """Of the text the model sees. A PDF file differs every time it is generated."""
    pages = [page["text"] for page in extract_pdf(pdf.read_bytes())["pages"]]
    return hashlib.sha256(json.dumps(pages).encode()).hexdigest()


def describe() -> dict:
    """Everything that decides the scores, as it is now."""
    papers, drafts, sources = {}, [], real_sources()
    for kind in (*KINDS, REAL):
        for path in key_files(kind):
            key = json.loads(path.read_text(encoding="utf-8"))
            paper = {"pdf_sha256": sources[key["paper"]]["sha256"]} if kind == REAL else \
                {"text_sha256": paper_fingerprint(FIXTURES / key["paper"])}
            papers[key["paper"]] = {"kind": kind, **paper, "key_sha256": fingerprint(path)}
            if key["labelled_by"].startswith(DRAFT):
                drafts.append(key["paper"])
    code = {str(path.relative_to(API_ROOT).as_posix()): fingerprint(path)
            for pattern in CODE for path in sorted(API_ROOT.glob(pattern))}
    return {"version": 1, "settings": SETTINGS, "model_digest": FROZEN_IDENTITIES["ollama_digest"],
            "papers": papers, "keys_not_checked_by_a_person": sorted(drafts), "code": code}


def differences(locked: dict, now: dict) -> list[str]:
    """Names of everything that is not as it was locked."""
    found = []
    for part in ("papers", "code"):
        names = locked[part].keys() | now[part].keys()
        found += sorted(n for n in names if locked[part].get(n) != now[part].get(n))
    return found + [part for part in ("version", "settings", "model_digest",
                                      "keys_not_checked_by_a_person") if locked[part] != now[part]]


def score_papers(names: list[str], build: Callable[[str], dict], score: Callable[[str, dict], dict],
                 empty: dict, errors: tuple[type[Exception], ...]) -> tuple[list[dict], dict]:
    """Score every paper. One that fails counts as an empty answer: everything is missed."""
    reports, failed = [], {}
    for name in names:
        try:
            answer = build(name)
        except errors as exc:
            failed[name] = f"{type(exc).__name__}: {exc}"
            answer = empty
        report = score(name, answer)
        if name in failed and "absent" in report:
            report["absent"]["correct"] = 0  # no answer is not a correct "not reported"
        reports.append(report)
    return reports, failed


def batch_result(batch: dict, target: int = 50) -> dict:
    """How many papers were attempted and how many really finished."""
    return {"attempted": batch["papers"], "successful": batch["finished"],
            "failed": batch["failed"], "blank_papers_added_on_purpose": 1,
            "not_accounted_for": batch["papers"] - batch["finished"] - batch["failed"],
            "unexpected_failures": batch["unexpected_failures"], "problems": batch["problems"],
            "target": target, "target_attempted": batch["papers"] >= target,
            "target_successful": batch["finished"] >= target}
