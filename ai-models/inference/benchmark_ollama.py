
"""Benchmark a local Ollama model for Fahemni Week 1."""

import argparse
import json
import statistics
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

OLLAMA_URL = "http://localhost:11434/api/generate"

PROMPT = (
    "Explain retrieval-augmented generation (RAG) "
    "and how it helps students understand research papers."
)


def run_inference(model: str) -> dict:
    payload = {
        "model": model,
        "prompt": PROMPT,
        "stream": False,
        "options": {"temperature": 0},
    }

    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()

    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.load(response)

    wall_time = time.perf_counter() - start
    eval_duration = result.get("eval_duration", 0) / 1e9
    generated_tokens = result.get("eval_count", 0)

    return {
        "wall_time_seconds": round(wall_time, 3),
        "ollama_total_seconds": round(result["total_duration"] / 1e9, 3),
        "load_seconds": round(result.get("load_duration", 0) / 1e9, 3),
        "prompt_tokens": result.get("prompt_eval_count", 0),
        "generated_tokens": generated_tokens,
        "tokens_per_second": (
            round(generated_tokens / eval_duration, 2)
            if eval_duration > 0
            else 0
        ),
        "response": result.get("response", ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--output",
        default="ai-models/inference/results/ollama_benchmark.json",
    )
    args = parser.parse_args()

    if args.runs < 1:
        parser.error("--runs must be at least 1")

    print(f"Benchmarking {args.model} ({args.runs} runs)")

    results = []

    for index in range(args.runs):
        print(f"Running inference {index + 1}/{args.runs}...")
        result = run_inference(args.model)
        results.append(result)
        print(
            f"  Latency: {result['ollama_total_seconds']}s | "
            f"Speed: {result['tokens_per_second']} tokens/s"
        )

    summary = {
        "model": args.model,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "runs": args.runs,
        "average_latency_seconds": round(
            statistics.mean(r["ollama_total_seconds"] for r in results), 3
        ),
        "average_tokens_per_second": round(
            statistics.mean(r["tokens_per_second"] for r in results), 2
        ),
        "results": results,
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )

    print("\nBenchmark completed.")
    print(f"Average latency: {summary['average_latency_seconds']}s")
    print(f"Average speed: {summary['average_tokens_per_second']} tokens/s")
    print(f"Results saved to: {output_path}")


if __name__ == "__main__":
    main()
