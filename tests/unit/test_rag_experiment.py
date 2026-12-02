"""Tests for the Week 2 RAG experiment logger."""

import importlib.util
from pathlib import Path
from unittest.mock import Mock

import mlflow
from app.rag.rag_schemas import Citation, RAGResponse


def load_experiment_module():
    root = Path(__file__).resolve().parents[2]

    path = (
        root
        / "ai-models"
        / "inference"
        / "log_rag_experiment.py"
    )

    spec = importlib.util.spec_from_file_location(
        "log_rag_experiment",
        path,
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def test_logs_rag_experiment(tmp_path, monkeypatch):
    module = load_experiment_module()

    client = Mock()
    client.num_ctx = 4096

    generator = Mock()
    generator.model_name = "qwen2.5:3b"

    pipeline = Mock()
    pipeline.max_context_chars = 6000

    expected_ids = [
        "p1-c1",
        "p2-c1",
        "p3-c1",
    ]

    retrieved = []

    for passage_id in expected_ids:
        passage = Mock()
        passage.passage_id = passage_id
        retrieved.append([passage])

    pipeline.retrieve.side_effect = retrieved

    pipeline.ask.side_effect = [
        RAGResponse(
            paper_id="synthetic_rag_paper",
            question=case["question"],
            answer="Synthetic grounded answer.",
            citations=[
                Citation(
                    paper_id="synthetic_rag_paper",
                    passage_id=case["expected_passage"],
                )
            ],
            model_name="qwen2.5:3b",
        )
        for case in module.EVALUATION_CASES
    ]

    monkeypatch.setattr(
        module,
        "OllamaClient",
        lambda: client,
    )

    monkeypatch.setattr(
        module,
        "RAGGenerator",
        lambda _: generator,
    )

    monkeypatch.setattr(
        module,
        "RAGPipeline",
        lambda **kwargs: pipeline,
    )

    previous_uri = mlflow.get_tracking_uri()

    try:
        run_id = module.evaluate(
            tracking_dir=tmp_path / "mlruns",
            top_k=3,
        )

        tracking_client = mlflow.MlflowClient()

        run = tracking_client.get_run(run_id)

        assert run.info.status == "FINISHED"

        assert (
            run.data.params["llm_model"]
            == "qwen2.5:3b"
        )

        assert (
            run.data.metrics["retrieval_hit_rate"]
            == 1.0
        )

        assert (
            run.data.metrics[
                "validated_citation_answer_rate"
            ]
            == 1.0
        )

        assert (
            run.data.metrics["expected_citation_rate"]
            == 1.0
        )

        artifacts = tracking_client.list_artifacts(
            run_id,
            "evaluation",
        )

        assert any(
            artifact.path
            == "evaluation/synthetic_results.json"
            for artifact in artifacts
        )

        client.client.close.assert_called_once()

    finally:
        mlflow.set_tracking_uri(previous_uri)