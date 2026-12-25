"""PostgreSQL acceptance for issue #19; no speech model is required."""

import io
import json
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from app.audio_models import AudioRecord, AudioSource
from app.database import SessionLocal
from app.main import app
from app.models import Job, Paper, Passage
from app.services import audio_store
from app.workflow_models import WorkflowJob
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError


def wav_bytes():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(b"\x00\x00" * 80)
    return stream.getvalue()


@pytest.fixture(name="audio_case")
def audio_case_fixture(db, client):
    pages = []
    for number in (1, 2):
        paper = Paper(filename=f"audio-{number}.pdf", page_count=1)
        db.add(paper)
        db.flush()
        page = Passage(
            paper_id=paper.paper_id,
            passage_number=1,
            page_number=1,
            source_id=f"{paper.paper_id}:p1",
            text="A synthetic audio source. Unicode: café.",
        )
        db.add(page)
        db.flush()
        pages.append(page)
    db.commit()
    page = pages[0]
    payload = {
        "request_key": uuid4().hex,
        "kind": "read_aloud",
        "source_kind": "selection",
        "text": page.text,
        "sources": [
            {
                "page_number": 1,
                "source_id": page.source_id,
                "start_offset": 0,
                "end_offset": len(page.text),
            }
        ],
        "generation": {"voice": "synthetic-test", "settings": {"speed": 1.0}},
    }
    return client, db, pages, payload


def create(case):
    client, _, pages, payload = case
    response = client.post(f"/papers/{pages[0].paper_id}/audio-records", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def claim(client, record):
    response = client.post(
        f"/workflow-jobs/{record['job_id']}/claim", json={"worker_job_id": "synthetic-worker"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def completion(record, owner):
    return {
        "owner_token": owner["owner_token"],
        "expected_revision": owner["revision"],
        "transcript": record["input_text"],
        "segments": [{"text": record["input_text"], "source_positions": [0]}],
    }


def finish(client, record, payload, *, data=None, mime="audio/wav"):
    return client.post(
        f"/audio-records/{record['audio_id']}/complete",
        data={"payload": json.dumps(payload)},
        files={"file": ("synthetic.wav", wav_bytes() if data is None else data, mime)},
    )


def test_round_trip_audio_transcript_sources_and_range(audio_case):
    client, db, pages, _ = audio_case
    record = create(audio_case)
    assert record["job"]["status"] == "queued"
    assert record["transcript"] is None and "audio_data" not in record
    assert record["sources"][0]["passage_id"] == str(pages[0].passage_id)
    assert client.get(f"/audio-records/{record['audio_id']}/content").status_code == 409
    done = finish(client, record, completion(record, claim(client, record)))
    assert done.status_code == 200, done.text
    result = done.json()
    assert result["job"]["status"] == "finished"
    assert result["transcript"] == record["input_text"]
    assert result["byte_count"] == len(wav_bytes())
    assert result["audio_sha256"] == audio_store.sha256(wav_bytes())
    db.expire_all()
    read = client.get(f"/audio-records/{record['audio_id']}").json()
    assert read == result
    listed = client.get(f"/papers/{pages[0].paper_id}/audio-records").json()
    assert listed == [result]
    response = client.get(result["content_url"])
    assert response.content == wav_bytes()
    assert response.headers["content-type"] == "audio/wav"
    partial = client.get(result["content_url"], headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206 and partial.content == wav_bytes()[:10]
    assert partial.headers["content-range"] == f"bytes 0-9/{len(wav_bytes())}"
    assert client.get(result["content_url"], headers={"Range": "bytes=999999-"}).status_code == 416


def persisted_ids(db):
    """Detect new or missing records without assuming the entire test DB is empty."""
    return (
        set(db.scalars(select(AudioRecord.audio_id))),
        set(db.scalars(select(Job.job_id))),
        set(db.scalars(select(WorkflowJob.job_id))),
    )


@pytest.fixture(params=[False, True], ids=["baseline", "existing-records"])
def audio_case_with_background(audio_case, request):
    client, db, pages, payload = audio_case
    if request.param:
        # Simulate existing work on another paper, including extraction jobs and
        # an audio request. All of these rows belong to the rollback fixture.
        other = pages[1]
        db.add_all(Job(paper_id=other.paper_id, job_type="extraction") for _ in range(11))
        db.flush()
        unrelated = {
            **payload,
            "request_key": uuid4().hex,
            "sources": [{**payload["sources"][0], "source_id": other.source_id}],
        }
        response = client.post(f"/papers/{other.paper_id}/audio-records", json=unrelated)
        assert response.status_code == 201, response.text
    return audio_case


def test_request_replay_and_changed_payload_conflict(audio_case_with_background):
    case = audio_case_with_background
    client, db, _, payload = case
    audio_ids, job_ids, workflow_ids = persisted_ids(db)
    first = create(case)
    expected = (
        audio_ids | {UUID(first["audio_id"])},
        job_ids | {UUID(first["job_id"])},
        workflow_ids | {UUID(first["job_id"])},
    )
    assert persisted_ids(db) == expected
    assert create(case)["audio_id"] == first["audio_id"]
    assert persisted_ids(db) == expected
    payload["generation"] = {"voice": "another"}
    assert (
        client.post(f"/papers/{first['paper_id']}/audio-records", json=payload).status_code == 409
    )
    assert persisted_ids(db) == expected


@pytest.mark.parametrize("change", ["foreign_source", "offset", "text", "reverse", "extra"])
def test_invalid_sources_or_contract_do_not_create_jobs(audio_case_with_background, change):
    client, db, pages, payload = audio_case_with_background
    before = persisted_ids(db)
    if change == "foreign_source":
        payload["sources"][0]["source_id"] = pages[1].source_id
    elif change == "offset":
        payload["sources"][0]["end_offset"] += 1
    elif change == "text":
        payload["text"] += "invented"
    elif change == "reverse":
        payload["sources"][0]["start_offset"] = payload["sources"][0]["end_offset"]
    else:
        payload["unrecognized"] = True
    result = client.post(f"/papers/{pages[0].paper_id}/audio-records", json=payload)
    assert result.status_code == 422, result.text
    assert persisted_ids(db) == before


def test_completion_is_idempotent_and_immutable(audio_case):
    client = audio_case[0]
    record = create(audio_case)
    payload = completion(record, claim(client, record))
    first = finish(client, record, payload)
    assert first.status_code == 200, first.text
    assert finish(client, record, payload).json() == first.json()
    assert finish(client, record, payload, data=wav_bytes() + b"x").status_code == 409


@pytest.mark.parametrize(
    "change,expected",
    [
        ("owner", 409),
        ("revision", 409),
        ("transcript", 422),
        ("source", 422),
        ("mime", 415),
        ("invalid_file", 422),
        ("empty_file", 422),
        ("invalid_json", 422),
    ],
)
def test_failed_completion_does_not_finish_job(audio_case, change, expected):
    client, db, _, _ = audio_case
    record = create(audio_case)
    payload = completion(record, claim(client, record))
    options = {}
    if change == "owner":
        payload["owner_token"] = str(uuid4())
    elif change == "revision":
        payload["expected_revision"] += 1
    elif change == "transcript":
        payload["transcript"] = payload["segments"][0]["text"] = "different text"
    elif change == "source":
        payload["segments"][0]["source_positions"] = [1]
    elif change == "mime":
        options["mime"] = "text/plain"
    elif change == "invalid_file":
        options["data"] = b"not a WAV"
    elif change == "empty_file":
        options["data"] = b""
    else:
        payload["unexpected"] = True
    response = finish(client, record, payload, **options)
    assert response.status_code == expected, response.text
    db.expire_all()
    assert db.get(Job, record["job_id"]).status == "started"
    assert db.get(AudioRecord, record["audio_id"]).audio_data is None


def test_checkpoint_fail_retry_reclaim_and_finish(audio_case):
    client = audio_case[0]
    record = create(audio_case)
    owner = claim(client, record)
    checkpoint = client.put(
        f"/workflow-jobs/{record['job_id']}/checkpoint",
        json={
            "owner_token": owner["owner_token"],
            "expected_revision": owner["revision"],
            "cursor": {"completed_segments": 1},
        },
    ).json()
    failed = client.post(
        f"/workflow-jobs/{record['job_id']}/fail",
        json={
            "owner_token": owner["owner_token"],
            "expected_revision": checkpoint["revision"],
            "error_message": "Synthetic interruption",
        },
    ).json()
    retried = client.post(
        f"/workflow-jobs/{record['job_id']}/retry", json={"expected_revision": failed["revision"]}
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["cursor"] == {"completed_segments": 1}
    assert finish(client, record, completion(record, owner)).status_code == 409
    new_owner = claim(client, record)
    assert new_owner["owner_token"] != owner["owner_token"]
    assert finish(client, record, completion(record, new_owner)).status_code == 200


def test_expired_lease_can_be_reclaimed_and_stale_worker_is_fenced(audio_case):
    client, db, _, _ = audio_case
    record = create(audio_case)
    owner = claim(client, record)
    db.get(WorkflowJob, record["job_id"]).lease_expires_at = datetime.now(UTC) - timedelta(
        seconds=5
    )
    db.commit()
    assert finish(client, record, completion(record, owner)).status_code == 409
    next_owner = claim(client, record)
    assert next_owner["attempts"] == 2
    assert finish(client, record, completion(record, owner)).status_code == 409
    assert finish(client, record, completion(record, next_owner)).status_code == 200


def test_source_changes_are_detected(audio_case):
    client, db, pages, _ = audio_case
    record = create(audio_case)
    owner = claim(client, record)
    pages[0].text += " changed after request"
    db.commit()
    response = finish(client, record, completion(record, owner))
    assert response.status_code == 409, response.text
    assert db.get(AudioRecord, record["audio_id"]).audio_data is None


def test_database_prevents_cross_paper_source(audio_case):
    _, db, pages, _ = audio_case
    record = create(audio_case)
    source = db.scalar(select(AudioSource).where(AudioSource.audio_id == record["audio_id"]))
    with pytest.raises(IntegrityError), db.begin_nested():
        source.passage_id = pages[1].passage_id
        db.flush()


@pytest.mark.parametrize("mode", ["synthetic-mode-1", "synthetic-mode-2", "synthetic-mode-3"])
def test_podcast_mode_is_preserved_without_inventing_generator_mode_names(audio_case, mode):
    client, _, _, payload = audio_case
    payload.update(kind="podcast", podcast_mode=mode)
    record = create(audio_case)
    assert record["podcast_mode"] == mode
    value = completion(record, claim(client, record))
    value["transcript"] = value["segments"][0]["text"] = "A synthetic podcast explanation."
    value["segments"][0]["evidence"] = [
        {
            "source_position": 0,
            "quote": "A synthetic audio source.",
        }
    ]
    assert finish(client, record, value).status_code == 200


def test_multi_page_section_preserves_exact_mapper_shape(audio_case):
    client, db, pages, payload = audio_case
    page = pages[0]
    db.get(Paper, page.paper_id).page_count = 2
    next_page = Passage(
        paper_id=page.paper_id,
        passage_number=2,
        page_number=2,
        source_id=f"{page.paper_id}:p2",
        text="A second page.",
    )
    db.add(next_page)
    db.commit()
    payload["source_kind"] = "section"
    payload["sources"].append(
        {
            "page_number": 2,
            "source_id": next_page.source_id,
            "start_offset": 0,
            "end_offset": len(next_page.text),
        }
    )
    payload["text"] += "\n" + next_page.text
    record = create(audio_case)
    assert [s["page_number"] for s in record["sources"]] == [1, 2]
    value = completion(record, claim(client, record))
    value["segments"][0]["source_positions"] = [0, 1]
    assert finish(client, record, value).status_code == 200


def test_missing_records_and_duplicate_router_contract(client):
    missing = str(uuid4())
    assert client.get(f"/audio-records/{missing}").status_code == 404
    assert client.get(f"/papers/{missing}/audio-records").status_code == 404
    paths = client.get("/openapi.json").json()["paths"]
    assert "/papers/{paper_id}/audio-records" in paths
    assert "/audio-records/{audio_id}/complete" in paths
    assert "/audio-records/{audio_id}/content" in paths


def test_upload_limit_keeps_output_unwritten(audio_case, monkeypatch):
    client, db, _, _ = audio_case
    record = create(audio_case)
    value = completion(record, claim(client, record))
    monkeypatch.setattr(audio_store, "MAX_AUDIO_BYTES", 32)
    response = finish(client, record, value)
    assert response.status_code == 413
    assert db.get(AudioRecord, record["audio_id"]).audio_data is None
    assert db.get(Job, record["job_id"]).status == "started"


def test_output_and_job_roll_back_together_on_database_failure(audio_case, monkeypatch):
    client, db, _, _ = audio_case
    record = create(audio_case)
    value = completion(record, claim(client, record))

    def injected_failure(session, *args, **kwargs):
        session.flush()  # Force output through SQL before the simulated interruption.
        raise RuntimeError("Synthetic failure before job completion")

    monkeypatch.setattr(audio_store.workflow, "finish", injected_failure)
    with pytest.raises(RuntimeError, match="Synthetic failure"):
        finish(client, record, value)
    db.expire_all()
    assert db.get(AudioRecord, record["audio_id"]).audio_data is None
    assert db.get(AudioRecord, record["audio_id"]).transcript is None
    assert db.get(Job, record["job_id"]).status == "started"


def test_concurrent_creations_and_completions_are_idempotent():
    # Independent committed sessions model two API processes; savepoint fixtures
    # intentionally cannot expose their uncommitted rows to other connections.
    with SessionLocal() as db:
        paper = Paper(filename="week4-concurrency-synthetic.pdf", page_count=1)
        db.add(paper)
        db.flush()
        paper_id = paper.paper_id
        text = "Synthetic concurrent audio input."
        page = Passage(
            paper_id=paper_id,
            passage_number=1,
            page_number=1,
            source_id=f"{paper_id}:p1",
            text=text,
        )
        db.add(page)
        db.commit()
    try:
        value = {
            "request_key": uuid4().hex,
            "kind": "read_aloud",
            "source_kind": "selection",
            "text": text,
            "sources": [
                {
                    "page_number": 1,
                    "source_id": f"{paper_id}:p1",
                    "start_offset": 0,
                    "end_offset": len(text),
                }
            ],
        }

        def create_request(_):
            with TestClient(app) as client:
                response = client.post(f"/papers/{paper_id}/audio-records", json=value)
                assert response.status_code == 201, response.text
                return response.json()

        with ThreadPoolExecutor(max_workers=2) as pool:
            records = list(pool.map(create_request, range(2)))
        assert records[0]["audio_id"] == records[1]["audio_id"]
        record = records[0]
        with TestClient(app) as client:
            owner = claim(client, record)
        payload = completion(record, owner)

        def complete_request(_):
            with TestClient(app) as client:
                response = finish(client, record, payload)
                assert response.status_code == 200, response.text
                return response.json()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs = list(pool.map(complete_request, range(2)))
        assert outputs[0] == outputs[1]
        with SessionLocal() as db:
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(AudioRecord)
                    .where(AudioRecord.paper_id == paper_id)
                )
                == 1
            )
    finally:
        with SessionLocal() as db:
            db.execute(delete(AudioSource).where(AudioSource.paper_id == paper_id))
            db.execute(delete(AudioRecord).where(AudioRecord.paper_id == paper_id))
            ids = select(Job.job_id).where(Job.paper_id == paper_id)
            db.execute(delete(WorkflowJob).where(WorkflowJob.job_id.in_(ids)))
            db.execute(delete(Job).where(Job.paper_id == paper_id))
            db.execute(delete(Passage).where(Passage.paper_id == paper_id))
            db.execute(delete(Paper).where(Paper.paper_id == paper_id))
            db.commit()
