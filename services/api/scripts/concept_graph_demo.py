"""Build a concept graph from a PDF with local Qwen; no database needed.

Run from services/api:
    python -m scripts.concept_graph_demo path/to/paper.pdf
    python -m scripts.concept_graph_demo path/to/paper.pdf --model qwen2.5:7b --out graph.json
"""

import argparse
import json
import sys
import time
from pathlib import Path

from app.concepts.builder import ExtractionError, build_concept_graph
from app.concepts.prompt import PromptBudgetError
from app.llm.ollama import LLMConfigError, LLMError, OllamaClient
from app.services.pdf_extractor import extract_pdf


def main():
    parser = argparse.ArgumentParser(description="Concept graph demo (Week 2, #8)")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--model", help="Ollama model (default: OLLAMA_MODEL or qwen2.5:3b)")
    parser.add_argument("--out", type=Path, help="Also save the graph JSON to this file")
    args = parser.parse_args()

    extracted = extract_pdf(args.pdf.read_bytes())
    paper = {
        "paper_id": extracted["paper_id"],
        "passages": [
            {"passage_id": p["source_id"], "page_number": p["page_number"], "text": p["text"]}
            for p in extracted["pages"]
        ],
    }
    try:
        model = OllamaClient(model=args.model)
    except LLMConfigError as exc:
        sys.exit(f"Configuration error: {exc}")
    print(f"Asking {model.model_name} about {args.pdf.name} "
          f"({extracted['page_count']} pages)...", file=sys.stderr)

    started = time.perf_counter()
    try:
        graph = build_concept_graph(paper, model)
    except PromptBudgetError as exc:
        sys.exit(f"Configuration error: {exc}")
    except (LLMError, ExtractionError) as exc:
        sys.exit(f"Failed: {exc}")
    print(f"Done in {time.perf_counter() - started:.1f}s.\n\nLearning order:", file=sys.stderr)

    concepts = {c["concept_id"]: c for c in graph["concepts"]}
    for step, key in enumerate(graph["learning_order"], start=1):
        c = concepts[key]
        print(f"  {step}. {c['label']}  (relevance {c['relevance_score']:.2f})", file=sys.stderr)
    for warning in graph["warnings"]:
        print(f"  warning: {warning}", file=sys.stderr)

    output = json.dumps(graph, indent=2, ensure_ascii=False)
    if args.out:
        args.out.write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
