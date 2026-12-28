"""Score concept graphs against the hand-labelled answer keys (#18).

Run from services/api:
    # score a saved graph (no model needed)
    python -m scripts.concept_eval score tests/fixtures/concept_eval/sample_concept_paper.gold.json graph.json
    # build graphs for every evaluation paper with local Qwen, then score them
    python -m scripts.concept_eval run --out report.json --save-graphs graphs/
    python -m scripts.concept_eval run --model qwen2.5:7b
"""

import argparse
import json
import sys
import time
from pathlib import Path

from app.concepts.evaluation import evaluate, load_gold, summarize

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
GOLD_DIR = FIXTURES / "concept_eval"


def show(report: dict) -> None:
    c, links = report["concepts"], report["links"]
    print(f"\n== {report['paper']}")
    print(f"  concepts  P {c['precision']}  R {c['recall']}  F1 {c['f1']}  "
          f"({c['matched_required']}/{c['required']} required found, {c['predicted']} predicted)")
    print(f"  links     P {links['precision']}  R {links['recall']}  F1 {links['f1']}  "
          f"overall P {links['overall_precision']}  overall F1 {links['overall_f1']}  "
          f"({links['correct']}/{links['required']} required found, {links['predicted']} predicted; "
          f"acceptable {links['acceptable']}, reversed {links['reversed']}, wrong {links['wrong']}, "
          f"unscorable {links['unscorable']})")
    print(f"  reachable link recall {links['reachable_recall']} "
          f"({links['reachable_required']} required links had both concepts found)")
    if c["missed"]:
        print(f"  missed concepts: {', '.join(c['missed'])}")
    if c["unmatched_predictions"]:
        print(f"  not in the answer key: {', '.join(c['unmatched_predictions'])}")
    for name in ("reversed_links", "wrong_links", "unscorable_links"):
        for a, b in links[name]:
            print(f"  {name.split('_')[0]} link: {a} -> {b}")
    for a, b in report["order_violations"]:
        print(f"  order violation: {b} comes before its prerequisite {a}")


def build_graph(pdf: Path, model) -> dict:
    from app.concepts.builder import build_concept_graph
    from app.services.pdf_extractor import extract_pdf

    extracted = extract_pdf(pdf.read_bytes())
    paper = {
        "paper_id": extracted["paper_id"],
        "passages": [
            {"passage_id": p["source_id"], "page_number": p["page_number"], "text": p["text"]}
            for p in extracted["pages"]
        ],
    }
    return build_concept_graph(paper, model)


def main():
    parser = argparse.ArgumentParser(description="Concept-map evaluation (#18)")
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score", help="score one saved graph")
    score.add_argument("gold", type=Path)
    score.add_argument("graph", type=Path)
    run = commands.add_parser("run", help="build and score every evaluation paper")
    run.add_argument("--model", help="Ollama model (default: OLLAMA_MODEL or qwen2.5:3b)")
    run.add_argument("--set", choices=["dev", "check"], default="dev",
                     help="dev: papers used for tuning; check: papers kept apart (#28)")
    run.add_argument("--save-graphs", type=Path, help="folder for the generated graphs")
    for sub in (score, run):
        sub.add_argument("--out", type=Path, help="save the report as JSON")
    args = parser.parse_args()

    reports, extra = [], {}
    if args.command == "score":
        reports.append(evaluate(json.loads(args.graph.read_text(encoding="utf-8")),
                                load_gold(args.gold)))
    else:
        from app.llm.ollama import LLMError, OllamaClient

        model = OllamaClient(model=args.model)
        extra = {"model": model.model_name, "set": args.set, "seconds": {}}
        folder = GOLD_DIR / "check" if args.set == "check" else GOLD_DIR
        for gold_path in sorted(folder.glob("*.gold.json")):
            gold = load_gold(gold_path)
            print(f"Building the graph for {gold.paper} with {model.model_name}...",
                  file=sys.stderr)
            started = time.perf_counter()
            try:
                graph = build_graph(FIXTURES / gold.paper, model)
            except LLMError as exc:
                sys.exit(f"Model call failed: {exc}")
            extra["seconds"][gold.paper] = round(time.perf_counter() - started, 1)
            if args.save_graphs:
                args.save_graphs.mkdir(parents=True, exist_ok=True)
                (args.save_graphs / gold_path.name.replace(".gold.", ".graph.")).write_text(
                    json.dumps(graph, indent=2, ensure_ascii=False), encoding="utf-8")
            reports.append(evaluate(graph, gold))

    for report in reports:
        show(report)
    total = summarize(reports)
    print(f"\nTotal over {total['papers']} paper(s): concept P {total['concept_precision']} "
          f"R {total['concept_recall']} F1 {total['concept_f1']} | link P "
          f"{total['link_precision']} R {total['link_recall']} F1 {total['link_f1']} "
          f"(overall P {total['link_overall_precision']} F1 {total['link_overall_f1']}) | "
          f"order violations {total['order_violations']}")
    if args.out:
        args.out.write_text(json.dumps({**extra, "summary": total, "papers": reports}, indent=2),
                            encoding="utf-8")


if __name__ == "__main__":
    main()
