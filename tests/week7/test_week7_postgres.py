"""End-to-end persistence-router acceptance on real disposable PostgreSQL databases."""

import io
import json
import os
import wave
from contextlib import contextmanager
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from scripts import week4_backup as w4
from scripts import week5_backup as w5
from scripts import week6_release as release
from scripts import week7_artifacts as artifacts
from scripts import week7_handoff as handoff
from scripts import week7_provenance as provenance

HEAD = "b5210c200005"


@pytest.fixture
def database(tmp_path):
    native = os.environ.get("PG_BIN_DIR")
    container = os.environ.get("WEEK7_POSTGRES_CONTAINER")
    if not native and not container:
        if os.environ.get("WEEK7_REQUIRE_POSTGRES") == "1":
            pytest.fail("PostgreSQL integration configuration is required.")
        pytest.skip("Set PG_BIN_DIR or WEEK7_POSTGRES_CONTAINER for PostgreSQL integration.")
    url = release.database_url(os.environ["DATABASE_URL"])
    tools = w4.Tools(native=bool(native), bin_dir=native, container=container,
                     database=url.database, user=url.username)
    # Same cluster/role check before even creating the synthetic source database.
    major = tools.sql("SHOW server_version_num", database="postgres")
    release.verify_cluster(tools, url, {"server_version": str(int(major) // 10000)})
    name = "fahemni_w4_restore_" + uuid4().hex[:12]
    assert name != url.database
    assert tools.sql(f"SELECT count(*) FROM pg_database WHERE datname='{name}'",
                     database="postgres") == "0"
    tools.run("createdb", ["--maintenance-db=postgres", "--template=template0", name])
    owned = [name]
    try:
        tools.database = name
        release.migrate(url, name, "upgrade", HEAD)
        yield tools, url, name
    finally:
        for path in tmp_path.rglob("rehearsal.json"):
            report = json.loads(path.read_text())
            owned.extend(report["scratch_databases"].values())
        for alias in reversed(list(dict.fromkeys(owned))):
            assert alias != url.database
            assert alias.startswith(("fahemni_w4_restore_", "fahemni_w6_fresh_"))
            tools.run("dropdb", ["--maintenance-db=postgres", "--if-exists", alias])


@contextmanager
def client_for(url):
    # Use production routers and services, without full app's inference/Redis imports.
    # Override the actual dependency with fresh sessions bound only to a disposable DB.
    from app.accounts import skip_accounts
    from app.database import get_db
    from app.routers import audio_records, papers, study, workflows
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    engine = create_engine(url, pool_pre_ping=True)
    app = FastAPI()
    for router in (papers.router, study.router, workflows.router, audio_records.router):
        app.include_router(router)

    def db():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = db
    skip_accounts(app)  # these checks are about stored records, not accounts
    try:
        with TestClient(app) as client:
            yield client
    finally:
        engine.dispose()


def request(client, method, path, status=200, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == status, (method, path, response.status_code, response.text)
    return response.json()


def owner(job):
    return {"owner_token": job["owner_token"], "expected_revision": job["revision"]}


def silent_wav():
    # Synthetic silence only: a valid PCM storage fixture, not generated speech or music.
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 80)
    return buf.getvalue()


def seed(client):
    files = artifacts.approved_payload()
    manifest = json.loads(files[artifacts.SNAPSHOT])
    papers = []
    for item in manifest["papers"]:
        upload = {"file": (item["path"].split("/")[-1], files[item["path"]], "application/pdf")}
        result = request(client, "POST", "/papers", files=upload)
        again = request(client, "POST", "/papers", files=upload)
        assert again["status"] == "duplicate" and again["paper_id"] == result["paper_id"]
        url = "/papers/" + result["paper_id"]
        page = request(client, "GET", url)
        q = item["questions"][0]
        passage = next(p for p in page["passages"] if p["page_number"] == q["page"])
        evidence = {"paper_id": page["paper_id"], "passage_id": passage["passage_id"],
                    "page": q["page"], "quote": q["quote"]}
        assert passage["text"][q["start_offset"]:q["end_offset"]] == q["quote"]
        papers.append((url, page, passage, evidence, q))
    path, paper, passage, ev, question = papers[0]
    other = papers[1]
    note = request(client, "POST", path + "/notes", 201, json={
        "text": "Synthetic saved note", "passage_id": passage["passage_id"], "page_number": ev["page"],
    })
    request(client, "POST", path + "/notes", 201, json={"text": "Synthetic unanchored note"})
    jargon = request(client, "POST", path + "/jargon", 201, json={
        "term": question["answer"], "definition": "Synthetic definition", "explanation_origin": "paper",
        "passage_id": passage["passage_id"], "page_number": ev["page"], "quote": ev["quote"],
    })
    request(client, "POST", path + "/jargon", 201, json={
        "term": "Background", "definition": "Synthetic background", "explanation_origin": "additional_background",
    })
    graph = {
        "schema_version": "1.1", "paper_id": paper["paper_id"], "model": "synthetic",
        "concepts": [{
            "concept_id": concept, "label": concept, "explanation": "Synthetic explanation",
            "explanation_origin": "paper", "relevance": "high", "relevance_score": 0.9,
            "evidence": [ev],
        } for concept in ("foundation", "application")],
        "edges": [{"prerequisite_id": "foundation", "dependent_id": "application"}],
        "learning_order": ["foundation", "application"],
    }
    request(client, "PUT", path + "/saved-concept-graph", json=graph)
    request(client, "PUT", path + "/concepts/foundation/known", json={"is_known": True})
    # Verify cross-paper provenance cannot be accepted through save endpoints.
    request(client, "POST", path + "/notes", 422, json={
        "text": "Invalid cross-paper note", "passage_id": other[2]["passage_id"],
    })

    coll = request(client, "POST", "/collections", 201, json={"name": "Synthetic final verification"})
    base = f"/collections/{coll['collection_id']}"
    ids = [p[1]["paper_id"] for p in papers]
    request(client, "POST", base + "/papers", json={"paper_ids": ids})
    batch_payload = {"paper_ids": ids, "request_key": "week7-synthetic-batch", "fields": [
        {"field_id": "answer", "description": "Reference answer"},
        {"field_id": "missing", "description": "Not reported"},
    ]}
    batch = request(client, "POST", base + "/batches", 201, json=batch_payload)
    batch_path = base + "/batches/" + batch["batch_id"]
    assert request(client, "POST", base + "/batches", 201, json=batch_payload)["batch_id"] == batch["batch_id"]
    job_by_paper = {j["paper_id"]: j for j in batch["jobs"]}
    jobs = [f"/workflow-jobs/{job_by_paper[pid]['job_id']}" for pid in ids]

    def payload(i):
        _, p, _, evidence, q = papers[i]
        return {
            "schema_version": "1.0", "paper_id": p["paper_id"], "model": "synthetic",
            "prompt_version": "week7-fixture-v1", "fields": [
                {"field_id": "answer", "status": "reported", "value": q["answer"], "evidence": [evidence]},
                {"field_id": "missing", "status": "not_reported", "reason": "Not supplied"},
            ],
        }

    claimed = request(client, "POST", jobs[0] + "/claim", json={})
    checkpoint = request(client, "PUT", jobs[0] + "/checkpoint", json={
        **owner(claimed), "cursor": {"stage": "validated"},
    })
    # checkpoint response does not include owner_token; preserve it from claim.
    completed_payload = {"owner_token": claimed["owner_token"],
                         "expected_revision": checkpoint["revision"], "extraction": payload(0)}
    completed = request(client, "POST", jobs[0] + "/complete-extraction", json=completed_payload)
    extraction_path = "/extractions/" + completed["result"]["extraction_id"]
    extraction = request(client, "GET", extraction_path)
    field = next(f for f in extraction["fields"] if f["field_id"] == "answer")
    field_path = extraction_path + "/fields/" + field["field_record_id"]
    correction = {**payload(0)["fields"][0], "expected_version": 1,
                  "value": question["answer"] + " (reviewed)", "change_reason": "Synthetic correction"}
    request(client, "PUT", field_path, json=correction)
    request(client, "PUT", field_path, 409, json=correction)
    # Interrupted job is returned to queued state with its persisted checkpoint.
    claimed = request(client, "POST", jobs[1] + "/claim", json={})
    checkpoint = request(client, "PUT", jobs[1] + "/checkpoint", json={
        **owner(claimed), "cursor": {"stage": "before-completion"},
    })
    failed = request(client, "POST", jobs[1] + "/fail", json={
        "owner_token": claimed["owner_token"], "expected_revision": checkpoint["revision"],
        "error_message": "synthetic interruption",
    })
    request(client, "POST", jobs[1] + "/retry", json={"expected_revision": failed["revision"]})
    # Reuse exact approved PDF quote and offsets in persisted audio source.
    audio = request(client, "POST", path + "/audio-records", 201, json={
        "request_key": "week7-synthetic-audio", "kind": "read_aloud", "source_kind": "selection",
        "text": question["quote"], "sources": [{
            "page_number": ev["page"], "source_id": passage["source_id"],
            "start_offset": question["start_offset"], "end_offset": question["end_offset"],
        }], "generation": {"voice": "synthetic-silence-fixture"},
    })
    audio_path = "/audio-records/" + audio["audio_id"]
    claim = request(client, "POST", f"/workflow-jobs/{audio['job_id']}/claim", json={})
    audio_payload = {**owner(claim), "transcript": question["quote"], "segments": [
        {"text": question["quote"], "source_positions": [0]},
    ]}
    request(client, "POST", audio_path + "/complete",
            data={"payload": json.dumps(audio_payload)},
            files={"file": ("silent.wav", silent_wav(), "audio/wav")})
    routes = [p[0] for p in papers] + [
        path + "/notes", path + "/notes/" + note["note_id"],
        path + "/jargon", path + "/jargon/" + jargon["jargon_id"],
        path + "/concepts", path + "/saved-concept-graph", base, batch_path,
        *jobs, base + "/extractions", extraction_path, field_path + "/history",
        path + "/audio-records", audio_path,
    ]
    return routes, audio_path, jobs, payload(1), extraction_path, batch_path


def read_all(client, routes, audio_path):
    values = {route: request(client, "GET", route) for route in routes}
    response = client.get(audio_path + "/content")
    assert response.status_code == 200 and response.content == silent_wav()
    partial = client.get(audio_path + "/content", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206 and partial.content == response.content[:10]
    return values


@pytest.mark.parametrize("catalog_version", ["v1", "v2"])
def test_final_api_records_provenance_backup_rollback_and_resume(database, tmp_path, catalog_version):
    tools, url, source = database
    source_url = url.set(database=source)
    with client_for(source_url) as client:
        routes, audio_path, jobs, pending_payload, extraction_path, batch_path = seed(client)
        if catalog_version == "v2":
            snapshot = json.loads(handoff.verified_payload()[handoff.SNAPSHOT])
            for item in snapshot["development"]:
                pdf = handoff.read(handoff.ROOT, item["path"], binary=True)
                upload = {"file": (item["path"].split("/")[-1], pdf, "application/pdf")}
                result = client.post("/papers", files=upload)
                assert result.status_code in (200, 201), result.text
                page = request(client, "GET", "/papers/" + result.json()["paper_id"])
                q = item["question"]
                passage = next(p for p in page["passages"] if p["page_number"] == q["page"])
                assert passage["text"][q["start_offset"]:q["end_offset"]] == q["quote"]
        before = read_all(client, routes, audio_path)
    # Reopen all sessions (no reuse of ORM identity map or in-memory frontend state).
    with client_for(source_url) as client:
        assert read_all(client, routes, audio_path) == before
    initial = provenance.audit(source_url, HEAD, require_coverage=True, catalog_version=catalog_version)
    assert initial["status"] == "passed", initial
    assert initial["coverage"]["approved_papers_mapped"] == (10 if catalog_version == "v2" else 2)
    baseline = w4.snapshot(tools)
    archive = w5.backup(tools, tmp_path / "managed")
    run = release.rehearse(tools, source_url, archive, tmp_path / "release", HEAD)
    assert run["status"] == run["rollback_status"] == "passed"

    for label in ("upgrade", "candidate_restore", "rollback"):
        alias = run["scratch_databases"][label]
        target = url.set(database=alias)
        assert provenance.audit(target, HEAD, require_coverage=True, catalog_version=catalog_version) == initial
        assert w4.snapshot(tools, database=alias) == baseline
        with client_for(target) as client:
            assert read_all(client, routes, audio_path) == before

    # Resume ONLY the isolated candidate restore, demonstrating durable retry.
    candidate = run["scratch_databases"]["candidate_restore"]
    with client_for(url.set(database=candidate)) as client:
        pending = request(client, "GET", jobs[1])
        assert pending["status"] == "queued" and pending["cursor"] == {"stage": "before-completion"}
        claimed = request(client, "POST", jobs[1] + "/claim", json={})
        assert claimed["attempts"] == 2
        complete = {**owner(claimed), "extraction": pending_payload}
        first = request(client, "POST", jobs[1] + "/complete-extraction", json=complete)
        assert request(client, "POST", jobs[1] + "/complete-extraction", json=complete) == first
        assert request(client, "GET", extraction_path) == before[extraction_path]
        assert request(client, "GET", batch_path)["counts"]["finished"] == 2
    resumed = provenance.audit(url.set(database=candidate), HEAD, catalog_version=catalog_version)
    assert resumed["status"] == "passed", resumed
    assert resumed["coverage"]["completed_extractions"] == 2

    # Corrupt only this disposable copy. Integrity fingerprints alone are not enough
    # if a bad record was already in a backup: check semantic provenance independently.
    tools.sql("""
        UPDATE notes SET page_number = 2 WHERE passage_id IS NOT NULL;
        UPDATE extraction_evidence SET quote = 'synthetic wrong quote';
        UPDATE correction_history SET "after" = jsonb_set("after", '{value}', '"wrong value"');
        UPDATE audio_sources SET passage_sha256 = repeat('0',64);
        UPDATE audio_records SET audio_sha256 = repeat('0',64),
            segments = '[{"text":"wrong transcript","source_positions":[99]}]';
        UPDATE workflow_jobs SET result = '{"kind":"extraction","extraction_id":"wrong"}'
            WHERE batch_id IS NOT NULL AND result IS NOT NULL;
    """, database=candidate)
    bad = provenance.audit(url.set(database=candidate), HEAD, catalog_version=catalog_version)
    assert bad["status"] == "failed"
    assert {"source-page-matches", "quote-in-passage", "correction-current-state",
            "audio-source-snapshot", "audio-bytes-integrity", "audio-segment-source-positions",
            "finished-job-result-origin"} <= bad["violations"].keys()
    assert "synthetic wrong quote" not in json.dumps(bad)
    assert w4.snapshot(tools) == baseline
    assert provenance.audit(source_url, HEAD, require_coverage=True, catalog_version=catalog_version) == initial
    assert provenance.audit(url.set(database=run["scratch_databases"]["rollback"]), HEAD,
                            require_coverage=True, catalog_version=catalog_version) == initial
