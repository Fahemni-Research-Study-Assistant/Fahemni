
"""Tests for the shared Ollama generation adapter."""

from unittest.mock import Mock

import pytest
from app.rag.generation import RAGGenerator
from pydantic import ValidationError


def test_generator_returns_content():
    client = Mock()
    client.model_name = "qwen2.5:3b"
    client.chat_json.return_value = {
        "content": "Grounded answer [paper_001:p1]."
    }

    generator = RAGGenerator(client)

    result = generator("Explain RAG.")

    assert result == "Grounded answer [paper_001:p1]."
    client.chat_json.assert_called_once()


def test_generator_preserves_model_name():
    client = Mock()
    client.model_name = "qwen2.5:3b"

    generator = RAGGenerator(client)

    assert generator.model_name == "qwen2.5:3b"


def test_generator_sends_schema():
    client = Mock()
    client.chat_json.return_value = {"content": "Answer."}

    generator = RAGGenerator(client)
    generator("Explain RAG.")

    arguments = client.chat_json.call_args.kwargs

    assert arguments["user"] == "Explain RAG."
    assert "content" in arguments["schema"]["properties"]


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"content": ""},
        {"content": "   "},
        {"content": "Answer.", "unexpected": True},
    ],
)
def test_generator_rejects_invalid_reply(reply):
    client = Mock()
    client.chat_json.return_value = reply

    generator = RAGGenerator(client)

    with pytest.raises(ValidationError):
        generator("Explain RAG.")


def test_generator_propagates_client_failure():
    client = Mock()
    client.chat_json.side_effect = RuntimeError(
        "Ollama unavailable"
    )

    generator = RAGGenerator(client)

    with pytest.raises(RuntimeError, match="Ollama unavailable"):
        generator("Explain RAG.")
