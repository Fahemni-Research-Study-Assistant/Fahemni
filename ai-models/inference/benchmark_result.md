# Fahemni - Local LLM Inference Benchmark

## Overview

This directory contains the Week 1 local inference benchmark for Fahemni.

The benchmark evaluates the performance of a Qwen language model served through Ollama's local HTTP API.

The initial development model is `qwen2.5:3b`, selected to reduce local resource requirements. This is a development baseline rather than a final replacement for the project's proposed 7B model.

## Environment

| Component        | Configuration                        |
| ---------------- | ------------------------------------ |
| Operating system | Windows                              |
| Python           | 3.12.13                              |
| Ollama           | 0.40.17                              |
| Model            | qwen2.5:3b                           |
| GPU              | NVIDIA RTX A3000 Laptop GPU          |
| GPU VRAM         | 6 GB                                 |
| System RAM       | Approximately 32 GB                  |
| Model allocation | 100% GPU, as reported by `ollama ps` |
| Ollama context   | 4,096 tokens                         |

The GPU allocation reported by Ollama indicates model placement, not continuous GPU utilization.

## Prerequisites

1. Install Ollama.
2. Download the model using `ollama pull qwen2.5:3b`.
3. Ensure the Ollama service is running.
4. Activate the repository's Python virtual environment.

The benchmark uses Python's standard library and does not require additional inference packages.

## Running the benchmark

From the repository root:

```powershell
python ai-models/inference/benchmark_ollama.py --model qwen2.5:3b --runs 3
```

The script sends requests to the local Ollama API at `http://localhost:11434/api/generate`.

It uses a fixed research-related prompt, disables response streaming, and sets the generation temperature to zero.

The results are written to:

`ai-models/inference/results/ollama_benchmark.json`

This generated directory is excluded from Git.

## Initial benchmark results

Three successful runs produced the following measurements:

| Run         | Total duration (seconds) | Generation speed (tokens/second) |
| ----------- | -----------------------: | -------------------------------: |
| 1           |                    9.443 |                            71.22 |
| 2           |                    8.038 |                            79.59 |
| 3           |                    7.804 |                            81.98 |
| **Average** |                **8.428** |                        **77.60** |

These are preliminary results from one machine, not a statistically established performance baseline.

The benchmark calculates generation speed using Ollama's generated-token count and generation duration.

## Verification

Run the automated tests from the repository root:

```powershell
python -m pytest tests/unit/test_ollama_benchmark.py -v
```

Expected result: two passing tests.

Run Ruff:

```powershell
python -m ruff check ai-models/inference/benchmark_ollama.py tests/unit/test_ollama_benchmark.py
```

Expected result: `All checks passed!`

The automated tests mock Ollama's HTTP response and therefore do not require a downloaded model or GPU.

## Known limitations

- The benchmark currently uses one fixed prompt.
- It measures three runs by default, without a separate warm-up phase.
- Total duration depends partly on the number of generated tokens.
- It does not currently measure time to first token.
- It does not automatically record GPU utilization, power consumption or peak VRAM usage.
- It does not evaluate answer correctness or citation quality.
- Results may vary with hardware, model quantization, system load and Ollama configuration.
- The initial model is Qwen2.5-3B rather than the project's proposed 7B baseline.

## Next steps

- Extend performance evaluation with multiple prompts and repeated trials.
- Compare model configurations when hardware resources permit.
- Log inference experiments using MLflow.
- Integrate the selected local model into Fahemni's retrieval-augmented generation pipeline.
