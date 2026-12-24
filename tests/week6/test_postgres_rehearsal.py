"""Actual backup, migration and rollback rehearsals on disposable databases."""
import hashlib
import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import make_url

from scripts import week4_backup as w4
from scripts import week5_backup as w5
from scripts import week6_release as release
from scripts import week6_retention as retention

LEGACY = "e3140a190002"
HEAD = "a4190c190004"


@pytest.fixture
def server(tmp_path):
    native = os.environ.get("PG_BIN_DIR")
    container = os.environ.get("WEEK6_POSTGRES_CONTAINER")
    if not native and not container:
        if os.environ.get("WEEK6_REQUIRE_POSTGRES") == "1":
            pytest.fail("PostgreSQL integration configuration is required.")
        pytest.skip("Set PG_BIN_DIR or WEEK6_POSTGRES_CONTAINER for real PostgreSQL.")
    url = make_url(os.environ["DATABASE_URL"])
    tools = w4.Tools(native=bool(native), bin_dir=native, container=container,
                     database=url.database, user=url.username)
    owned = []
    try:
        yield tools, url, owned
    finally:
        for report_path in tmp_path.rglob("rehearsal.json"):
            report = json.loads(report_path.read_text())
            owned.extend(report["scratch_databases"].values())
        # This fixture owns only the random names it created or the command reserved.
        for name in reversed(owned):
            assert name != url.database
            assert name.startswith(("fahemni_w4_restore_", "fahemni_w6_fresh_"))
            tools.run("dropdb", ["--maintenance-db=postgres", "--if-exists", name])


def seed(tools, revision):
    paper, passage, note, job, collection, batch = [str(uuid4()) for _ in range(6)]
    tools.sql(f"""
        INSERT INTO papers(paper_id,filename,page_count)
        VALUES ('{paper}','synthetic.pdf',1);
        INSERT INTO passages(passage_id,paper_id,passage_number,page_number,source_id,text)
        VALUES ('{passage}','{paper}',1,1,'{paper}:p1','Synthetic evidence');
        INSERT INTO notes(note_id,paper_id,passage_id,page_number,text)
        VALUES ('{note}','{paper}','{passage}',1,'Synthetic note');
        INSERT INTO jobs(job_id,paper_id,job_type,status)
        VALUES ('{job}','{paper}','extraction','queued');
        INSERT INTO collections(collection_id,name) VALUES ('{collection}','Synthetic collection');
        INSERT INTO collection_papers(collection_id,paper_id) VALUES ('{collection}','{paper}');
        INSERT INTO batch_runs(batch_id,collection_id,request_key,request_sha256)
        VALUES ('{batch}','{collection}','test-batch','{"1" * 64}');
        INSERT INTO workflow_jobs(job_id,batch_id,collection_id,request_key,request_sha256,
        revision,cursor,attempts) VALUES
        ('{job}','{batch}','{collection}','test-job','{"2" * 64}',1,'{{"next_field":"dataset"}}',1);
    """)
    if revision == HEAD:
        audio_job, audio, source = (str(uuid4()) for _ in range(3))
        audio_data = bytes.fromhex("00017fff800a0d")
        digest = hashlib.sha256(audio_data).hexdigest()
        input_digest = hashlib.sha256(b"Synthetic evidence").hexdigest()
        tools.sql(f"""
            UPDATE batch_runs SET fields='[{{"field_id":"dataset"}}]' WHERE batch_id='{batch}';
            INSERT INTO jobs(job_id,paper_id,job_type,status) VALUES
            ('{audio_job}','{paper}','audio','finished');
            INSERT INTO workflow_jobs(job_id,request_key,request_sha256,revision,cursor,attempts)
            VALUES ('{audio_job}','test-audio','{"3" * 64}',2,'{{"complete":true}}',1);
            INSERT INTO audio_records(audio_id,paper_id,job_id,kind,source_kind,input_text,
            input_sha256,generation,transcript,segments,audio_data,media_type,
            audio_sha256,byte_count,completed_at)
            VALUES ('{audio}','{paper}','{audio_job}','read_aloud','selection','Synthetic evidence',
            '{input_digest}','{{}}','Synthetic evidence',
            '[{{"text":"Synthetic evidence","source_positions":[0]}}]',
            decode('{audio_data.hex()}','hex'),'audio/wav','{digest}',{len(audio_data)},now());
            INSERT INTO audio_sources(source_record_id,audio_id,paper_id,passage_id,position,
            page_number,source_id,start_offset,end_offset,text,passage_sha256)
            VALUES ('{source}','{audio}','{paper}','{passage}',0,1,'{paper}:p1',0,18,
            'Synthetic evidence','{input_digest}');
        """)


def prepare(server, tmp_path, revision):
    tools, url, owned = server
    name = "fahemni_w6_fresh_" + uuid4().hex[:12]
    tools.run("createdb", ["--maintenance-db=postgres", "--template=template0", name])
    owned.append(name)
    release.migrate(url, name, "upgrade", revision)
    tools.database = name
    seed(tools, revision)
    original = w4.snapshot(tools)
    archive = w5.backup(tools, tmp_path / "source")
    return archive, original


@pytest.mark.parametrize("revision", [LEGACY, HEAD], ids=["populated-legacy", "populated-head"])
def test_release_upgrade_backup_and_rollback(server, tmp_path, revision):
    tools, url, _ = server
    source, original = prepare(server, tmp_path, revision)
    before_files = {p.name: w4.file_sha256(p) for p in source.iterdir()}
    output = tmp_path / "rehearsal"
    report = release.rehearse(tools, url, source, output, HEAD)
    assert report["status"] == report["rollback_status"] == "passed"
    assert len(report["steps"]) == 8
    assert report["source_revision"] == revision
    assert report["preserved_application_tables"] > 0
    assert w4.snapshot(tools) == original
    assert {p.name: w4.file_sha256(p) for p in source.iterdir()} == before_files
    aliases = report["scratch_databases"]
    assert w4.snapshot(tools, database=aliases["rollback"]) == original
    assert w4.snapshot(tools, database=aliases["upgrade"]) == w4.snapshot(
        tools, database=aliases["candidate_restore"]
    )
    assert w5.schema_fingerprint(tools, database=aliases["rollback"])["alembic_revision"] == revision
    plan = retention.make_plan(output / "baseline", days=30, keep=2, protected=[source.name])
    assert not retention.eligible(plan)
    assert plan["inventory"][0]["state"] == "protected"
    if revision == LEGACY:
        assert "CREATE TABLE audio_records" in (output / "upgrade-review.sql").read_text()
        assert "DROP TABLE audio_records" in (
            output / "downgrade-review-DO-NOT-EXECUTE.sql"
        ).read_text()
        assert tools.sql("SELECT fields IS NULL FROM batch_runs", database=aliases["upgrade"]) == "t"
    else:
        assert "No schema revision change" in (output / "upgrade-review.sql").read_text()
        assert tools.sql("SELECT encode(audio_data,'hex') FROM audio_records",
                         database=aliases["candidate_restore"]) == "00017fff800a0d"


@pytest.mark.parametrize("failure", ["migration-error", "silent-data-loss"])
def test_failed_upgrade_still_recovers_original(server, tmp_path, monkeypatch, failure):
    tools, url, _ = server
    source, original = prepare(server, tmp_path, LEGACY)
    original_migrate = release.migrate

    def break_candidate(url, target, action, revision, *, sql_file=None):
        if sql_file is None:
            # Simulate a failed candidate migration after a write on the isolated clone.
            tools.sql("DELETE FROM notes", database=target)
            if failure == "migration-error":
                raise RuntimeError("Synthetic candidate error.")
        original_migrate(url, target, action, revision, sql_file=sql_file)

    monkeypatch.setattr(release, "migrate", break_candidate)
    output = tmp_path / "broken"
    with pytest.raises(RuntimeError, match="blocked"):
        release.rehearse(tools, url, source, output, HEAD)
    report = json.loads((output / "rehearsal.json").read_text())
    assert report["status"] == "failed" and report["rollback_status"] == "passed"
    assert report["steps"]["upgrade-preserves-records"] == "failed"
    assert w4.snapshot(tools, database=report["scratch_databases"]["rollback"]) == original
    assert w4.snapshot(tools) == original
