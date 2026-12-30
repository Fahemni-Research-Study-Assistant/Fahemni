"""Record a real API upload and verify it after a separate Compose restart.

Run this helper in a disposable API-image container; see docs/api/database.md.
It uses synthetic PDF text and never deletes database records or Docker volumes.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx
import pymupdf
from api_sign_in import sign_in

PAGE_TEXTS = [
    "Fahemni persistence smoke test: introduction on page one.",
    "Fahemni persistence smoke test: methods on page two.",
    "Fahemni persistence smoke test: results on page three.",
]
FILENAME = "fahemni-persistence-smoke.pdf"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(payload):
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_paper(payload, paper_id):
    require(payload["paper_id"] == paper_id, "The retrieved paper ID does not match.")
    require(payload["filename"] == FILENAME, "The stored filename does not match.")
    require(payload["page_count"] == len(PAGE_TEXTS), "The stored page count does not match.")
    passages = payload["passages"]
    require(len(passages) == len(PAGE_TEXTS), "The number of stored passages does not match.")

    for number, (passage, expected_text) in enumerate(zip(passages, PAGE_TEXTS), start=1):
        UUID(passage["passage_id"])
        require(passage["passage_number"] == number, "Passage ordering changed.")
        require(passage["page_number"] == number, "A stored page number changed.")
        require(passage["source_id"] == f"{paper_id}:p{number}", "A source reference changed.")
        require(passage["text"].strip() == expected_text, "Stored PDF text does not match.")


def read_paper(client, paper_id):
    response = client.get(f"/papers/{paper_id}")
    response.raise_for_status()
    return response.json()


def print_summary(label, paper_id, payload):
    print(f"{label} paper_id={paper_id}")
    print(f"{label} page_count={payload['page_count']} passages={len(payload['passages'])}")
    print(f"{label} payload_sha256={digest(payload)}")
    for passage in payload["passages"]:
        print(f"{label} source_id={passage['source_id']} passage_id={passage['passage_id']}")


def seed(client, state_path):
    require(not state_path.exists(), "State file already exists; keep it and use a new evidence folder.")

    with pymupdf.open() as document:
        for text in PAGE_TEXTS:
            page = document.new_page()
            page.insert_text((72, 72), text)
        pdf = document.tobytes()

    response = client.post("/papers", files={"file": (FILENAME, pdf, "application/pdf")})
    response.raise_for_status()
    uploaded = response.json()
    require(uploaded["status"] == "stored", "The upload was not reported as stored.")
    paper_id = str(UUID(uploaded["paper_id"]))
    print(f"POST /papers -> HTTP {response.status_code}; paper_id={paper_id}")

    before = read_paper(client, paper_id)
    validate_paper(before, paper_id)
    print_summary("BEFORE", paper_id, before)

    state = {
        "format_version": 1,
        "saved_at_utc": datetime.now(UTC).isoformat(),
        "paper_id": paper_id,
        "baseline_sha256": digest(before),
        "baseline": before,
    }
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with state_path.open("x", encoding="utf-8") as output:
        json.dump(state, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(f"Baseline saved to {state_path}")
    print("SEED PASSED. Recreate the Compose containers WITHOUT deleting volumes, then run verify.")


def verify(client, state_path):
    with state_path.open(encoding="utf-8") as source:
        state = json.load(source)
    require(state["format_version"] == 1, "Unsupported evidence file format.")
    paper_id = str(UUID(state["paper_id"]))
    before = state["baseline"]
    validate_paper(before, paper_id)
    require(digest(before) == state["baseline_sha256"], "The saved baseline was modified.")

    after = read_paper(client, paper_id)
    validate_paper(after, paper_id)
    print_summary("AFTER", paper_id, after)
    require(after == before, "The retrieved metadata, passage identities, provenance or text changed.")
    require(digest(after) == state["baseline_sha256"], "Before/after hashes differ.")

    after_path = state_path.with_name(state_path.stem + "-after.json")
    after_path.write_text(json.dumps(after, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"After-restart response saved to {after_path}")
    print("PERSISTENCE PASSED: same paper ID, passage IDs, metadata, source references and text.")
    print("Pair this result with the recorded Compose down/up commands to show a restart occurred.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seed", "verify"])
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--base-url", default="http://api:8000")
    args = parser.parse_args()

    try:
        # This client talks to the API on the private Compose network.
        with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=30, trust_env=False) as client:
            sign_in(client)
            if args.action == "seed":
                seed(client, args.state)
            else:
                verify(client, args.state)
    except (OSError, KeyError, TypeError, ValueError, httpx.HTTPError) as error:
        print(f"PERSISTENCE CHECK FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
