"""Read-only verification of saved-record provenance; never export private row content."""

import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict

import pymupdf
from sqlalchemy import create_engine, text

from scripts import week6_release as release
from scripts.week7_artifacts import ROOT, approved_payload

TABLES = (
    "papers", "passages", "notes", "jargon_entries", "saved_concepts", "concept_evidence",
    "concept_graph_states", "collections", "collection_papers", "extraction_records",
    "extraction_fields", "extraction_evidence", "correction_history", "batch_runs",
    "jobs", "workflow_jobs", "audio_records", "audio_sources",
)
HEX = re.compile(r"[0-9a-f]{64}")
COVERAGE = (
    "approved_papers_mapped", "source_linked_notes", "paper_jargon", "concept_evidence",
    "graph_states", "known_concepts", "collection_members", "reported_fields",
    "corrections", "populated_batch_fields", "checkpoint_jobs", "completed_extractions",
    "completed_audio", "audio_source_slices", "transcript_segments", "pending_jobs",
)


def compact(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def sha(value):
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def valid_hash(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def index(rows, key):
    return {row[key]: row for row in rows}


def group(rows, key):
    result = defaultdict(list)
    for row in rows:
        result[row[key]].append(row)
    return result


def verify_records(rows, approved, audio_bytes, *, require_coverage=False):
    """Validate record relationships independent of FK constraints and full-row fingerprints.

    Rows are mappings read from a repeatable read transaction. Only aggregate
    counts and fixed rule names leave this function.
    """
    checks, errors, coverage, limitations = Counter(), Counter(), Counter(), Counter()

    def check(rule, condition):
        checks[rule] += 1
        if not condition:
            errors[rule] += 1
        return bool(condition)

    papers = index(rows["papers"], "paper_id")
    passages = index(rows["passages"], "passage_id")
    by_paper = group(rows["passages"], "paper_id")

    def link(paper_id, passage_id, page, quote=None, *, optional=False):
        paper = papers.get(paper_id)
        check("source-page-range", paper is not None and (
            page is None or 1 <= page <= paper["page_count"]
        ))
        if passage_id is None and optional:
            check("quote-requires-source", quote is None)
            return
        passage = passages.get(passage_id)
        if check("same-paper-passage", passage is not None and passage["paper_id"] == paper_id):
            check("source-page-matches", passage["page_number"] == page)
            if quote is not None:
                check("quote-in-passage", bool(compact(quote))
                      and compact(quote) in compact(passage["text"]))

    for paper in papers.values():
        digest = paper["content_hash"]
        if digest is None:
            limitations["papers_without_pdf_hash"] += 1
        else:
            check("paper-hash-format", valid_hash(digest))
        if digest in approved:
            expected_pages = approved[digest]
            stored = by_paper[paper["paper_id"]]
            match = (
                paper["page_count"] == len(expected_pages)
                and sorted((p["page_number"], p["text"]) for p in stored)
                == list(enumerate(expected_pages, 1))
            )
            if check("approved-pdf-exact-page-text", match):
                coverage["approved_papers_mapped"] += 1
        else:
            limitations["papers_not_in_approved_catalog"] += 1
    for p in passages.values():
        link(p["paper_id"], p["passage_id"], p["page_number"])
        check("runtime-source-id", p["source_id"] == f"{p['paper_id']}:p{p['page_number']}")
    for note in rows["notes"]:
        link(note["paper_id"], note["passage_id"], note["page_number"], optional=True)
        if note["passage_id"] is not None:
            coverage["source_linked_notes"] += 1
        else:
            limitations["notes_without_passage"] += 1
    for jargon in rows["jargon_entries"]:
        paper_origin = jargon["explanation_origin"] == "paper"
        check("paper-jargon-evidence", not paper_origin or (
            jargon["passage_id"] is not None and bool(compact(jargon["quote"]))
        ))
        link(jargon["paper_id"], jargon["passage_id"], jargon["page_number"],
             jargon["quote"], optional=not paper_origin)
        coverage["paper_jargon"] += int(paper_origin)

    concepts = index(rows["saved_concepts"], "record_id")
    concept_evidence = group(rows["concept_evidence"], "concept_record_id")
    for concept in concepts.values():
        check("concept-has-evidence", bool(concept_evidence[concept["record_id"]]))
        coverage["known_concepts"] += int(concept["is_known"])
    for evidence in rows["concept_evidence"]:
        concept = concepts.get(evidence["concept_record_id"])
        check("concept-evidence-owner", concept is not None
              and concept["paper_id"] == evidence["paper_id"])
        check("concept-quote-nonempty", bool(compact(evidence["quote"])))
        link(evidence["paper_id"], evidence["passage_id"], evidence["page_number"],
             evidence["quote"])
        coverage["concept_evidence"] += 1
    concept_papers = group(rows["saved_concepts"], "paper_id")
    for graph in rows["concept_graph_states"]:
        members = concept_papers[graph["paper_id"]]
        ids = {c["concept_id"] for c in members}
        order = graph["learning_order"]
        good = isinstance(order, list) and all(isinstance(item, str) for item in order)
        if check("graph-order", good and bool(ids) and set(order) == ids and len(order) == len(ids)):
            position = {item: i for i, item in enumerate(order)}
            pairs = []
            for edge in graph["edges"]:
                first, second = edge.get("prerequisite_id"), edge.get("dependent_id")
                check("graph-edge-order", first in position and second in position
                      and position[first] < position[second])
                pairs.append((first, second))
            check("graph-edge-unique", len(pairs) == len(set(pairs)))
        check("graph-version", graph["schema_version"] in ("1.0", "1.1"))
        if graph["schema_version"] == "1.1":
            check("graph-model-score", bool(graph["model"])
                  and all(c["relevance_score"] is not None for c in members))
        coverage["graph_states"] += 1

    collections = index(rows["collections"], "collection_id")
    members = {(r["collection_id"], r["paper_id"]) for r in rows["collection_papers"]}
    for collection, paper in members:
        check("collection-member", collection in collections and paper in papers)
        coverage["collection_members"] += 1
    extractions = index(rows["extraction_records"], "extraction_id")
    fields = index(rows["extraction_fields"], "field_record_id")
    evidence_by_field = group(rows["extraction_evidence"], "field_record_id")
    history_by_field = group(rows["correction_history"], "field_record_id")
    for e in extractions.values():
        check("extraction-member", (e["collection_id"], e["paper_id"]) in members)
        check("extraction-input-hash", valid_hash(e["input_sha256"]))
        revisions = sum(f["version"] - 1 for f in fields.values()
                        if f["extraction_id"] == e["extraction_id"])
        check("extraction-revision", e["revision"] == 1 + revisions)
        if not e["model"] or not e["prompt_version"]:
            limitations["extractions_without_model_or_prompt"] += 1

    def current_state(field):
        return {
            **{key: field[key] for key in (
                "field_id", "status", "value", "reason", "review_state", "version"
            )},
            "evidence": [{
                "paper_id": str(ev["paper_id"]), "passage_id": str(ev["passage_id"]),
                "page": ev["page"], "quote": ev["quote"],
            } for ev in evidence_by_field[field["field_record_id"]]],
        }

    def normalized_state(state):
        result = dict(state)
        if isinstance(result.get("evidence"), list):
            result["evidence"] = sorted(result["evidence"], key=lambda e: json.dumps(e, sort_keys=True))
        return result

    # Historical evidence is stored in JSON rather than FK columns.
    passage_strings = {str(k): v for k, v in passages.items()}

    def history_evidence(state, paper_id):
        for ev in state.get("evidence", []):
            passage = passage_strings.get(ev.get("passage_id"))
            check("historical-evidence-source", passage is not None
                  and ev.get("paper_id") == str(paper_id) == str(passage["paper_id"])
                  and ev.get("page") == passage["page_number"]
                  and bool(compact(ev.get("quote")))
                  and compact(ev["quote"]) in compact(passage["text"]))

    for field_id, field in fields.items():
        extraction = extractions.get(field["extraction_id"])
        check("field-extraction-owner", extraction is not None
              and extraction["paper_id"] == field["paper_id"])
        if field["status"] == "reported":
            check("reported-field-evidence", bool(evidence_by_field[field_id]))
            coverage["reported_fields"] += 1
        for ev in evidence_by_field[field_id]:
            check("extraction-evidence-owner", ev["paper_id"] == field["paper_id"])
            check("extraction-quote-nonempty", bool(compact(ev["quote"])))
            link(ev["paper_id"], ev["passage_id"], ev["page"], ev["quote"])
        original = field["original"]
        # Original model output has the FieldValue keys, not version/review_state.
        previous = {**original, "version": 1, "review_state": "unreviewed"}
        history_evidence(previous, field["paper_id"])
        history = sorted(history_by_field[field_id], key=lambda h: h["version"])
        check("correction-contiguous-versions",
              [h["version"] for h in history] == list(range(2, field["version"] + 1)))
        for h in history:
            check("correction-before-chain", normalized_state(h["before"]) == normalized_state(previous))
            check("correction-after-version", h["after"].get("version") == h["version"]
                  and h["after"].get("field_id") == field["field_id"])
            history_evidence(h["before"], field["paper_id"])
            history_evidence(h["after"], field["paper_id"])
            previous = h["after"]
            coverage["corrections"] += 1
        check("correction-current-state", normalized_state(previous)
              == normalized_state(current_state(field)))

    batches = index(rows["batch_runs"], "batch_id")
    jobs = index(rows["jobs"], "job_id")
    workflows = index(rows["workflow_jobs"], "job_id")
    extraction_ids = {str(k): v for k, v in extractions.items()}
    audio_ids = {str(r["audio_id"]): r for r in rows["audio_records"]}
    for batch in batches.values():
        check("batch-collection", batch["collection_id"] in collections)
        check("batch-request-hash", valid_hash(batch["request_sha256"]))
        if batch["fields"] is None:
            limitations["legacy_batches_without_fields"] += 1
        else:
            ids = [f.get("field_id") for f in batch["fields"]]
            check("batch-field-ids", bool(ids) and all(ids) and len(ids) == len(set(ids)))
            coverage["populated_batch_fields"] += 1
    for workflow in workflows.values():
        job = jobs.get(workflow["job_id"])
        if not check("workflow-job-owner", job is not None):
            continue
        check("workflow-request-hash", valid_hash(workflow["request_sha256"]))
        if workflow["cursor"]:
            coverage["checkpoint_jobs"] += 1
        if job["status"] in ("queued", "started", "failed"):
            coverage["pending_jobs"] += 1
        if workflow["batch_id"] is not None:
            batch = batches.get(workflow["batch_id"])
            check("workflow-batch-owner", batch is not None
                  and batch["collection_id"] == workflow["collection_id"]
                  and (workflow["collection_id"], job["paper_id"]) in members)
        if job["status"] == "finished" and job["job_type"] in ("extraction", "audio"):
            kind = job["job_type"]
            result = workflow["result"] or {}
            target = (extraction_ids if kind == "extraction" else audio_ids).get(
                result.get(f"{kind}_id")
            )
            check("finished-job-result-origin", result.get("kind") == kind and target is not None
                  and target["paper_id"] == job["paper_id"]
                  and (target["collection_id"] == workflow["collection_id"] if kind == "extraction"
                       else target["job_id"] == job["job_id"]))
            check("finished-job-completion-hash", valid_hash(workflow["completion_sha256"]))
            if kind == "extraction":
                coverage["completed_extractions"] += 1

    sources = group(rows["audio_sources"], "audio_id")
    for audio in rows["audio_records"]:
        aid = audio["audio_id"]
        job = jobs.get(audio["job_id"])
        check("audio-job-owner", job is not None and job["paper_id"] == audio["paper_id"]
              and job["job_type"] == "audio" and job["job_id"] in workflows)
        items = sorted(sources[aid], key=lambda s: s["position"])
        check("audio-source-order", bool(items)
              and [s["position"] for s in items] == list(range(len(items))))
        previous = None
        for s in items:
            passage = passages.get(s["passage_id"])
            check("audio-source-paper", s["paper_id"] == audio["paper_id"])
            link(s["paper_id"], s["passage_id"], s["page_number"])
            if passage is not None:
                start, end = s["start_offset"], s["end_offset"]
                check("audio-source-snapshot", s["source_id"] == passage["source_id"]
                      and sha(passage["text"]) == s["passage_sha256"]
                      and 0 <= start < end <= len(passage["text"])
                      and passage["text"][start:end] == s["text"])
            if previous:
                check("audio-source-nonoverlap", s["page_number"] > previous["page_number"]
                      or (s["page_number"] == previous["page_number"]
                          and s["start_offset"] >= previous["end_offset"]))
            previous = s
            coverage["audio_source_slices"] += 1
        check("audio-input-provenance", audio["input_text"] == "\n".join(s["text"] for s in items)
              and sha(audio["input_text"]) == audio["input_sha256"])
        complete = audio["byte_count"] is not None
        check("audio-job-completion-state", job is not None and (job["status"] == "finished") == complete)
        if complete:
            data = audio_bytes(aid)
            check("audio-bytes-integrity", data is not None and len(data) == audio["byte_count"]
                  and sha(data) == audio["audio_sha256"])
            segments = audio["segments"]
            check("audio-transcript-text", bool(segments) and audio["transcript"]
                  == "\n".join(s["text"] for s in segments))
            for segment in segments:
                positions = segment["source_positions"]
                check("audio-segment-source-positions", bool(positions)
                      and len(set(positions)) == len(positions)
                      and all(type(p) is int and 0 <= p < len(items) for p in positions))
                coverage["transcript_segments"] += 1
            check("read-aloud-input-match", audio["kind"] != "read_aloud"
                  or audio["transcript"] == audio["input_text"])
            coverage["completed_audio"] += 1

    missing = [key for key in COVERAGE if not coverage[key]]
    if coverage["approved_papers_mapped"] != len(approved):
        missing.append("all_approved_papers_mapped")
    return {
        "format_version": 1,
        "status": "failed" if errors or (require_coverage and missing) else "passed",
        "coverage_required": require_coverage,
        "row_counts": {key: len(rows[key]) for key in TABLES},
        "coverage": {key: coverage[key] for key in COVERAGE},
        "unexercised_coverage": missing,
        "checks": dict(sorted(checks.items())),
        "violations": dict(sorted(errors.items())),
        "limitations": dict(sorted(limitations.items())),
    }


def approved_pages(root=ROOT, catalog_version="v1"):
    """Map only local project-original PDF bytes; never import held-out metadata."""
    if catalog_version == "v1":
        files = approved_payload(root)
        snapshot = json.loads(files["evaluation/snapshots/v1.json"])
        papers = snapshot["papers"]

        def get_pdf(item):
            return files[item["path"]]
    elif catalog_version == "v2":
        from scripts import week7_handoff as handoff

        snapshot = json.loads(handoff.verified_payload(root)[handoff.SNAPSHOT])
        papers = snapshot["development"]

        def get_pdf(item):
            data = handoff.read(root, item["path"], binary=True)
            if sha(data) != item["sha256"]:
                raise ValueError("Development PDF changed during verification.")
            return data
    else:
        raise ValueError("Unsupported catalog version.")
    approved = {}
    for item in papers:
        with pymupdf.open(stream=get_pdf(item), filetype="pdf") as pdf:
            approved[item["sha256"]] = [p.get_text("text") for p in pdf]
    return approved


def audit(url, expected_head, *, require_coverage=False, root=ROOT, catalog_version="v1"):
    url = release.database_url(url)
    approved = approved_pages(root, catalog_version)
    release.migration_preflight(expected_head, expected_head)
    engine = create_engine(url, isolation_level="REPEATABLE READ", connect_args={"connect_timeout": 10})
    try:
        with engine.begin() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '120s'"))
            revisions = conn.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all()
            if revisions != [expected_head]:
                raise ValueError("Database revision differs from the reviewed candidate.")
            records = {}
            for table in TABLES:
                columns = "*" if table != "audio_records" else (
                    "audio_id,paper_id,job_id,kind,input_text,input_sha256,transcript,"
                    "segments,byte_count,audio_sha256"
                )
                records[table] = conn.execute(text(f"SELECT {columns} FROM public.{table}")).mappings().all()

            def audio_bytes(aid):
                return conn.execute(text(
                    "SELECT audio_data FROM public.audio_records WHERE audio_id=:aid"
                ), {"aid": aid}).scalar_one()

            result = verify_records(records, approved, audio_bytes, require_coverage=require_coverage)
            result["alembic_revision"] = expected_head
            if catalog_version == "v2":
                result["catalog_version"] = catalog_version
            return result
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--require-coverage", action="store_true")
    parser.add_argument("--catalog-version", choices=["v1", "v2"], default="v1")
    args = parser.parse_args()
    try:
        result = audit(os.environ["DATABASE_URL"], args.expected_head,
                       require_coverage=args.require_coverage, catalog_version=args.catalog_version)
        print(json.dumps(result, indent=2))
        if result["status"] != "passed":
            parser.exit(1, "PROVENANCE BLOCKED: inspect the fixed rule counts locally.\n")
    except Exception:  # noqa: BLE001 - do not expose raw DB rows, credentials or SQL errors
        parser.exit(1, "PROVENANCE BLOCKED: check schema, connectivity and approved inputs locally.\n")


if __name__ == "__main__":
    main()
