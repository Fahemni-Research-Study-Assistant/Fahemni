
"""Tests for Fahemni's MLflow experiment logger."""

import importlib.util
import json
import sys
from pathlib import Path

import mlflow
import pytest

MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "ai-models"
    / "inference"
    / "log_mlflow_experiment.py"
)

spec = importlib.util.spec_from_file_location(
    "log_mlflow_experiment",
    MODULE_PATH,
)
experiment = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = experiment
spec.loader.exec_module(experiment)


@pytest.fixture
def benchmark_file(tmp_path):
    """Create a synthetic benchmark result."""
    path = tmp_path / "benchmark.json"
    path.write_text(
        json.dumps(
            {
                "model": "qwen2.5:3b",
                "runs": 3,
                "average_latency_seconds": 8.428,
                "average_tokens_per_second": 77.6,
            }
        ),
        encoding="utf-8",
    )
    return path


def test_missing_benchmark_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        experiment.log_benchmark(
            tmp_path / "missing.json",
            tmp_path / "mlruns",
        )


def test_missing_required_field(tmp_path):
    path = tmp_path / "incomplete.json"
    path.write_text(
        json.dumps({"model": "qwen2.5:3b"}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Missing benchmark field"):
        experiment.log_benchmark(
            path,
            tmp_path / "mlruns",
        )


def test_logs_parameters_metrics_and_artifact(
    benchmark_file,
    tmp_path,
):
    tracking_dir = tmp_path / "mlruns"

    run_id = experiment.log_benchmark(
        benchmark_file,
        tracking_dir,
    )

    mlflow.set_tracking_uri(
        f"sqlite:///{(tracking_dir / 'mlflow.db').resolve().as_posix()}"
    )

    run = mlflow.get_run(run_id)

    assert run.info.status == "FINISHED"
    assert run.data.params["model"] == "qwen2.5:3b"
    assert run.data.params["runs"] == "3"
    assert run.data.params["inference_backend"] == "ollama"
    assert run.data.metrics["average_latency_seconds"] == 8.428
    assert run.data.metrics["average_tokens_per_second"] == 77.6

    artifacts = mlflow.artifacts.list_artifacts(run_id=run_id)
    assert any(item.path == "benchmark" for item in artifacts)

    benchmark_artifacts = mlflow.artifacts.list_artifacts(
        run_id=run_id,
        artifact_path="benchmark",
    )
    assert any(
        item.path.endswith("benchmark.json")
        for item in benchmark_artifacts
    )
