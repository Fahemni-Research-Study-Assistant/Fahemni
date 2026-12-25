from pathlib import Path

import pytest
from app.rag.week6_review import fingerprint, podcast_checks, read_manifest, verify_freeze

ROOT = Path(__file__).resolve().parents[2]


def test_release_source_freeze():
    verify_freeze(ROOT, read_manifest(ROOT))


def test_line_endings_do_not_change_hash(tmp_path):
    path = tmp_path / "source.py"
    path.write_bytes(b"a\r\nb\r\n")
    before = fingerprint(path)
    path.write_bytes(b"a\nb\n")
    assert fingerprint(path) == before
    path.write_bytes(b"a\nc\n")
    assert fingerprint(path) != before


def test_changed_inventory_rejected():
    manifest = read_manifest(ROOT)
    manifest["source_sha256"].pop(next(iter(manifest["source_sha256"])))
    with pytest.raises(ValueError, match="inventory"):
        verify_freeze(ROOT, manifest)


def test_podcast_evidence_and_metadata():
    paper = {"paper_id": "a", "passages": [{"passage_id": "p", "page_number": 1,
                                           "source_id": "s", "text": "Evidence text."}]}
    evidence = {"paper_id": "a", "passage_id": "p", "page_number": 1,
                "source_id": "s", "quote": "Evidence text."}
    text = "Evidence " * 150
    result = {"mode": "lecture", "transcript": text, "segments": [
        {"speaker_role": "narrator", "text": text, "evidence": [evidence]}],
        "generation": {"duration_minutes_requested": 1, "generation_strategy": "llm"}}
    checks = podcast_checks(result, paper)
    assert checks["evidence_valid"] == 1
    assert checks["duration_pass"] and checks["transcript_pass"]
    evidence["paper_id"] = "other"
    assert podcast_checks(result, paper)["evidence_valid"] == 0
    evidence["paper_id"] = "a"
    evidence["quote"] = "invented"
    assert podcast_checks(result, paper)["evidence_valid"] == 0


def test_canonical_citations_required():
    from app.rag.rag_schemas import Citation, RetrievedPassage
    from app.rag.week6_review import check_citations

    passage = RetrievedPassage(paper_id="a", passage_id="p", text="Evidence",
                               score=1, page_number=1, source_id="s")
    citation = Citation(paper_id="a", passage_id="p", page_number=1, source_id="s")
    assert check_citations([citation], [passage], "a")
    assert not check_citations([], [passage], "a")
    assert not check_citations([citation.model_copy(update={"page_number": 2})], [passage], "a")
    assert not check_citations([citation.model_copy(update={"paper_id": "b"})], [passage], "a")


@pytest.mark.parametrize("key,value", [("default_top_k", 5), ("chunk_size", 500),
    ("overlap", 0), ("normalize_embeddings", False), ("model", "other"),
    ("backend", "other"), ("max_context_chars", 4000)])
def test_retrieval_drift_rejected(key, value):
    manifest = read_manifest(ROOT)
    manifest["retrieval"][key] = value
    with pytest.raises(ValueError, match="retrieval"):
        verify_freeze(ROOT, manifest)


@pytest.mark.parametrize("key", ["ollama_digest", "bge_revision"])
def test_identity_drift_rejected(key):
    from app.rag.week6_review import verify_identities

    manifest = read_manifest(ROOT)
    verify_identities(manifest["model_identities"])
    manifest["model_identities"][key] = "wrong"
    with pytest.raises(ValueError, match="identity"):
        verify_freeze(ROOT, manifest)
    with pytest.raises(ValueError, match="identity"):
        verify_identities(manifest["model_identities"])
