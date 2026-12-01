
"""Log Fahemni's Ollama benchmark results to MLflow."""

import argparse
import json
from pathlib import Path

import mlflow


def log_benchmark(results_path: Path, tracking_dir: Path) -> str:
    """Log an existing Ollama benchmark JSON file to MLflow."""

    if not results_path.is_file():
        raise FileNotFoundError(
            f"Benchmark results not found: {results_path}"
        )

    with results_path.open(encoding="utf-8") as file:
        results = json.load(file)

    required_fields = (
        "model",
        "runs",
        "average_latency_seconds",
        "average_tokens_per_second",
    )

    for field in required_fields:
        if field not in results:
            raise ValueError(f"Missing benchmark field: {field}")

    tracking_dir.mkdir(parents=True, exist_ok=True)
    database_path = tracking_dir / "mlflow.db"
    mlflow.set_tracking_uri(f"sqlite:///{database_path.resolve().as_posix()}")
    mlflow.set_experiment("fahemni-local-llm-baseline")

    with mlflow.start_run(run_name="qwen-ollama-baseline") as run:
        mlflow.log_param("model", results["model"])
        mlflow.log_param("runs", results["runs"])
        mlflow.log_param("inference_backend", "ollama")

        mlflow.log_metric(
            "average_latency_seconds",
            results["average_latency_seconds"],
        )
        mlflow.log_metric(
            "average_tokens_per_second",
            results["average_tokens_per_second"],
        )

        mlflow.log_artifact(
            str(results_path),
            artifact_path="benchmark",
        )

        return run.info.run_id


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--results",
        type=Path,
        default=Path(
            "ai-models/inference/results/ollama_benchmark.json"
        ),
    )
    parser.add_argument(
        "--tracking-dir",
        type=Path,
        default=Path("mlruns"),
    )

    args = parser.parse_args()

    run_id = log_benchmark(args.results, args.tracking_dir)

    print("MLflow experiment logged successfully.")
    print(f"Run ID: {run_id}")
    print(f"Tracking directory: {args.tracking_dir}")


if __name__ == "__main__":
    main()
