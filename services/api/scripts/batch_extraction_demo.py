"""Week 3 demo: extract custom fields from several PDFs with local Qwen.

Uploads the PDFs, creates a collection and a batch with the requested fields,
runs each paper through the extraction worker (inline, no Redis needed), then
prints batch progress and a comparison table. Needs PostgreSQL (DATABASE_URL,
migrations applied) and Ollama with the model downloaded.

Run from services/api:
    python -m scripts.batch_extraction_demo tests/fixtures/sample_experiment_paper.pdf \\
        tests/fixtures/sample_concept_paper.pdf tests/fixtures/sample_blank_page.pdf
    python -m scripts.batch_extraction_demo a.pdf b.pdf --field model="Model evaluated" \\
        --field dataset="Evaluation dataset" --out results.json
"""

import argparse
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

from app.accounts import skip_accounts
from app.extraction.worker import run_extraction_job
from app.llm.chat_model import ExtractionModel
from app.main import app
from fastapi.testclient import TestClient

DEFAULT_FIELDS = {
    "task": "The research task or problem the paper studies",
    "model": "The model or method that is evaluated",
    "dataset": "The dataset used for evaluation",
    "accuracy": "The reported accuracy (with %), for that model on that dataset",
    "optimizer": "The optimizer used for training",
}


def parse_field(text: str) -> tuple[str, str]:
    field_id, _, description = text.partition("=")
    if not field_id.strip() or not description.strip():
        raise argparse.ArgumentTypeError('use --field id="description"')
    return field_id.strip(), description.strip()


def main():
    parser = argparse.ArgumentParser(description="Batch extraction demo (Week 3, #13)")
    parser.add_argument("pdfs", nargs="+", type=Path)
    parser.add_argument("--field", action="append", type=parse_field,
                        help='repeatable: --field id="what to extract"')
    parser.add_argument("--model", help="Ollama model (default: EXTRACTION_MODEL, else CHAT_MODEL)")
    parser.add_argument("--out", type=Path, help="Also save the saved extractions as JSON")
    args = parser.parse_args()
    fields = [{"field_id": k, "description": v}
              for k, v in (args.field or DEFAULT_FIELDS.items())]

    skip_accounts(app)
    client = TestClient(app)

    def call(method, url, **kwargs):
        response = client.request(method, url, **kwargs)
        if response.status_code >= 400:
            sys.exit(f"{method} {url} failed ({response.status_code}): {response.text}")
        return response.json()

    papers = {}
    for pdf in args.pdfs:
        stored = call("POST", "/papers",
                      files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
        papers[stored["paper_id"]] = pdf.name
    collection = call("POST", "/collections", json={"name": f"Demo {time.strftime('%H:%M:%S')}"})
    cid = collection["collection_id"]
    call("POST", f"/collections/{cid}/papers", json={"paper_ids": list(papers)})
    batch = call("POST", f"/collections/{cid}/batches", json={
        "request_key": uuid4().hex, "paper_ids": list(papers), "fields": fields})
    print(f"Batch {batch['batch_id']}: {len(papers)} papers, fields "
          f"{', '.join(f['field_id'] for f in fields)}", file=sys.stderr)

    model = ExtractionModel()
    model.model_name = args.model or model.model_name
    for job in batch["jobs"]:
        name = papers[str(job["paper_id"])]
        started = time.perf_counter()
        outcome = run_extraction_job(str(job["job_id"]), model)
        print(f"  {name}: {outcome['status']} in {time.perf_counter() - started:.1f}s"
              + (f" ({outcome.get('error')})" if outcome["status"] != "finished" else ""),
              file=sys.stderr)

    progress = call("GET", f"/collections/{cid}/batches/{batch['batch_id']}/progress")
    print(f"\nProgress: {progress['counts']} ({progress['percent_done']}% done)\n",
          file=sys.stderr)

    saved = call("GET", f"/collections/{cid}/extractions")
    for record in saved:
        print(f"== {papers[str(record['paper_id'])]}  (model {record['model']}, "
              f"prompt {record['prompt_version']})")
        for f in sorted(record["fields"], key=lambda f: f["field_id"]):
            shown = f.get("value") or f"[{f['status']}] {f.get('reason') or ''}"
            page = f"p{f['evidence'][0]['page']}" if f["evidence"] else ""
            print(f"   {f['field_id']:<18} {shown[:70]:<72} {page}")
    for paper in progress["papers"]:
        for warning in paper["warnings"]:
            print(f"   warning ({papers[paper['paper_id']]}): {warning}", file=sys.stderr)

    if args.out:
        args.out.write_text(json.dumps(saved, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
