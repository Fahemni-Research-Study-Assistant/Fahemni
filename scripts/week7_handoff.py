"""Validate the v2 metadata catalog and package a sanitized release handoff.

No network, database, model invocation, external PDFs, or raw evaluations.
The v1 artifact contract remains unchanged. A verified v2 is not approval.
"""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

import pymupdf

from scripts.week6_retention import is_junction, private_destination, safe_directory

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "evaluation/manifests/v2.json"
SNAPSHOT = "evaluation/snapshots/v2.json"
POINTER = SNAPSHOT + ".dvc"
FIX = "services/api/tests/fixtures/"
DEV = "evaluation/development/v2/"
APPROVED = {
    FIX + "sample_concept_paper.pdf": FIX + "make_sample_concept_paper.py",
    FIX + "sample_experiment_paper.pdf": FIX + "make_sample_experiment_paper.py",
    **{FIX + f"sample_{name}_paper.pdf": FIX + "make_concept_eval_papers.py"
       for name in ("biology", "statistics")},
    **{FIX + f"sample_{name}_paper.pdf": FIX + "make_extraction_eval_papers.py"
       for name in ("speech", "survey", "vision")},
    **{DEV + f"dev-{name}.pdf": DEV + "make_papers.py"
       for name in ("cache", "calibration", "queue")},
}
SOURCES = (
    "evaluation/manifests/v1.json", "evaluation/snapshots/v1.json.dvc",
    "evaluation/week5-rag/dataset.json", "evaluation/week5-rag/final-results.json",
    "evaluation/week7-rag/manifest.json", "evaluation/week7-rag/aggregate-results.json",
    "docs/weekly-reports/week-07-rana.md",
    "evaluation/week7-final/lock.json", "evaluation/week7-final/real-papers.json",
    "evaluation/week7-final/results.json", "evaluation/week7-final/batch-repeat.json",
    "docs/api/week7-final-evaluation.md",
    "docs/evaluation/week7_final_ingestion_evaluation_report.md",
)
HEX = re.compile(r"[0-9a-f]{64}")
PLAN = {"development_papers": 10, "held_out_papers": 10, "questions": 60}
RAG_METRICS = (
    "qa_completion", "answer_correct_proxy", "correct_abstention", "false_abstention",
    "summary_completion", "summary_coverage_proxy", "summary_citation_valid",
    "qa_citation_valid", "hit_at_3", "recall_at_3", "mrr_at_3",
    "citation_precision", "citation_recall", "mean_retrieval_ms", "mean_answer_ms",
    "mean_summary_ms",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalized(data):
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True,
                       allow_nan=False) + "\n").encode()


def read(root, name, *, binary=False):
    path = root / name
    safe_directory(path.parent)
    require(path.is_file() and not path.is_symlink() and not is_junction(path),
            "Expected a regular reviewed file.")
    content = path.read_bytes()
    return content if binary else normalized(content)


def keys(value, names):
    require(isinstance(value, dict) and set(value) == set(names),
            "Unexpected catalog fields.")


def matches(needle, haystack):
    return haystack.count(needle) == 1


def development(root, rows):
    require(len(rows) == len(APPROVED), "Expected ten development PDFs.")
    used_paths, ids, hashes, questions, texts = set(), set(), set(), set(), set()
    output = []
    for item in rows:
        keys(item, ("id", "path", "sha256", "generator", "generator_sha256", "question"))
        path = item["path"]
        require(path in APPROVED and path not in used_paths
                and item["generator"] == APPROVED[path], "Unapproved or duplicate development source.")
        require(re.fullmatch(r"[a-z0-9-]+", item["id"]) and item["id"] not in ids,
                "Invalid or duplicate development ID.")
        pdf = read(root, path, binary=True)
        digest = sha(pdf)
        require(digest == item["sha256"] and digest not in hashes, "PDF changed or duplicated.")
        proof = read(root, item["generator"])
        require(sha(proof) == item["generator_sha256"], "Generator fingerprint changed.")
        q = item["question"]
        keys(q, ("id", "question", "answer", "page", "quote"))
        require(all(isinstance(q[k], str) and q[k].strip()
                    for k in ("id", "question", "answer", "quote")), "Invalid reference label.")
        require(q["id"] not in questions and q["question"].casefold() not in texts,
                "Duplicate development question.")
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            require(type(q["page"]) is int and 1 <= q["page"] <= len(document),
                    "Invalid evidence page.")
            page = document[q["page"] - 1].get_text("text")
            require(matches(q["quote"], page), "Evidence quote missing or ambiguous.")
            require(q["answer"].casefold() in q["quote"].casefold(),
                    "Answer not present within the reference quote.")
            start = page.index(q["quote"])
            output.append({
                **item, "split": "development", "origin": "project-original synthetic",
                "release_permission": "owner-review-pending", "page_count": len(document),
                "question": {**q, "source_id": f"{item['id']}:p{q['page']}",
                             "start_offset": start, "end_offset": start + len(q["quote"])},
                "new_model_evaluation": "not-run",
            })
        used_paths.add(path)
        ids.add(item["id"])
        hashes.add(digest)
        questions.add(q["id"])
        texts.add(q["question"].casefold())
    return sorted(output, key=lambda r: r["id"]), hashes, texts


def build_snapshot(root=ROOT):
    manifest = json.loads(read(root, CATALOG))
    keys(manifest, ("schema_version", "dataset_version", "scope", "planned_final",
                    "development", "evidence"))
    require(manifest["schema_version"] == 2 and manifest["dataset_version"] == "v2"
            and manifest["planned_final"] == PLAN
            and manifest["scope"] == "candidate development references and historical held-out metadata; owner approval pending",
            "Unexpected v2 scope.")
    require(set(manifest["evidence"]) == set(SOURCES), "Missing or unapproved evaluation link.")
    artifacts = {}
    for name in SOURCES:
        raw = read(root, name)
        require(sha(raw) == manifest["evidence"][name], "Historical evidence fingerprint changed.")
        artifacts[name] = json.loads(raw) if name.endswith(".json") else raw.decode()
    dev, hashes, dev_questions = development(root, manifest["development"])
    rag = artifacts["evaluation/week7-rag/manifest.json"]["papers"]
    agg = artifacts["evaluation/week7-rag/aggregate-results.json"]
    # The historical raw-byte fingerprint changed by newline normalization;
    # verify the separately documented portable fingerprint, not a rewritten result.
    report = artifacts["docs/weekly-reports/week-07-rana.md"]
    portable = manifest["evidence"]["evaluation/week7-rag/manifest.json"]
    require(agg["dataset_sha256"] in report and portable in report,
            "Held-out historical/portable fingerprint not documented.")
    heldout, held_questions, urls, ids = [], set(), set(), set()
    answered = unknown = 0
    for paper in rag:
        require(paper["heldout_confirmed"] is True and HEX.fullmatch(paper["sha256"])
                and paper["sha256"] not in hashes and paper["id"] not in ids
                and re.fullmatch(r"https://arxiv\.org/abs/\d{4}\.\d{4,5}", paper["source_url"])
                and paper["source_url"] not in urls,
                "Held-out identity or split overlap.")
        require("redistribution license not independently verified" in paper["license"],
                "Unexpected held-out permission statement.")
        require(len(paper["questions"]) == 5, "Unexpected held-out cases.")
        for q in paper["questions"]:
            require(type(q["answerable"]) is bool, "Invalid answerability flag.")
            answered += q["answerable"]
            unknown += not q["answerable"]
            held_questions.add(" ".join(q["question"].casefold().split()))
        heldout.append({"id": paper["id"], "source_url": paper["source_url"],
                        "pdf_sha256": paper["sha256"], "split": "owner-declared-held-out",
                        "permission": "local-evaluation-only; redistribution unverified",
                        "question_cases": len(paper["questions"])})
        hashes.add(paper["sha256"])
        ids.add(paper["id"])
        urls.add(paper["source_url"])
    require(len(heldout) == 10 and answered == 40 and unknown == 10
            and len(held_questions) == 41 and not held_questions & dev_questions,
            "Held-out counts, repeated formulations or split mismatch.")
    require({p["paper_id"] for p in agg["per_paper"]} == ids and len(agg["per_paper"]) == 10,
            "Held-out result coverage mismatch.")
    require(sum(p["answerable"] for p in agg["per_paper"]) == answered,
            "Held-out result denominator mismatch.")
    week5 = artifacts["evaluation/week5-rag/dataset.json"]
    week5_results = artifacts["evaluation/week5-rag/final-results.json"]
    require(week5_results["sha256"] == manifest["evidence"]["evaluation/week5-rag/dataset.json"]
            and len(week5["cases"]) == 18 and len(week5["papers"]) == 2,
            "Week 5 result/dataset mismatch.")
    final = artifacts["evaluation/week7-final/results.json"]
    lock = artifacts["evaluation/week7-final/lock.json"]
    require(final["lock"] == lock and final["rehearsal"] is False, "Extraction run lock mismatch.")
    real = artifacts["evaluation/week7-final/real-papers.json"]
    external = []
    for name, item in sorted(real.items()):
        require(HEX.fullmatch(item["sha256"]) and item["sha256"] not in hashes,
                "External extraction PDF identity overlap.")
        hashes.add(item["sha256"])
        external.append({"id": name, "source_url": item["url"], "pdf_sha256": item["sha256"],
                         "license_reported_by_owner": item["license"],
                         "redistribution_review": "pending; no PDF packaged"})
    require(len(external) == 5, "Unexpected real extraction inventory.")
    rounds = []
    require(len(final["rounds"]) == 2, "Expected two reported rounds.")
    for run in final["rounds"]:
        metrics = {}
        for key, count in (("extraction", 8), ("concept", 5), ("real", 5)):
            part = run[key]
            require(part["attempted"] == count and part["successful"] == count,
                    "Unexpected extraction/concept denominator.")
            summary = part["summary"]
            vals = ({k: summary[k] for k in ("concept_f1", "link_f1", "order_violations")}
                    if key == "concept" else
                    {k: summary["total"][k] for k in ("precision", "recall", "f1")})
            metrics[key] = {"attempted": count, "successful": count, **vals}
        rounds.append(metrics)
    repeat = artifacts["evaluation/week7-final/batch-repeat.json"]["batches"]
    require(len(repeat) == 1 and repeat[0]["papers"] == 60 and repeat[0]["finished"] == 59
            and repeat[0]["failed"] == 1 and not repeat[0]["unexpected_failures"]
            and not repeat[0]["problems"], "Unexpected batch repeat result.")
    batch = repeat[0]
    ingestion = artifacts["docs/evaluation/week7_final_ingestion_evaluation_report.md"]
    require(all(s in ingestion for s in ("15 passed", "624 passed, 2 skipped, 0 failed",
                                         "External DOI/arXiv responses were mocked")),
            "Ingestion result not supported by report.")
    return {
        "schema_version": 2, "dataset_version": "v2", "release_approval": "pending",
        "catalog_type": "development reference fixtures and historical aggregate metadata",
        "planned_final": PLAN, "parser": {"name": "PyMuPDF", "version": pymupdf.VersionBind},
        "counts": {"development_pdfs": len(dev), "development_reference_questions": len(dev),
                   "development_model_cases_run_on_v2": 0, "held_out_papers_reported": len(heldout),
                   "held_out_cases_reported": answered + unknown, "held_out_answerable": answered,
                   "held_out_unanswerable": unknown,
                   "held_out_distinct_question_formulations": len(held_questions),
                   "combined_reference_and_reported_cases": len(dev) + answered + unknown,
                   "combined_distinct_formulations": len(dev_questions | held_questions)},
        "development": dev, "held_out_metadata": heldout,
        "evidence_sha256_lf": manifest["evidence"],
        "historical_evaluations": {
            "rana_week5": {"development_text_papers": 2, "questions": 18,
                           "generation_cases": 36,
                           "metrics": {k: {m: v["metrics"][m] for m in
                               ("hit_at_5", "recall_at_5", "answer_match", "citation_precision")}
                               for k, v in week5_results["runs"].items()}},
            "rana_week7": {"run_id": agg["run_id"], "baseline_commit": agg["baseline_commit"],
                           "historical_dataset_sha256": agg["dataset_sha256"],
                           "portable_manifest_sha256": portable,
                           "model_identities": agg["identities"],
                           "retrieval": agg["observed_retrieval"],
                           "metrics": {k: agg["metrics"][k] for k in RAG_METRICS}},
            "rama_week7": {"measured_at": final["measured_at"], "model": final["model"],
                           "model_digest": lock["model_digest"], "rounds": rounds,
                           "real_paper_metadata": external,
                           "batch_repeat": {k: batch[k] for k in
                               ("papers", "finished", "failed", "workers_killed", "recovery",
                                "seconds", "papers_per_minute")},
                           "initial_batch_capture_error_documented": "error" in final["batch"]},
            "wesal_week7": {"targeted_passed": 15, "integrated_passed": 624,
                            "integrated_skipped": 2, "integrated_failed": 0,
                            "external_calls_mocked": True},
        },
        "limits": [
            "10 development questions are proposed references only; no v2 inference run.",
            "v1 retained unchanged; v2 selects one question per development PDF.",
            "Held-out counts are historical owner-reported cases; 10 unknown cases repeat one formulation.",
            "No independent external license, prior-use, pretraining or held-out PDF verification.",
            "Week 5 development and Rama extraction datasets have separate denominators; do not add their scores.",
            "No staging acceptance or team release approval is implied.",
        ],
    }


def snapshot_bytes(root=ROOT):
    return json_bytes(build_snapshot(root))


def pointer_bytes(data):
    digest = hashlib.md5(data, usedforsecurity=False).hexdigest()
    return f"outs:\n- md5: {digest}\n  size: {len(data)}\n  hash: md5\n  path: v2.json\n".encode()


def verified_payload(root=ROOT):
    data = snapshot_bytes(root)
    pointer = read(root, POINTER)
    require(pointer == pointer_bytes(data), "DVC pointer mismatch; review new version.")
    return {CATALOG: read(root, CATALOG), SNAPSHOT: data, POINTER: pointer}


def materialize(root=ROOT):
    payload = verified_payload(root)
    path = root / SNAPSHOT
    safe_directory(path.parent)
    data = payload[SNAPSHOT]
    if path.exists() or path.is_symlink():
        require(read(root, SNAPSHOT, binary=True) == data, "Refuse to overwrite changed snapshot.")
    else:
        with path.open("xb") as stream:
            stream.write(data)
    return data


def bundle(output, root=ROOT):
    payload = verified_payload(root)
    output = private_destination(output)
    safe_directory(output.parent)
    require(output.suffix.lower() == ".zip", "Choose a new ZIP.")
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return verify_bundle(output, root)


def verify_bundle(path, root=ROOT):
    expected = verified_payload(root)
    path = Path(path)
    safe_directory(path.absolute().parent)
    require(path.is_file() and not path.is_symlink() and not is_junction(path),
            "Expected regular ZIP.")
    with zipfile.ZipFile(path) as archive:
        require(len(archive.infolist()) == len(expected)
                and set(archive.namelist()) == set(expected), "Unexpected ZIP inventory.")
        for info in archive.infolist():
            data = expected[info.filename]
            require(not info.is_dir() and info.external_attr >> 16 & 0o170000 == 0o100000
                    and info.file_size == len(data) and archive.read(info) == data,
                    "ZIP member mismatch.")
    return sha(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["materialize", "verify", "bundle", "verify-bundle"])
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    try:
        if args.action in ("bundle", "verify-bundle"):
            require(args.bundle is not None, "Specify --bundle.")
            digest = bundle(args.bundle) if args.action == "bundle" else verify_bundle(args.bundle)
        elif args.action == "materialize":
            digest = sha(materialize())
        else:
            digest = sha(verified_payload()[SNAPSHOT])
        print(json.dumps({"status": "passed", "sha256": digest,
                          "counts": build_snapshot()["counts"], "release_approval": "pending"},
                         indent=2))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, zipfile.BadZipFile):
        parser.exit(1, "V2 HANDOFF BLOCKED: review pinned evidence and catalog locally.\n")


if __name__ == "__main__":
    main()
