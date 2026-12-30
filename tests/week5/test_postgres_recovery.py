"""Actual PostgreSQL migration/restore, with isolated synthetic databases only."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import make_url

from scripts import week4_backup as w4
from scripts import week5_backup as w5

ROOT = Path(__file__).resolve().parents[2]
INITIAL = "89d83822a3d7"
MERGED = "e3140a190002"
FIELDS = "f3140b190003"
HEAD = "b5210c200005"


def uid():
    return str(uuid4())


def migrate(url, action, revision):
    env = dict(os.environ, DATABASE_URL=url.render_as_string(hide_password=False))
    subprocess.run(
        [sys.executable, "-m", "alembic", action, revision],
        cwd=ROOT / "services/api",
        env=env,
        check=True,
    )


@pytest.fixture
def database():
    native_bin = os.environ.get("PG_BIN_DIR")
    container = os.environ.get("WEEK5_POSTGRES_CONTAINER")
    if not native_bin and not container:
        if os.environ.get("WEEK5_REQUIRE_POSTGRES") == "1":
            pytest.fail("PostgreSQL integration configuration is required.")
        pytest.skip("Real PostgreSQL test: set PG_BIN_DIR or WEEK5_POSTGRES_CONTAINER.")
    url = make_url(os.environ["DATABASE_URL"])
    tools = w4.Tools(
        native=bool(native_bin),
        bin_dir=native_bin,
        container=container,
        user=url.username or "fahemni",
        database=url.database,
    )
    names = []

    def new_db(prefix, *, create=True):
        name = prefix + uuid4().hex[:12]
        if create:
            tools.run("createdb", ["--maintenance-db=postgres", "--template=template0", name])
            names.append(name)
        return name, url.set(database=name)

    try:
        yield tools, new_db, names
    finally:
        # The list holds only databases created by this test, never the application DB.
        for name in reversed(names):
            tools.run("dropdb", ["--maintenance-db=postgres", "--if-exists", name])


def seed_initial(tools):
    paper, passage, note, job = (uid() for _ in range(4))
    tools.sql(f"""
        INSERT INTO papers(paper_id,filename,page_count) VALUES ('{paper}','synthetic.pdf',1);
        INSERT INTO passages(passage_id,paper_id,passage_number,page_number,source_id,text)
        VALUES ('{passage}','{paper}',1,1,'{paper}:p1','Synthetic evidence');
        INSERT INTO notes(note_id,paper_id,passage_id,page_number,text)
        VALUES ('{note}','{paper}','{passage}',1,'Synthetic saved note');
        INSERT INTO jobs(job_id,paper_id,job_type,status)
        VALUES ('{job}','{paper}','extraction','queued');
    """)
    return paper, passage, job


def seed_study_and_workflow(tools, paper, passage, job):
    concept, evidence, jargon, collection, batch, extraction, field, correction, ev = (
        uid() for _ in range(9)
    )
    tools.sql(f"""
        INSERT INTO concept_graph_states(paper_id,schema_version,edges,learning_order,warnings)
        VALUES ('{paper}','1','[]','[]','[]');
        INSERT INTO saved_concepts(record_id,paper_id,concept_id,label,explanation,
        explanation_origin,relevance,is_known)
        VALUES ('{concept}','{paper}','test','Test','Synthetic evidence','paper','high',true);
        INSERT INTO concept_evidence(evidence_id,paper_id,concept_record_id,passage_id,
        page_number,quote) VALUES ('{evidence}','{paper}','{concept}','{passage}',1,'Synthetic evidence');
        INSERT INTO jargon_entries(jargon_id,paper_id,passage_id,page_number,term,definition,
        explanation_origin,quote) VALUES
        ('{jargon}','{paper}','{passage}',1,'Synthetic','Test definition','paper','Synthetic evidence');
        INSERT INTO collections(collection_id,name) VALUES ('{collection}','Synthetic collection');
        INSERT INTO collection_papers(collection_id,paper_id) VALUES ('{collection}','{paper}');
        INSERT INTO batch_runs(batch_id,collection_id,request_key,request_sha256)
        VALUES ('{batch}','{collection}','test-batch','{"1" * 64}');
        INSERT INTO workflow_jobs(job_id,batch_id,collection_id,request_key,request_sha256,
        revision,cursor,attempts) VALUES
        ('{job}','{batch}','{collection}','test-job','{"2" * 64}',1,'{{"next_field":"dataset"}}',1);
        INSERT INTO extraction_records(extraction_id,collection_id,paper_id,schema_version,
        input_sha256,revision) VALUES
        ('{extraction}','{collection}','{paper}','1','{"3" * 64}',2);
        INSERT INTO extraction_fields(field_record_id,extraction_id,paper_id,field_id,status,value,
        review_state,version,original) VALUES
        ('{field}','{extraction}','{paper}','dataset','reported','Reviewed','corrected',2,'{{"value":"Original"}}');
        INSERT INTO correction_history(correction_id,field_record_id,version,"before","after",
        change_reason,actor) VALUES
        ('{correction}','{field}',2,'{{"value":"Original"}}','{{"value":"Reviewed"}}','clarity','synthetic');
        INSERT INTO extraction_evidence(evidence_id,field_record_id,paper_id,passage_id,page,quote)
        VALUES ('{ev}','{field}','{paper}','{passage}',1,'Synthetic evidence');
    """)
    return batch


def seed_audio(tools, paper, passage):
    job, audio, source = (uid() for _ in range(3))
    # Arbitrary binary payload verifies BYTEA without claiming playable speech.
    binary = bytes.fromhex("00017fff800a0d")
    digest = hashlib.sha256(binary).hexdigest()
    text_digest = hashlib.sha256(b"Synthetic evidence").hexdigest()
    tools.sql(f"""
        INSERT INTO jobs(job_id,paper_id,job_type,status) VALUES ('{job}','{paper}','audio','finished');
        INSERT INTO workflow_jobs(job_id,request_key,request_sha256,revision,cursor,attempts)
        VALUES ('{job}','test-audio','{"4" * 64}',2,'{{"complete":true}}',1);
        INSERT INTO audio_records(audio_id,paper_id,job_id,kind,source_kind,input_text,
        input_sha256,generation,transcript,segments,audio_data,media_type,audio_sha256,byte_count,completed_at)
        VALUES ('{audio}','{paper}','{job}','read_aloud','selection','Synthetic evidence',
        '{text_digest}','{{}}','Synthetic evidence','[{{"text":"Synthetic evidence","source_positions":[0]}}]',
        decode('{binary.hex()}','hex'),'audio/wav','{digest}',{len(binary)},now());
        INSERT INTO audio_sources(source_record_id,audio_id,paper_id,passage_id,position,page_number,
        source_id,start_offset,end_offset,text,passage_sha256)
        VALUES ('{source}','{audio}','{paper}','{passage}',0,1,'{paper}:p1',0,18,
        'Synthetic evidence','{text_digest}');
    """)
    return audio, binary.hex()


def test_populated_upgrade_downgrade_full_restore_and_fresh_schema(database, tmp_path):
    tools, new_db, owned = database
    source, source_url = new_db("fahemni_w5_source_")
    tools.database = source
    migrate(source_url, "upgrade", INITIAL)
    paper, passage, job = seed_initial(tools)
    initial = w4.snapshot(tools)
    migrate(source_url, "upgrade", MERGED)
    merged = w4.snapshot(tools)
    for table in ("passages", "jobs", "notes"):
        assert merged[table] == initial[table]
    assert tools.sql(f"SELECT filename FROM papers WHERE paper_id='{paper}'") == "synthetic.pdf"
    batch = seed_study_and_workflow(tools, paper, passage, job)
    before_fields = w4.snapshot(tools)
    migrate(source_url, "upgrade", FIELDS)
    assert tools.sql(f"SELECT fields IS NULL FROM batch_runs WHERE batch_id='{batch}'") == "t"
    after_fields = w4.snapshot(tools)
    for table, value in before_fields.items():
        if table not in {"alembic_version", "batch_runs"}:
            assert after_fields[table] == value
    # Downgrade only before any new field/audio data exists.
    migrate(source_url, "downgrade", MERGED)
    assert w4.snapshot(tools) == before_fields
    migrate(source_url, "upgrade", FIELDS)
    tools.sql(
        f"""UPDATE batch_runs SET fields='[{{"field_id":"dataset"}}]' WHERE batch_id='{batch}'"""
    )
    legacy = w4.snapshot(tools)
    legacy_schema = w5.schema_fingerprint(tools)
    migrate(source_url, "upgrade", "head")
    upgraded = w4.snapshot(tools)
    assert w5.schema_fingerprint(tools)["alembic_revision"] == HEAD
    # Accounts add an owner column to papers and collections.
    changed = {"alembic_version", "papers", "collections"}
    assert all(upgraded[key] == value for key, value in legacy.items() if key not in changed)
    migrate(source_url, "downgrade", FIELDS)
    assert w4.snapshot(tools) == legacy
    assert w5.schema_fingerprint(tools) == legacy_schema
    migrate(source_url, "upgrade", "head")
    audio, hex_bytes = seed_audio(tools, paper, passage)
    original = w4.snapshot(tools)
    schema = w5.schema_fingerprint(tools)
    migrate(source_url, "upgrade", "head")
    assert w4.snapshot(tools) == original

    fresh, fresh_url = new_db("fahemni_w5_fresh_")
    migrate(fresh_url, "upgrade", "head")
    assert w5.schema_fingerprint(tools, database=fresh) == schema

    archive = w5.backup(tools, tmp_path / "managed")
    target, _ = new_db("fahemni_w4_restore_", create=False)
    # This random name was never created before the test; cleanup also covers
    # partial creation on failure.
    owned.append(target)
    assert w5.restore_check(tools, archive, target)["status"] == "passed"
    assert w4.snapshot(tools, database=target) == original
    assert w4.snapshot(tools) == original
    assert w5.schema_fingerprint(tools, database=target) == schema
    assert (
        tools.sql(
            f"SELECT encode(audio_data,'hex') FROM audio_records WHERE audio_id='{audio}'",
            database=target,
        )
        == hex_bytes
    )
    assert tools.sql("SELECT value FROM extraction_fields", database=target) == "Reviewed"
    assert (
        tools.sql(
            "SELECT cursor->>'next_field' FROM workflow_jobs WHERE batch_id IS NOT NULL",
            database=target,
        )
        == "dataset"
    )
    with pytest.raises(RuntimeError):
        w5.restore_check(tools, archive, target)
    assert w4.snapshot(tools, database=target) == original
    # Restored constraints are effective, not just present in metadata.
    with pytest.raises(RuntimeError):
        tools.sql("UPDATE papers SET page_count=0", database=target)
    assert w4.snapshot(tools, database=target) == original
    assert w5.retention(archive.parent, days=30)["skipped_unverified"] == []
