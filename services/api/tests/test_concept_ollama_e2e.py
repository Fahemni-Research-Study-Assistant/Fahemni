"""Real-model check with Ollama/Qwen on the committed sample paper (review finding 4).

Skipped by default (CI has no Ollama). Run locally, from services/api:
    $env:RUN_OLLAMA_TESTS = "1"; python -m pytest tests/test_concept_ollama_e2e.py -v -s
"""

import os
import time
from pathlib import Path

import pytest

from app.concepts.builder import _text_problem, build_concept_graph
from app.concepts.contract import ConceptGraph
from app.llm.ollama import LLMUnavailableError, OllamaClient
from app.services.pdf_extractor import extract_pdf

SAMPLE = Path(__file__).parent / "fixtures" / "sample_concept_paper.pdf"

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_OLLAMA_TESTS") != "1",
    reason="needs a running Ollama with the model downloaded; set RUN_OLLAMA_TESTS=1",
)


def test_real_model_builds_a_grounded_graph():
    extracted = extract_pdf(SAMPLE.read_bytes())
    pages = {p["page_number"]: p["text"] for p in extracted["pages"]}
    paper = {
        "paper_id": extracted["paper_id"],
        "passages": [
            {"passage_id": p["source_id"], "page_number": p["page_number"], "text": p["text"]}
            for p in extracted["pages"]
        ],
    }

    started = time.perf_counter()
    try:
        graph = build_concept_graph(paper, OllamaClient())
    except LLMUnavailableError as exc:
        pytest.fail(f"Ollama is not ready: {exc}")
    elapsed = time.perf_counter() - started

    ConceptGraph.model_validate(graph)
    labels = [c["label"].casefold() for c in graph["concepts"]]
    print(f"\n{len(labels)} concepts, {len(graph['edges'])} links in {elapsed:.1f}s: {labels}")
    print("warnings:", graph["warnings"])

    assert len(graph["concepts"]) >= 3
    # The model's exact concept list varies between runs; require the paper's topics.
    topics = ["gradient descent", "derivative", "gradient", "learning rate", "loss function",
              "backpropagation", "overfitting", "validation"]
    found = {topic for topic in topics if any(topic in label for label in labels)}
    assert len(found) >= 3, found
    flat = {page: " ".join(text.split()).casefold() for page, text in pages.items()}
    for concept in graph["concepts"]:
        # Phase 2 review: explanations must be real sentences, not labels like "P1:1".
        for field in ("explanation", "relevance"):
            assert _text_problem(concept[field], concept["label"]) is None, (field, concept)
        for evidence in concept["evidence"]:
            quote = " ".join(evidence["quote"].split()).casefold()
            assert quote in flat[evidence["page"]], (concept["label"], evidence)
