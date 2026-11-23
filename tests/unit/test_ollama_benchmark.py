
"""Unit tests for the Ollama benchmark."""

import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

BENCHMARK_PATH = (
    Path(__file__).resolve().parents[2]
    / "ai-models"
    / "inference"
    / "benchmark_ollama.py"
)

spec = importlib.util.spec_from_file_location(
    "benchmark_ollama", BENCHMARK_PATH
)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(
            {
                "model": "qwen2.5:3b",
                "total_duration": 2_000_000_000,
                "load_duration": 100_000_000,
                "prompt_eval_count": 20,
                "eval_count": 50,
                "eval_duration": 1_000_000_000,
                "response": "RAG retrieves relevant documents.",
            }
        ).encode("utf-8")


def test_run_inference_returns_metrics():
    with patch.object(
        benchmark.urllib.request,
        "urlopen",
        return_value=FakeResponse(),
    ):
        result = benchmark.run_inference("qwen2.5:3b")

    assert result["ollama_total_seconds"] == 2.0
    assert result["load_seconds"] == 0.1
    assert result["prompt_tokens"] == 20
    assert result["generated_tokens"] == 50
    assert result["tokens_per_second"] == 50.0
    assert result["response"] == "RAG retrieves relevant documents."


def test_zero_eval_duration_does_not_divide_by_zero():
    class ZeroDurationResponse(FakeResponse):
        def read(self):
            data = json.loads(super().read())
            data["eval_duration"] = 0
            return json.dumps(data).encode("utf-8")

    with patch.object(
        benchmark.urllib.request,
        "urlopen",
        return_value=ZeroDurationResponse(),
    ):
        result = benchmark.run_inference("qwen2.5:3b")

    assert result["tokens_per_second"] == 0
