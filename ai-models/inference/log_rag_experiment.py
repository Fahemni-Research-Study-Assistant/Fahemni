"""Track a synthetic RAG smoke-test experiment in MLflow."""

import argparse
import hashlib
import platform
import statistics
import time
from pathlib import Path

import mlflow
import torch
from app.llm.ollama import OllamaClient
from app.rag.generation import RAGGenerator
from app.rag.pipeline import RAGPipeline
from app.rag.retrieval_prototype import MODEL_NAME

SYNTHETIC_PAPER = {
    "paper_id": "synthetic_rag_paper",
    "passages": [
        {
            "passage_id": "p1",
            "page_number": 1,
            "source_id": "synthetic:p1",
            "text": (
                "1 Introduction\n"
                "Retrieval-augmented generation combines "
                "document retrieval with language generation."
            ),
        },
        {
            "passage_id": "p2",
            "page_number": 2,
            "source_id": "synthetic:p2",
            "text": (
                "2 Methodology\n"
                "The system uses BGE embeddings and FAISS "
                "to retrieve semantically similar passages."
            ),
        },
        {
            "passage_id": "p3",
            "page_number": 3,
            "source_id": "synthetic:p3",
            "text": (
                "3 Results\n"
                "The synthetic experiment reports an accuracy "
                "of 85 percent on its evaluation dataset."
            ),
        },
    ],
}


EVALUATION_CASES = [
    {
        "question": (
            "What is retrieval-augmented generation?"
        ),
        "expected_passage": "p1-c1",
    },
    {
        "question": (
            "Which embedding and search tools are used?"
        ),
        "expected_passage": "p2-c1",
    },
    {
        "question": "What accuracy was reported?",
        "expected_passage": "p3-c1",
    },
]


def evaluate(tracking_dir: Path, top_k: int = 3) -> str:
    tracking_dir.mkdir(parents=True, exist_ok=True)

    database_path = tracking_dir / "mlflow.db"

    mlflow.set_tracking_uri(
        f"sqlite:///{database_path.resolve().as_posix()}"
    )

    mlflow.set_experiment("fahemni-rag-evaluation")

    client = OllamaClient()

    try:
        generator = RAGGenerator(client)
        prompt_hashes = []
        raw_responses = []

        def tracked_generate(prompt: str) -> str:
            prompt_hashes.append(
                hashlib.sha256(
                    prompt.encode("utf-8")
                ).hexdigest()
            )

            response = generator(prompt)

            raw_responses.append(response)

            return response

        pipeline = RAGPipeline(
            generate=tracked_generate,
            model_name=generator.model_name,
        )

        with mlflow.start_run(
            run_name=f"week2-grounded-qa-prompt-v3-topk{top_k}"
        ) as run:

            mlflow.log_params({
                "llm_model": generator.model_name,
                "embedding_model": MODEL_NAME,
                "inference_backend": "ollama",
                "vector_index": "FAISS IndexFlatIP",
                "top_k": top_k,
                "chunk_size": 1000,
                "chunk_overlap": 150,
                "context_budget_chars": (
                    pipeline.max_context_chars
                ),
                "ollama_num_ctx": client.num_ctx,
                "temperature": 0,
                "evaluation_cases": len(EVALUATION_CASES),
                "dataset": "synthetic_week2_v1",
                "python_version": platform.python_version(),
                "operating_system": platform.system(),
                "torch_version": torch.__version__,
                "torch_cuda_available": (
                    torch.cuda.is_available()
                ),
                "prompt_version": "v3",
            })

            if torch.cuda.is_available():
                mlflow.log_param(
                    "torch_gpu",
                    torch.cuda.get_device_name(0),
                )

            index_started = time.perf_counter()

            pipeline.load_paper(SYNTHETIC_PAPER)

            index_latency = (
                time.perf_counter() - index_started
            )

            mlflow.log_metric(
                "index_build_seconds",
                index_latency,
            )

            results = []
            retrieval_hits = 0
            cited_answers = 0
            expected_citations = 0
            completed_requests = 0
            latencies = []

            for index, case in enumerate(EVALUATION_CASES):
                question = case["question"]
                expected = case["expected_passage"]

                retrieved = pipeline.retrieve(
                    question,
                    top_k,
                )

                retrieved_ids = [
                    passage.passage_id
                    for passage in retrieved
                ]

                retrieval_hit = expected in retrieved_ids

                retrieval_hits += int(retrieval_hit)

                answer = None
                error_type = None
                error_message = None
                has_citations = False
                expected_citation = False

                prompt_hashes.clear()
                raw_responses.clear()

                started = time.perf_counter()

                try:
                    answer = pipeline.ask(
                        question,
                        top_k,
                    )

                    completed_requests += 1

                    has_citations = bool(answer.citations)

                    expected_citation = any(
                        citation.passage_id == expected
                        for citation in answer.citations
                    )

                except (ValueError, RuntimeError) as exc:
                    error_type = type(exc).__name__
                    error_message = str(exc)

                latency = time.perf_counter() - started

                latencies.append(latency)

                cited_answers += int(has_citations)

                expected_citations += int(
                    expected_citation
                )

                mlflow.log_metric(
                    "case_latency_seconds",
                    latency,
                    step=index,
                )

                results.append({
                    "question": question,
                    "expected_passage": expected,
                    "retrieved_passages": retrieved_ids,
                    "retrieval_hit": retrieval_hit,
                    "has_validated_citations": has_citations,
                    "expected_citation": expected_citation,
                    "latency_seconds": latency,
                    "prompt_hashes": list(prompt_hashes),
                    "error_type": error_type,
                    "response": (
                        answer.model_dump(mode="json")
                        if answer is not None
                        else None
                    ),
                    "raw_model_responses": list(raw_responses),
                    "error_message": error_message,
                })

                print(f"\nQuestion: {question}")
                print(f"Retrieved: {retrieved_ids}")

                if answer is not None:
                    print(f"Answer: {answer.answer}")
                else:
                    print(f"Error: {error_type}")
                    print(f"Details: {error_message}")
                    print(f"Raw responses: {raw_responses}")

                print(f"Latency: {latency:.2f}s")

            total = len(EVALUATION_CASES)

            metrics = {
                "retrieval_hit_rate": (
                    retrieval_hits / total
                ),
                "validated_citation_answer_rate": (
                    cited_answers / total
                ),
                "expected_citation_rate": (
                    expected_citations / total
                ),
                "completed_request_rate": (
                    completed_requests / total
                ),
                "average_latency_seconds": (
                    statistics.mean(latencies)
                ),
            }

            mlflow.log_metrics(metrics)

            mlflow.log_dict(
                {
                    "dataset": "synthetic_week2_v1",
                    "metrics": metrics,
                    "cases": results,
                },
                "evaluation/synthetic_results.json",
            )

            print("\n--- RAG Experiment Results ---")
            print(f"Run ID: {run.info.run_id}")
            print(f"Index build: {index_latency:.2f}s")

            for name, value in metrics.items():
                print(f"{name}: {value:.4f}")

            return run.info.run_id

    finally:
        client.client.close()


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--tracking-dir",
        type=Path,
        default=Path("mlruns"),
    )

    parser.add_argument(
        "--top-k",
        type=int,
        choices=range(1, 21),
        default=3,
    )

    args = parser.parse_args()

    evaluate(
        tracking_dir=args.tracking_dir,
        top_k=args.top_k,
    )


if __name__ == "__main__":
    main()