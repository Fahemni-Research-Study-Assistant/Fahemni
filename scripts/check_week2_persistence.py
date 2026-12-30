"""Exercise Week 2 CRUD, then verify saved records after a separate restart.

Uses only synthetic data. Pair seed/verify output with a Compose down/up transcript.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pymupdf
from api_sign_in import sign_in

TEXT = "A derivative describes change. A gradient points toward increasing loss."


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def request(client, method, url, expected=200, **kwargs):
    response = client.request(method, url, **kwargs)
    if response.status_code != expected:
        raise ValueError(
            f"{method} {url}: expected {expected}, got {response.status_code}: {response.text}"
        )
    print(f"{method} {url} -> {response.status_code}")
    return response.json() if response.content else None


def snapshot(client, paper_id):
    prefix = f"/papers/{paper_id}"
    return {
        "paper": request(client, "GET", prefix),
        **{
            kind: request(client, "GET", prefix + "/" + kind)
            for kind in ("notes", "jargon", "concepts", "saved-concept-graph")
        },
    }


def seed(client, state_path):
    if state_path.exists():
        raise ValueError("State already exists. Use a new evidence folder; do not overwrite it.")
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 72), TEXT)
        pdf = document.tobytes()
    uploaded = request(
        client,
        "POST",
        "/papers",
        files={"file": ("fahemni-week2-smoke.pdf", pdf, "application/pdf")},
    )
    if uploaded["status"] != "stored":
        raise ValueError("The API did not report a persisted upload.")
    paper_id = uploaded["paper_id"]
    prefix = f"/papers/{paper_id}"
    paper = request(client, "GET", prefix)
    passage_id = paper["passages"][0]["passage_id"]

    # Demonstrate create/read/update/delete before leaving one saved note/jargon.
    for kind, original, updated, id_field in (
        (
            "notes",
            {"text": "Initial note", "passage_id": passage_id},
            {"text": "Updated note about training", "passage_id": passage_id},
            "note_id",
        ),
        (
            "jargon",
            {"term": "gradient", "definition": "Initial definition", "passage_id": passage_id},
            {
                "term": "gradient",
                "definition": "Direction of increasing loss",
                "passage_id": passage_id,
                "explanation_origin": "paper",
                "quote": "A gradient points toward increasing loss.",
            },
            "jargon_id",
        ),
    ):
        row = request(client, "POST", prefix + "/" + kind, 201, json=original)
        detail = prefix + "/" + kind + "/" + row[id_field]
        request(client, "GET", detail)
        request(client, "PUT", detail, json=updated)
        request(client, "DELETE", detail, 204)
        request(client, "GET", detail, 404)
        request(client, "POST", prefix + "/" + kind, 201, json=updated)

    evidence = [
        {
            "paper_id": paper_id,
            "passage_id": passage_id,
            "page": 1,
            "quote": "A derivative describes change.",
        }
    ]
    derivative = {
        "concept_id": "derivative",
        "label": "Derivative",
        "explanation": "A derivative describes how a function changes.",
        "explanation_origin": "additional_background",
        "relevance": "It helps explain loss function gradients.",
        "relevance_score": 0.7,
        "evidence": evidence,
    }
    temporary = request(client, "POST", prefix + "/concepts", 201, json=derivative)
    detail = prefix + "/concepts/" + temporary["concept_id"]
    request(client, "GET", detail)
    request(
        client,
        "PUT",
        detail,
        json={**derivative, "explanation": "An edited explanation of local change."},
    )
    request(client, "DELETE", detail, 204)
    request(client, "GET", detail, 404)
    gradient = {
        **derivative,
        "concept_id": "gradient",
        "label": "Gradient",
        "evidence": [{**evidence[0], "quote": "A gradient points toward increasing loss."}],
    }
    graph = {
        "schema_version": "1.1",
        "paper_id": paper_id,
        "model": "synthetic-smoke-fixture",
        "concepts": [derivative, gradient],
        "edges": [{"prerequisite_id": "derivative", "dependent_id": "gradient"}],
        "learning_order": ["derivative", "gradient"],
        "warnings": [],
    }
    request(client, "PUT", prefix + "/saved-concept-graph", json=graph)
    known_url = prefix + "/concepts/gradient/known"
    for value in (True, False, True):
        row = request(client, "PUT", known_url, json={"is_known": value})
        if row["is_known"] is not value:
            raise ValueError("Known marker was not saved.")
    # Saving the same generated graph again must retain the learner's marker.
    request(client, "PUT", prefix + "/saved-concept-graph", json=graph)
    before = snapshot(client, paper_id)
    if not next(row for row in before["concepts"] if row["concept_id"] == "gradient")["is_known"]:
        raise ValueError("Graph replacement lost the known marker.")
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
    print(f"BEFORE paper_id={paper_id}")
    print(f"BEFORE payload_sha256={state['baseline_sha256']}")
    print(
        "CRUD PASSED: notes, jargon, concepts, known/un-known; graph re-save preserved the marker."
    )
    print("SEED PASSED. Recreate API/PostgreSQL without deleting volumes, then run verify.")


def verify(client, state_path):
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state["format_version"] != 1 or digest(state["baseline"]) != state["baseline_sha256"]:
        raise ValueError("Unsupported or modified baseline.")
    after = snapshot(client, state["paper_id"])
    if after != state["baseline"] or digest(after) != state["baseline_sha256"]:
        raise ValueError("Saved paper, notes, jargon, concepts, graph or known markers changed.")
    state_path.with_name(state_path.stem + "-after.json").write_text(
        json.dumps(after, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"AFTER paper_id={state['paper_id']}")
    print(f"AFTER payload_sha256={digest(after)}")
    print(
        "WEEK 2 PERSISTENCE PASSED: complete paper/study records and known markers are unchanged."
    )
    print("Keep this output with the recorded Compose down/up and container IDs.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seed", "verify"])
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--base-url", default="http://api:8000")
    args = parser.parse_args()
    try:
        with httpx.Client(
            base_url=args.base_url.rstrip("/"), timeout=30, trust_env=False
        ) as client:
            sign_in(client)
            (seed if args.action == "seed" else verify)(client, args.state)
    except (OSError, KeyError, TypeError, ValueError, StopIteration, httpx.HTTPError) as error:
        print(f"WEEK 2 CHECK FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
