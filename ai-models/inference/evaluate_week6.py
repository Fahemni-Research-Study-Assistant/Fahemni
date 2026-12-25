"""Run release-candidate grounding and podcast script checks on sanitized inputs."""

import argparse
import hashlib
import inspect
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api"))


def main():
    from app.rag.week6_review import (
        FROZEN_ENV,
        check_citations,
        fingerprint,
        podcast_checks,
        read_manifest,
        verify_freeze,
        verify_identities,
        verify_retrieval,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation/week6-rag/results.json")
    args = parser.parse_args()
    manifest = read_manifest(ROOT)
    verify_freeze(ROOT, manifest)
    print("Frozen source inventory verified")
    if args.freeze_only:
        return 0
    for key, value in FROZEN_ENV.items():
        if os.environ.get(key, value) != value:
            raise ValueError(f"Unexpected release setting: {key}")
        os.environ[key] = value

    import mlflow
    import pymupdf
    from app.audio_podcast import PodcastScriptRequest, build_podcast_script
    from app.llm.ollama import OllamaClient
    from app.rag.generation import RAGGenerator, StructuredRAGGenerator
    from app.rag.passage_preparation import prepare_passages
    from app.rag.pipeline import INSUFFICIENT_EVIDENCE, RAGPipeline
    from app.rag.rag_schemas import RetrievedPassage
    from app.rag.retrieval_prototype import MODEL_NAME, SemanticRetriever
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    paper = {"paper_id": "week6-synthetic", "passages": [{
        "passage_id": "p1", "page_number": 1, "source_id": "week6-synthetic:p1",
        "text": "The study evaluated 120 research questions. Recall improved against the baseline. "
                "The evaluation was limited to one dataset.", "section_title": "Results",
    }]}
    report = {"freeze": manifest, "qa": [], "podcast": [], "manual_audio_review": "pending"}
    client = OllamaClient()
    try:
        tags = client.client.get(f"{client.base_url}/api/tags")
        tags.raise_for_status()
        report["ollama_model_digest"] = next(
            m["digest"] for m in tags.json()["models"] if m["name"] == client.model_name
        )
        snapshot = Path(snapshot_download(MODEL_NAME, local_files_only=True))
        report["bge_revision"] = snapshot.name
        verify_identities({"ollama_digest": report["ollama_model_digest"],
                           "bge_revision": snapshot.name})
        retriever = SemanticRetriever(model=SentenceTransformer(str(snapshot)))
        pipeline = RAGPipeline(RAGGenerator(client), client.model_name, retriever=retriever,
                               structured_generate=StructuredRAGGenerator(client))
        # Observe actual encode arguments on both index and query paths.
        with patch.object(retriever.model, "encode", wraps=retriever.model.encode) as encode:
            pipeline.load_paper(paper)
            pipeline.retrieve("research questions")
        observed = {
            "model": MODEL_NAME, "backend": "FAISS " + type(retriever.index).__name__,
            "normalize_embeddings": bool(encode.call_args_list) and all(
                call.kwargs.get("normalize_embeddings") is True for call in encode.call_args_list),
            "default_top_k": inspect.signature(pipeline.ask).parameters["top_k"].default,
            "max_context_chars": pipeline.max_context_chars,
            "chunk_size": inspect.signature(prepare_passages).parameters["chunk_size"].default,
            "overlap": inspect.signature(prepare_passages).parameters["overlap"].default,
        }
        verify_retrieval(observed)
        report["observed_retrieval"] = observed
        passages = [RetrievedPassage(**asdict(p), score=0) for p in pipeline.passages]
        for question, expected in [("How many research questions were evaluated?", "120"),
                                   ("What was the funding amount?", None)]:
            try:
                answer = pipeline.ask(question)
                abstained = answer.answer == INSUFFICIENT_EVIDENCE
                valid = check_citations(answer.citations, passages, paper["paper_id"])
                passed = (abstained and not answer.citations if expected is None else
                          not abstained and valid and expected in answer.answer)
                report["qa"].append({"question": question, "expected": expected,
                                     "passed": passed, "answer": answer.model_dump(mode="json")})
            except Exception as exc:  # noqa: BLE001 - Preserve evaluation failures.
                report["qa"].append({"question": question, "passed": False,
                                     "error": type(exc).__name__})
        try:
            summary = pipeline.summarize_paper()
            report["summary"] = {"passed": check_citations(summary["citations"], passages,
                                                            paper["paper_id"]),
                                 "content": summary["content"]}
        except Exception as exc:  # noqa: BLE001 - Preserve evaluation failures.
            report["summary"] = {"passed": False, "error": type(exc).__name__}
    finally:
        client.client.close()
    pdf = ROOT / "services/api/tests/fixtures/sample_concept_paper.pdf"
    pid = str(uuid5(NAMESPACE_URL, hashlib.sha256(pdf.read_bytes()).hexdigest()))
    with pymupdf.open(pdf) as doc:
        pages = [{"passage_id": str(uuid5(NAMESPACE_URL, f"{pid}:{i}")),
                  "passage_number": i, "page_number": i, "source_id": f"{pid}:p{i}",
                  "text": page.get_text()} for i, page in enumerate(doc, 1)]
    audio_paper = {"paper_id": pid, "title": pdf.stem, "filename": pdf.name,
                   "page_count": len(pages), "passages": pages}
    audio_client = OllamaClient(temperature=float(FROZEN_ENV["PODCAST_TEMPERATURE"]))
    try:
        for mode in ("lecture", "interview", "two_host"):
            try:
                result = build_podcast_script(audio_paper, PodcastScriptRequest(
                    mode=mode, duration_minutes=3), audio_client)
                checks = podcast_checks(result, audio_paper)
                passed = (checks["evidence_total"] > 0 and
                          checks["evidence_valid"] == checks["evidence_total"] and
                          all(checks[k] for k in ("all_segments_cited", "speaker_roles_pass",
                                                  "transcript_pass", "duration_pass")))
                report["podcast"].append({"mode": mode, "passed": passed,
                                          "checks": checks, "result": result})
            except Exception as exc:  # noqa: BLE001 - Preserve evaluation failures.
                report["podcast"].append({"mode": mode, "passed": False,
                                          "error": type(exc).__name__})
    finally:
        audio_client.client.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    mlflow.set_tracking_uri("sqlite:///mlflow-week6.db")
    mlflow.set_experiment("fahemni-week6-release-review")
    with mlflow.start_run() as run:
        mlflow.log_params({**FROZEN_ENV, "model_digest": report["ollama_model_digest"],
                           "bge_revision": report["bge_revision"],
                           "freeze_sha256": fingerprint(ROOT / "evaluation/week6-rag/freeze.json")})
        for key in ("qa", "podcast"):
            mlflow.log_metric(f"{key}_passed", sum(row["passed"] for row in report[key]))
        mlflow.log_metric("summary_passed", int(report["summary"]["passed"]))
        mlflow.log_artifact(str(args.output), artifact_path="evaluation")
        print("MLflow run:", run.info.run_id)
    print("Results:", args.output)
    return int(not (all(row["passed"] for row in report["qa"] + report["podcast"])
                    and report["summary"]["passed"]))


if __name__ == "__main__":
    sys.exit(main())
