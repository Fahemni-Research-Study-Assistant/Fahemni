"""Synthetic Week 3 API smoke, restart verification and checkpoint recovery.

No AI model, publisher lookup or RQ dispatch is performed by this database check.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pymupdf
from api_sign_in import sign_in

TEXTS = [
    "The model uses Dataset Alpha and reports an accuracy of 90 percent.",
    "The second model uses Dataset Beta and reports an accuracy of 80 percent.",
]


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def request(client, method, path, expected=200, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code != expected:
        raise ValueError(
            f"{method} {path}: expected {expected}; got {response.status_code}: {response.text}"
        )
    print(f"{method} {path} -> {response.status_code}")
    return response.json() if response.content else None


def upload(client, text):
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 72), text)
        document.set_metadata({"title": "Synthetic workflow " + uuid4().hex})
        data = document.tobytes()
    response = request(
        client, "POST", "/papers", files={"file": ("week3-synthetic.pdf", data, "application/pdf")}
    )
    return request(client, "GET", "/papers/" + response["paper_id"])


def extraction(paper, index):
    name = "Dataset Alpha" if index == 0 else "Dataset Beta"
    return {
        "schema_version": "1.0",
        "paper_id": paper["paper_id"],
        "model": "synthetic-storage-fixture",
        "prompt_version": "smoke-v1",
        "fields": [
            {
                "field_id": "dataset",
                "status": "reported",
                "value": name,
                "evidence": [
                    {
                        "paper_id": paper["paper_id"],
                        "passage_id": paper["passages"][0]["passage_id"],
                        "page": 1,
                        "quote": name,
                    }
                ],
            },
            {
                "field_id": "optimizer",
                "status": "not_reported",
                "reason": "No optimizer is stated in this synthetic PDF.",
                "evidence": [],
            },
        ],
    }


def own(claim):
    return {"owner_token": claim["owner_token"], "expected_revision": claim["revision"]}


def claim(client, job_id):
    return request(
        client, "POST", f"/workflow-jobs/{job_id}/claim", json={"worker_job_id": "synthetic-worker"}
    )


def snapshot(client, ids):
    return {
        "papers": [request(client, "GET", f"/papers/{key}") for key in ids["paper_ids"]],
        "collection": request(client, "GET", f"/collections/{ids['collection_id']}"),
        "extractions": request(client, "GET", f"/collections/{ids['collection_id']}/extractions"),
        "history": request(client, "GET", ids["history_path"]),
        "batch": request(
            client, "GET", f"/collections/{ids['collection_id']}/batches/{ids['batch_id']}"
        ),
        "week2_notes": request(client, "GET", f"/papers/{ids['paper_ids'][0]}/notes"),
    }


def write_state(path, ids, baseline, resume_payload):
    state = {
        "format_version": 1,
        "saved_at_utc": datetime.now(UTC).isoformat(),
        "ids": ids,
        "resume_extraction": resume_payload,
        "baseline_sha256": digest(baseline),
        "baseline": baseline,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(state, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return state


def seed(client, path):
    if path.exists():
        raise ValueError("Use a new evidence folder; baseline already exists.")
    papers = [upload(client, text) for text in TEXTS]
    first, second = papers
    first_id = first["paper_id"]
    request(
        client,
        "POST",
        f"/papers/{first_id}/notes",
        201,
        json={
            "text": "Synthetic Week 2 note retained",
            "passage_id": first["passages"][0]["passage_id"],
        },
    )
    collection = request(
        client,
        "POST",
        "/collections",
        201,
        json={
            "name": "Week 3 synthetic acceptance",
            "description": "No real paper or personal data.",
        },
    )
    collection_id = collection["collection_id"]
    request(
        client,
        "POST",
        f"/collections/{collection_id}/papers",
        json={"paper_ids": [p["paper_id"] for p in papers]},
    )
    batch_payload = {
        "paper_ids": [p["paper_id"] for p in papers],
        "request_key": "smoke-batch-" + uuid4().hex,
        "fields": [
            {"field_id": "dataset", "description": "Dataset used for evaluation"},
            {"field_id": "optimizer", "description": "Optimizer used during training"},
        ],
    }
    batch = request(
        client, "POST", f"/collections/{collection_id}/batches", 201, json=batch_payload
    )
    replay = request(
        client, "POST", f"/collections/{collection_id}/batches", 201, json=batch_payload
    )
    if replay["batch_id"] != batch["batch_id"]:
        raise ValueError("Batch replay created a duplicate.")
    if batch["fields"] != batch_payload["fields"] or any(
        job["fields"] != batch_payload["fields"] for job in batch["jobs"]
    ):
        raise ValueError("Batch/job responses lost requested field definitions.")
    by_paper = {item["paper_id"]: item["job_id"] for item in batch["jobs"]}
    first_job = by_paper[first_id]
    worker = claim(client, first_job)
    finished = request(
        client,
        "POST",
        f"/workflow-jobs/{first_job}/complete-extraction",
        json={**own(worker), "extraction": extraction(first, 0)},
    )
    saved = request(client, "GET", "/extractions/" + finished["result"]["extraction_id"])
    field = next(item for item in saved["fields"] if item["field_id"] == "dataset")
    field_path = f"/extractions/{saved['extraction_id']}/fields/{field['field_record_id']}"
    request(
        client,
        "PUT",
        field_path,
        json={
            **extraction(first, 0)["fields"][0],
            "value": "Dataset Alpha (reviewed)",
            "expected_version": 1,
            "change_reason": "Synthetic human review",
            "actor": "synthetic-reviewer",
        },
    )
    second_job = by_paper[second["paper_id"]]
    worker = claim(client, second_job)
    checkpoint = request(
        client,
        "PUT",
        f"/workflow-jobs/{second_job}/checkpoint",
        json={
            **own(worker),
            "cursor": {"completed_fields": ["dataset"], "next_field": "optimizer"},
        },
    )
    worker["revision"] = checkpoint["revision"]
    request(
        client,
        "POST",
        f"/workflow-jobs/{second_job}/fail",
        json={**own(worker), "error_message": "Synthetic interruption; resume after verification."},
    )
    ids = {
        "paper_ids": [p["paper_id"] for p in papers],
        "collection_id": collection_id,
        "batch_id": batch["batch_id"],
        "history_path": field_path + "/history",
        "resume_job_id": second_job,
    }
    baseline = snapshot(client, ids)
    state = write_state(path, ids, baseline, extraction(second, 1))
    print(f"BEFORE collection_id={collection_id}")
    print(f"BEFORE batch_id={batch['batch_id']}")
    print(f"BEFORE payload_sha256={state['baseline_sha256']}")
    print(
        "SEED PASSED: collection, extraction/correction history, failed-job checkpoint and earlier note saved."
    )
    print("Recreate API/PostgreSQL without deleting volumes, then verify before running resume.")


def load_state(path):
    state = json.loads(path.read_text(encoding="utf-8"))
    if state["format_version"] != 1 or digest(state["baseline"]) != state["baseline_sha256"]:
        raise ValueError("Unsupported or modified baseline.")
    return state


def verify(client, path):
    state = load_state(path)
    current = snapshot(client, state["ids"])
    if current != state["baseline"]:
        raise ValueError("Saved records, correction history or checkpoint changed.")
    path.with_name(path.stem + "-after.json").write_text(
        json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"AFTER payload_sha256={digest(current)}")
    print("WEEK 3 PERSISTENCE PASSED: complete records, correction history and checkpoint match.")
    print("Keep this output with the actual down/up commands and changed container IDs.")


def resume(client, path):
    state = load_state(path)
    ids = state["ids"]
    job_id = ids["resume_job_id"]
    job = request(client, "GET", f"/workflow-jobs/{job_id}")
    if job["status"] != "failed" or job["cursor"].get("next_field") != "optimizer":
        raise ValueError(
            "Expected the seeded failed job with its retained checkpoint. Resume runs once per baseline."
        )
    request(
        client,
        "POST",
        f"/workflow-jobs/{job_id}/retry",
        json={"expected_revision": job["revision"]},
    )
    worker = claim(client, job_id)
    if worker["fields"] != state["baseline"]["batch"]["fields"]:
        raise ValueError("Reclaimed job lost its original extraction instructions.")
    if worker["cursor"] != job["cursor"]:
        raise ValueError("Retry lost the checkpoint.")
    payload = {**own(worker), "extraction": state["resume_extraction"]}
    complete = request(client, "POST", f"/workflow-jobs/{job_id}/complete-extraction", json=payload)
    replay = request(client, "POST", f"/workflow-jobs/{job_id}/complete-extraction", json=payload)
    if complete != replay:
        raise ValueError("Completion replay was not idempotent.")
    baseline = snapshot(client, ids)
    if baseline["batch"]["counts"]["finished"] != 2 or len(baseline["extractions"]) != 2:
        raise ValueError("Expected two finished jobs and exactly two extraction records.")
    result_path = path.with_name(path.stem + "-resumed.json")
    result = write_state(result_path, ids, baseline, state["resume_extraction"])
    print(f"RESUMED payload_sha256={result['baseline_sha256']}")
    print(
        "WEEK 3 RECOVERY PASSED: retained cursor, new ownership, two finished papers, no duplicate result."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seed", "verify", "resume"])
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--base-url", default="http://api:8000")
    args = parser.parse_args()
    try:
        with httpx.Client(
            base_url=args.base_url.rstrip("/"), timeout=30, trust_env=False
        ) as client:
            sign_in(client)
            {"seed": seed, "verify": verify, "resume": resume}[args.action](client, args.state)
    except (OSError, KeyError, TypeError, ValueError, StopIteration, httpx.HTTPError) as error:
        print(f"WEEK 3 CHECK FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
