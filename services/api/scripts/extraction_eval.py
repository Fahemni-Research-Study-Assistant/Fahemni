"""Score extractions against the hand-labelled answer keys: precision, recall, F1 (#23).

Run from services/api:
    # extract every evaluation paper with local Qwen, then score (Ollama; no database)
    python -m scripts.extraction_eval run --out report.json --save-extractions extractions/
    python -m scripts.extraction_eval run --model qwen2.5:7b
    # score one saved extraction (no model needed)
    python -m scripts.extraction_eval score \\
        tests/fixtures/extraction_eval/sample_vision_paper.gold.json extraction.json
"""

import argparse
import json
import sys
import time
from pathlib import Path

from app.extraction.evaluation import evaluate, load_gold, summarize

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
GOLD_DIR = FIXTURES / "extraction_eval"
# Same fields and descriptions as scripts/batch_extraction_demo.py.
FIELDS = {
    "task": "The research task or problem the paper studies",
    "model": "The model or method that is evaluated",
    "dataset": "The dataset used for evaluation",
    "accuracy": "The reported accuracy (with %), for that model on that dataset",
    "optimizer": "The optimizer used for training",
}


def line(name: str, s: dict) -> str:
    def number(value):
        return "  -  " if value is None else f"{value:.3f}"

    return (f"  {name:<10} P {number(s['precision'])}  R {number(s['recall'])}  "
            f"F1 {number(s['f1'])}   correct {s['correct']}, wrong {s['wrong']}, "
            f"missed {s['missed']} ({s['flagged']} flagged for review)")


def show(report: dict) -> None:
    rows, absent = report["experiments"], report["absent"]
    print(f"\n== {report['paper']}")
    print(line("all", report["total"]))
    print(f"  experiments: {rows['complete']}/{rows['expected']} complete and linked, "
          f"{rows['predicted']} predicted; absent fields left empty: "
          f"{absent['correct']}/{absent['expected']}")
    for item in report["wrong_values"]:
        print(f"  wrong  {item['field']}: {item['value']!r} (expected {item['expected']!r})")
    for item in report["missed_values"]:
        note = " - flagged for review" if item["flagged"] else ""
        print(f"  missed {item['field']}: {item['expected']!r}{note}")


def extract(pdf: Path, model) -> tuple[dict, list[str]]:
    from app.extraction.builder import build_extraction
    from app.services.pdf_extractor import extract_pdf

    extracted = extract_pdf(pdf.read_bytes())
    paper = {"paper_id": extracted["paper_id"], "passages": [
        {"passage_id": p["source_id"], "page_number": p["page_number"], "text": p["text"]}
        for p in extracted["pages"]]}
    return build_extraction(
        paper, [{"field_id": k, "description": v} for k, v in FIELDS.items()], model)


def main():
    parser = argparse.ArgumentParser(description="Extraction evaluation (#23)")
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score", help="score one saved extraction")
    score.add_argument("gold", type=Path)
    score.add_argument("extraction", type=Path)
    run = commands.add_parser("run", help="extract and score every evaluation paper")
    run.add_argument("--model", help="Ollama model (default: OLLAMA_MODEL or qwen2.5:3b)")
    run.add_argument("--set", choices=["dev", "check"], default="dev",
                     help="dev: papers used for tuning; check: papers kept apart (#28)")
    run.add_argument("--save-extractions", type=Path, help="folder for the extractions")
    for sub in (score, run):
        sub.add_argument("--out", type=Path, help="save the report as JSON")
    args = parser.parse_args()

    reports, extra = [], {}
    if args.command == "score":
        saved = json.loads(args.extraction.read_text(encoding="utf-8"))
        reports.append(evaluate(saved, load_gold(args.gold)))
    else:
        from app.extraction.prompt import PROMPT_VERSION
        from app.llm.ollama import LLMError, OllamaClient

        model = OllamaClient(model=args.model)
        extra = {"model": model.model_name, "set": args.set, "prompt_version": PROMPT_VERSION, "seconds": {}}
        folder = GOLD_DIR / "check" if args.set == "check" else GOLD_DIR
        for gold_path in sorted(folder.glob("*.gold.json")):
            gold = load_gold(gold_path)
            print(f"Reading {gold.paper} with {model.model_name}...", file=sys.stderr)
            started = time.perf_counter()
            try:
                extraction, warnings = extract(FIXTURES / gold.paper, model)
            except LLMError as exc:
                sys.exit(f"Model call failed: {exc}")
            extra["seconds"][gold.paper] = round(time.perf_counter() - started, 1)
            if args.save_extractions:
                args.save_extractions.mkdir(parents=True, exist_ok=True)
                (args.save_extractions / gold_path.name.replace(".gold.", ".extraction.")
                 ).write_text(json.dumps({**extraction, "warnings": warnings}, indent=2,
                                         ensure_ascii=False), encoding="utf-8")
            reports.append(evaluate(extraction, gold))

    for report in reports:
        show(report)
    total = summarize(reports)
    print(f"\n== Total over {total['papers']} paper(s)")
    for name, s in total["fields"].items():
        print(line(name, s))
    print(line("ALL", total["total"]))
    print(f"  experiments complete and linked: {total['experiments']['complete']}/"
          f"{total['experiments']['expected']}; absent fields left empty: "
          f"{total['absent']['correct']}/{total['absent']['expected']}")
    if args.out:
        args.out.write_text(json.dumps({**extra, "summary": total, "papers": reports}, indent=2,
                                       ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
