# Week 1 — MLflow Experiment Tracking

## Objective

Track the initial Fahemni local language model benchmark
using MLflow.

## Environment

- Operating system: Windows
- Python: 3.12.13
- MLflow: 3.18.0
- Inference backend: Ollama
- Model: qwen2.5:3b
- Tracking backend: Local SQLite database

## Experiment

Experiment name: `fahemni-local-llm-baseline`

The experiment logs an existing Ollama benchmark JSON file.

### Parameters

- model: qwen2.5:3b
- runs: 3
- inference_backend: ollama

### Metrics

| Metric                   |               Value |
| ------------------------ | ------------------: |
| Average latency          |       8.428 seconds |
| Average generation speed | 77.60 tokens/second |

These measurements are from the initial local benchmark
and are not general performance guarantees.

## Reproduce

Install the project dependencies:

```powershell
python -m pip install -r requirements-dev.txt
```

Generate benchmark results using the existing Ollama
benchmark script, with Ollama running and the model available:

```powershell
python ai-models/inference/benchmark_ollama.py
```

Log the benchmark results:

```powershell
python ai-models/inference/log_mlflow_experiment.py
```

The logger reads:

`ai-models/inference/results/ollama_benchmark.json`

The SQLite tracking database is stored at:

`mlruns/mlflow.db`

## Verification

Run the automated tests:

```powershell
python -m pytest tests/unit/test_mlflow_experiment.py -v
```

Check code quality:

```powershell
python -m ruff check ai-models/inference/log_mlflow_experiment.py tests/unit/test_mlflow_experiment.py
```

Initial verification:

- 3 automated tests passed
- Ruff passed
- MLflow run status: FINISHED
- Parameters and metrics verified
- Benchmark JSON artifact verified

## Git and data safety

Local MLflow tracking data and benchmark results are
excluded from Git.

Only source code, dependency configuration, tests,
and documentation should be committed.

## Limitations

- Initial experiment uses one model and one benchmark configuration.
- Results are based on three local benchmark runs.
- No model-quality evaluation is included.
- SQLite tracking is intended for local development.
- The experiment uses an existing benchmark JSON file
  rather than executing inference during MLflow logging.

```

```
