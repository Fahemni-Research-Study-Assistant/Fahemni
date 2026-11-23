
"""Unit tests for the Fahemni BGE + FAISS retrieval prototype."""

import importlib.util
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "ai-models"
    / "inference"
    / "retrieval_prototype.py"
)

spec = importlib.util.spec_from_file_location(
    "retrieval_prototype", MODULE_PATH
)
retrieval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retrieval)


class FakeEmbeddingModel:
    """Deterministic embeddings without downloading a model."""

    def encode(self, texts, **kwargs):
        vectors = {
            retrieval.SAMPLE_PASSAGES[0].text: [1.0, 0.0],
            retrieval.SAMPLE_PASSAGES[1].text: [0.8, 0.6],
            retrieval.SAMPLE_PASSAGES[2].text: [0.0, 1.0],
            retrieval.SAMPLE_PASSAGES[3].text: [0.2, 0.98],
            "retrieval question": [1.0, 0.0],
            "image question": [0.0, 1.0],
        }
        return np.asarray([vectors[text] for text in texts], dtype=np.float32)


@pytest.fixture
def retriever():
    with patch.object(
        retrieval,
        "SentenceTransformer",
        return_value=FakeEmbeddingModel(),
    ):
        instance = retrieval.SemanticRetriever()
        instance.build_index(retrieval.SAMPLE_PASSAGES)
    return instance


def test_retrieval_returns_relevant_passage(retriever):
    results = retriever.search("retrieval question", top_k=1)

    assert len(results) == 1
    assert results[0]["paper_id"] == "paper_001"
    assert results[0]["passage_id"] == "p1"


def test_retrieval_respects_paper_filter(retriever):
    results = retriever.search(
        "retrieval question",
        top_k=2,
        paper_id="paper_002",
    )

    assert len(results) == 2
    assert all(result["paper_id"] == "paper_002" for result in results)


def test_retrieval_rejects_empty_query(retriever):
    with pytest.raises(ValueError, match="Query cannot be empty"):
        retriever.search("   ")


def test_retrieval_rejects_invalid_top_k(retriever):
    with pytest.raises(ValueError, match="top_k must be at least 1"):
        retriever.search("retrieval question", top_k=0)


def test_retrieval_requires_index():
    with patch.object(
        retrieval,
        "SentenceTransformer",
        return_value=FakeEmbeddingModel(),
    ):
        instance = retrieval.SemanticRetriever()

    with pytest.raises(RuntimeError, match="Build the index"):
        instance.search("retrieval question")


def test_retrieval_rejects_empty_passages():
    with patch.object(
        retrieval,
        "SentenceTransformer",
        return_value=FakeEmbeddingModel(),
    ):
        instance = retrieval.SemanticRetriever()

    with pytest.raises(ValueError, match="no passages"):
        instance.build_index([])
