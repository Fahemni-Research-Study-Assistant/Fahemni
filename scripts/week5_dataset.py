"""Validate approved synthetic fixtures and materialize deterministic DVC manifests.

Run as python -m scripts.week5_dataset materialize (or verify).
Never scans uploads, local PDFs or model outputs.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
# Explicitly limited to fixtures whose generator documents original authorship.
# Adding a source requires an independently reviewed permission decision.
APPROVED = {
    "services/api/tests/fixtures/sample_concept_paper.pdf": "services/api/tests/fixtures/make_sample_concept_paper.py",
    "services/api/tests/fixtures/sample_experiment_paper.pdf": "services/api/tests/fixtures/make_sample_experiment_paper.py",
}
PLANNED = {"development_papers": 10, "held_out_papers": 10, "questions": 60}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def strict_keys(obj, keys):
    require(isinstance(obj, dict) and set(obj) == set(keys), "Unexpected manifest fields.")


def read_approved(root, relative):
    path = root / relative
    require(
        path.is_file() and path.resolve().is_relative_to(root.resolve()),
        "Approved source missing or outside repository.",
    )
    # Disallow symlinks even when they point inside the repository.
    require(path.resolve() == root.resolve() / relative, "Symlinked source refused.")
    return path.read_bytes()


def build_snapshot(root, catalog, version):
    strict_keys(
        catalog, ["schema_version", "dataset_version", "purpose", "planned_final", "papers"]
    )
    require(
        type(catalog["schema_version"]) is int and catalog["schema_version"] == 1,
        "Unsupported manifest schema.",
    )
    require(catalog["dataset_version"] == version, "Version does not match filename.")
    require(catalog["planned_final"] == PLANNED, "Unexpected final evaluation targets.")
    require(
        catalog["purpose"] == "Synthetic development baseline; not held-out research evaluation",
        "This manifest is restricted to synthetic development fixtures.",
    )
    papers = catalog["papers"]
    require(isinstance(papers, list) and papers, "No approved papers.")
    seen_ids, seen_hashes, seen_questions = set(), set(), set()
    rows = []
    for row in papers:
        strict_keys(
            row,
            [
                "id",
                "path",
                "sha256",
                "permission",
                "permission_evidence",
                "access",
                "split",
                "questions",
            ],
        )
        paper_id = row["id"]
        require(
            isinstance(paper_id, str)
            and re.fullmatch(r"[a-z0-9-]+", paper_id)
            and paper_id not in seen_ids,
            "Invalid or duplicate paper ID.",
        )
        path = row["path"]
        require(
            isinstance(path, str)
            and path in APPROVED
            and row["permission_evidence"] == APPROVED[path]
            and row["permission"] == "project-original"
            and row["access"] == "local-full-text",
            "Unapproved source or permission.",
        )
        # The already-visible development fixtures must never be relabeled as held-out.
        require(row["split"] == "development", "Known development fixture cannot be held-out.")
        data = read_approved(root, path)
        digest = sha256(data)
        require(digest == row["sha256"], "Source SHA-256 mismatch; create a new reviewed version.")
        require(digest not in seen_hashes, "Duplicate PDF content across the manifest.")
        permission_hash = sha256(read_approved(root, APPROVED[path]).replace(b"\r\n", b"\n"))
        seen_ids.add(paper_id)
        seen_hashes.add(digest)
        questions = row["questions"]
        require(isinstance(questions, list) and questions, "Paper has no questions.")
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            resolved = []
            for q in questions:
                strict_keys(q, ["id", "question", "answer", "page", "quote"])
                require(
                    all(
                        isinstance(q[k], str) and q[k].strip()
                        for k in ("id", "question", "answer", "quote")
                    ),
                    "Question fields must be nonempty strings.",
                )
                require(q["id"] not in seen_questions, "Duplicate question ID.")
                seen_questions.add(q["id"])
                require(
                    type(q["page"]) is int and 1 <= q["page"] <= len(pdf), "Invalid evidence page."
                )
                text = pdf[q["page"] - 1].get_text("text")
                start = text.find(q["quote"])
                require(
                    start >= 0 and text.find(q["quote"], start + 1) < 0,
                    "Evidence quote missing or ambiguous on its page.",
                )
                resolved.append(
                    {
                        **q,
                        "source_id": f"{paper_id}:p{q['page']}",
                        "start_offset": start,
                        "end_offset": start + len(q["quote"]),
                    }
                )
            rows.append(
                {
                    **row,
                    "page_count": len(pdf),
                    "permission_evidence_sha256": permission_hash,
                    "questions": sorted(resolved, key=lambda q: q["id"]),
                }
            )
    snapshot = {
        **catalog,
        "parser": {"name": "PyMuPDF get_text(text)", "version": pymupdf.VersionBind},
        "offset_convention": "0-based Python Unicode characters; exclusive end; raw page text",
        "counts": {
            "development_papers": len(rows),
            "held_out_papers": 0,
            "questions": len(seen_questions),
        },
        "papers": sorted(rows, key=lambda row: row["id"]),
    }
    return (json.dumps(snapshot, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def materialize(root, version, *, verify=False):
    require(re.fullmatch(r"v[1-9][0-9]*", version), "Invalid dataset version.")
    catalog = json.loads(
        (root / "evaluation/manifests" / f"{version}.json").read_text(encoding="utf-8")
    )
    data = build_snapshot(root, catalog, version)
    output = root / "evaluation/snapshots" / f"{version}.json"
    if verify or output.exists():
        require(
            output.is_file() and output.read_bytes() == data,
            "Snapshot differs or missing; do not overwrite a published version.",
        )
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(data)
    print(f"DATASET PASS: {version}; SHA-256 {sha256(data)}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["materialize", "verify"])
    parser.add_argument("--version", default="v1")
    args = parser.parse_args()
    try:
        materialize(ROOT, args.version, verify=args.action == "verify")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"DATASET FAILED: {exc}\n")


if __name__ == "__main__":
    main()
