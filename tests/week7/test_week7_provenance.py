"""Audit guard tests independent of the real API recovery rehearsal."""

import json

from scripts import week7_provenance as provenance


def test_empty_database_is_not_evidence_of_final_coverage():
    rows = {table: [] for table in provenance.TABLES}
    normal = provenance.verify_records(rows, {"a": ["text"]}, lambda _: None)
    assert normal["status"] == "passed"
    assert normal["unexercised_coverage"]
    required = provenance.verify_records(rows, {"a": ["text"]}, lambda _: None, require_coverage=True)
    assert required["status"] == "failed"
    assert required["violations"] == {}


def test_bad_page_and_foreign_quote_are_detected_without_private_data():
    rows = {table: [] for table in provenance.TABLES}
    rows["papers"] = [
        {"paper_id": "p1", "page_count": 2, "content_hash": None},
        {"paper_id": "p2", "page_count": 1, "content_hash": None},
    ]
    rows["passages"] = [
        {"paper_id": "p1", "passage_id": "secret-id", "page_number": 1,
         "source_id": "p1:p1", "text": "private text"},
    ]
    rows["notes"] = [{"paper_id": "p1", "passage_id": "secret-id", "page_number": 2}]
    rows["jargon_entries"] = [
        {"paper_id": "p2", "passage_id": "secret-id", "page_number": 1,
         "explanation_origin": "paper", "quote": "private quote"},
    ]
    result = provenance.verify_records(rows, {}, lambda _: None)
    assert result["status"] == "failed"
    assert result["violations"]["same-paper-passage"] == 1
    assert result["violations"]["source-page-matches"] == 1
    serialized = json.dumps(result)
    assert "secret-id" not in serialized and "private text" not in serialized
    assert "private quote" not in serialized


def test_approved_content_hash_requires_exact_extracted_pages():
    rows = {table: [] for table in provenance.TABLES}
    digest = "a" * 64
    rows["papers"] = [{"paper_id": "p", "page_count": 1, "content_hash": digest}]
    rows["passages"] = [
        {"paper_id": "p", "passage_id": "x", "page_number": 1, "source_id": "p:p1",
         "text": "changed text"},
    ]
    result = provenance.verify_records(rows, {digest: ["original text"]}, lambda _: None)
    assert result["violations"]["approved-pdf-exact-page-text"] == 1
    assert result["coverage"]["approved_papers_mapped"] == 0
