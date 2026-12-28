"""Release freeze and structural evidence checks for the Week 6 workstream."""

import hashlib
import json
from pathlib import Path

FROZEN_ENV = {
    "OLLAMA_MODEL": "qwen2.5:3b",
    "OLLAMA_NUM_CTX": "16384",
    "OLLAMA_TEMPERATURE": "0",
    "OLLAMA_TIMEOUT": "600",
    "PODCAST_TEMPERATURE": "0.2",
}
FROZEN_RETRIEVAL = {
    "model": "BAAI/bge-small-en-v1.5", "backend": "FAISS IndexFlatIP",
    "normalize_embeddings": True, "default_top_k": 3,
    "max_context_chars": 6000, "chunk_size": 1000, "overlap": 150,
}
FROZEN_IDENTITIES = {
    "ollama_digest": "357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b",
    "bge_revision": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
}


def verify_identities(observed: dict) -> None:
    if observed != FROZEN_IDENTITIES:
        raise ValueError("Frozen model identity mismatch")


def verify_retrieval(observed: dict) -> None:
    if observed != FROZEN_RETRIEVAL:
        raise ValueError("Frozen retrieval configuration mismatch")


FROZEN_FILES = (
    "services/api/app/llm/ollama.py",
    "services/api/app/rag/api_schemas.py",
    "services/api/app/rag/rag_schemas.py",
    "services/api/app/rag/generation.py",
    "services/api/app/rag/pipeline.py",
    "services/api/app/rag/study_features.py",
    "services/api/app/rag/retrieval_prototype.py",
    "services/api/app/rag/passage_preparation.py",
    "services/api/app/rag/citation_validator.py",
    "services/api/app/routers/rag.py",
    "services/api/app/routers/podcast.py",
    "services/api/app/audio_podcast.py",
    "services/api/app/concepts/prompt.py",
    "services/api/app/concepts/builder.py",
    "services/api/app/concepts/links.py",
)


def fingerprint(path: Path) -> str:
    """Ignore checkout line-ending differences, not source changes."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_freeze(root: Path, manifest: dict) -> None:
    verify_retrieval(manifest["retrieval"])
    verify_identities(manifest["model_identities"])
    expected = manifest["source_sha256"]
    if set(expected) != set(FROZEN_FILES) or manifest["environment"] != FROZEN_ENV:
        raise ValueError("Freeze inventory or settings changed")
    changed = [name for name in FROZEN_FILES if fingerprint(root / name) != expected[name]]
    if changed:
        raise ValueError("Frozen source changed: " + ", ".join(changed))


def check_citations(citations, passages, paper_id: str) -> bool:
    """Check canonical identity and metadata, not semantic entailment."""
    from app.rag.citation_validator import CitationValidationError, validate_citations

    if not citations:
        return False
    try:
        return list(citations) == validate_citations(citations, passages, paper_id)
    except CitationValidationError:
        return False


def podcast_checks(result: dict, paper: dict) -> dict:
    sources = {str(p["passage_id"]): p for p in paper["passages"]}
    segments = result["segments"]
    evidence = [e for segment in segments for e in segment["evidence"]]
    valid = 0
    for item in evidence:
        source = sources.get(item["passage_id"])
        if (source and item["paper_id"] == paper["paper_id"]
                and item["page_number"] == source["page_number"]
                and item["source_id"] == source["source_id"]
                and item["quote"].strip()
                and " ".join(item["quote"].split()) in " ".join(source["text"].split())):
            valid += 1
    roles = {"lecture": {"narrator"}, "interview": {"host", "guest"},
             "two_host": {"host_a", "host_b"}}
    words = sum(len(s["text"].split()) for s in segments)
    target = result["generation"]["duration_minutes_requested"] * 150
    return {
        "evidence_valid": valid,
        "evidence_total": len(evidence),
        "all_segments_cited": bool(segments) and all(s["evidence"] for s in segments),
        "speaker_roles_pass": {s["speaker_role"] for s in segments} == roles[result["mode"]],
        "transcript_pass": result["transcript"] == "\n".join(s["text"] for s in segments),
        "duration_pass": 0.75 * target <= words <= 1.25 * target,
        "word_count": words,
        "strategy": result["generation"]["generation_strategy"],
    }


def read_manifest(root: Path) -> dict:
    return json.loads((root / "evaluation/week6-rag/freeze.json").read_text(encoding="utf-8"))
