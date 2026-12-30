"""Save synthetic audio; verify it after restart; resume an interrupted job.

Uses a short silent PCM WAV as a storage fixture, not generated podcast speech.
Run from a disposable API image with the repo mounted; see the Week 4 guide.
"""

import argparse
import hashlib
import io
import json
import sys
import wave
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import pymupdf
from api_sign_in import sign_in


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def wav_bytes():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(b"\x00\x00" * 800)
    return stream.getvalue()


def request(client, method, path, expected=200, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code != expected:
        raise ValueError(f"{method} {path}: expected {expected}; got {response.status_code}")
    print(f"{method} {path} -> {response.status_code}")
    return response.json()


def complete(client, record, owner):
    payload = {
        "owner_token": owner["owner_token"],
        "expected_revision": owner["revision"],
        "transcript": record["input_text"],
        "segments": [{"text": record["input_text"], "source_positions": [0]}],
    }
    return request(
        client,
        "POST",
        f"/audio-records/{record['audio_id']}/complete",
        data={"payload": json.dumps(payload)},
        files={"file": ("synthetic-silence.wav", wav_bytes(), "audio/wav")},
    )


def snapshot(client, ids):
    records = [request(client, "GET", f"/audio-records/{key}") for key in ids["audio_ids"]]
    response = client.get(f"/audio-records/{ids['audio_ids'][0]}/content")
    if response.status_code != 200 or response.content != wav_bytes():
        raise ValueError("Stored audio differs from the original WAV bytes.")
    return {
        "records": records,
        "audio_sha256": hashlib.sha256(response.content).hexdigest(),
        "paper": request(client, "GET", f"/papers/{ids['paper_id']}"),
    }


def seed(client, path):
    if path.exists():
        raise ValueError("State file exists; use a new evidence folder.")
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((40, 72), "Synthetic Week 4 source for audio persistence.")
        document.set_metadata({"title": "Week4 synthetic " + uuid4().hex})
        data = document.tobytes()
    paper_id = request(
        client,
        "POST",
        "/papers",
        200,
        files={"file": ("week4-synthetic.pdf", data, "application/pdf")},
    )["paper_id"]
    paper = request(client, "GET", f"/papers/{paper_id}")
    source = paper["passages"][0]
    payload = {
        "request_key": "week4-" + uuid4().hex,
        "kind": "read_aloud",
        "source_kind": "selection",
        "text": source["text"],
        "sources": [
            {
                "page_number": source["page_number"],
                "source_id": source["source_id"],
                "start_offset": 0,
                "end_offset": len(source["text"]),
            }
        ],
        "generation": {"voice": "synthetic-silent-WAV", "purpose": "storage acceptance"},
    }
    first = request(client, "POST", f"/papers/{paper_id}/audio-records", 201, json=payload)
    replay = request(client, "POST", f"/papers/{paper_id}/audio-records", 201, json=payload)
    if replay["audio_id"] != first["audio_id"]:
        raise ValueError("Idempotent creation produced another record.")
    owner = request(client, "POST", f"/workflow-jobs/{first['job_id']}/claim", json={})
    complete(client, first, owner)
    payload["request_key"] = "week4-resume-" + uuid4().hex
    second = request(client, "POST", f"/papers/{paper_id}/audio-records", 201, json=payload)
    owner = request(client, "POST", f"/workflow-jobs/{second['job_id']}/claim", json={})
    checkpoint = request(
        client,
        "PUT",
        f"/workflow-jobs/{second['job_id']}/checkpoint",
        json={
            "owner_token": owner["owner_token"],
            "expected_revision": owner["revision"],
            "cursor": {"completed_segments": 1, "next_segment": 2},
        },
    )
    request(
        client,
        "POST",
        f"/workflow-jobs/{second['job_id']}/fail",
        json={
            "owner_token": owner["owner_token"],
            "expected_revision": checkpoint["revision"],
            "error_message": "Synthetic interruption for restart verification",
        },
    )
    ids = {"paper_id": paper_id, "audio_ids": [first["audio_id"], second["audio_id"]]}
    baseline = snapshot(client, ids)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(
            {"format_version": 1, "ids": ids, "baseline_sha256": digest(baseline)}, stream, indent=2
        )
        stream.write("\n")
    print("SEED PASS: audio, transcript, provenance and interrupted checkpoint saved.")


def verify(client, path):
    state = json.loads(path.read_text(encoding="utf-8"))
    if digest(snapshot(client, state["ids"])) != state["baseline_sha256"]:
        raise ValueError("Saved records changed or were lost after restart.")
    print("VERIFY PASS: all saved record fields and audio bytes match the pre-restart baseline.")


def resume(client, path):
    state = json.loads(path.read_text(encoding="utf-8"))
    record = request(client, "GET", f"/audio-records/{state['ids']['audio_ids'][1]}")
    if record["job"]["status"] == "finished":
        print("RESUME PASS: interrupted audio already completed.")
        return
    request(
        client,
        "POST",
        f"/workflow-jobs/{record['job_id']}/retry",
        json={"expected_revision": record["job"]["revision"]},
    )
    owner = request(client, "POST", f"/workflow-jobs/{record['job_id']}/claim", json={})
    if owner["cursor"] != {"completed_segments": 1, "next_segment": 2}:
        raise ValueError("Interrupted checkpoint was not retained.")
    complete(client, record, owner)
    print("RESUME PASS: original audio/job IDs retained; checkpoint resumed and output saved.")


@contextmanager
def api_client(args):
    if args.local_app:
        from app.accounts import skip_accounts
        from app.main import app
        from fastapi.testclient import TestClient

        skip_accounts(app)
        with TestClient(app) as client:
            yield client
    else:
        with httpx.Client(base_url=args.base_url, timeout=60) as client:
            sign_in(client)
            yield client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://api:8000")
    parser.add_argument("--local-app", action="store_true", help="In-process API for CI")
    parser.add_argument("action", choices=("seed", "verify", "resume"))
    parser.add_argument("--state", required=True, type=Path)
    args = parser.parse_args()
    try:
        with api_client(args) as client:
            {"seed": seed, "verify": verify, "resume": resume}[args.action](client, args.state)
    except (OSError, ValueError, httpx.HTTPError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
