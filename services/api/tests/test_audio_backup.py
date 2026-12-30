"""Real dump/restore acceptance and guards against restoring over live data."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import make_url

_ROOT = Path(__file__).resolve().parents[3]
_SPEC = importlib.util.spec_from_file_location("week4_backup", _ROOT / "scripts/week4_backup.py")
backup = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(backup)


class NoDatabaseCalls:
    database = "fahemni"

    def run(self, *args, **kwargs):
        raise AssertionError("Guard must fail before running any database command.")


@pytest.mark.parametrize(
    "target", ["fahemni", "postgres", "fahemni_w4_restore_", "x;DROP DATABASE x"]
)
def test_restore_rejects_live_or_invalid_targets(tmp_path, target):
    with pytest.raises(ValueError):
        backup.restore_check(NoDatabaseCalls(), tmp_path, target)


def test_corrupt_backup_is_rejected_before_database_creation(tmp_path):
    (tmp_path / "database.dump").write_bytes(b"corrupt")
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "format_version": 1,
                "archive": "database.dump",
                "archive_sha256": "0" * 64,
            }
        )
    )
    with pytest.raises(ValueError, match="checksum"):
        backup.restore_check(NoDatabaseCalls(), tmp_path, "fahemni_w4_restore_corrupt")


def test_backup_refuses_to_overwrite_existing_directory(tmp_path):
    with pytest.raises(FileExistsError):
        backup.backup(NoDatabaseCalls(), tmp_path)


def test_real_backup_and_restore_in_isolated_database(tmp_path):
    bin_dir = os.environ.get("PG_BIN_DIR")
    container = os.environ.get("WEEK4_POSTGRES_CONTAINER")
    if not bin_dir and not container:
        pytest.skip("Set PG_BIN_DIR or WEEK4_POSTGRES_CONTAINER for real PostgreSQL restore test.")
    root = Path(__file__).resolve().parents[3]
    suffix = uuid4().hex[:12]
    source_name = "fahemni_w4_source_" + suffix
    target_name = "fahemni_w4_restore_" + suffix
    url = make_url(os.environ["DATABASE_URL"])
    tools = backup.Tools(
        native=bool(bin_dir),
        bin_dir=bin_dir,
        database=source_name,
        user=url.username or "fahemni",
        container=container,
    )
    tools.database = source_name  # The native URL initially names the runner's test database.
    tools.run("createdb", ["--maintenance-db=postgres", "--template=template0", source_name])
    env = dict(
        os.environ, DATABASE_URL=url.set(database=source_name).render_as_string(hide_password=False)
    )
    env["PYTHONPATH"] = str(root / "services/api") + os.pathsep + str(root)
    try:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "f3140b190003"],
            cwd=root / "services/api",
            env=env,
            check=True,
        )
        legacy_paper, legacy_note = str(uuid4()), str(uuid4())
        tools.sql(
            "INSERT INTO papers(paper_id,filename,page_count) VALUES "
            f"('{legacy_paper}','week3-migration-synthetic.pdf',1); "
            "INSERT INTO notes(note_id,paper_id,text) VALUES "
            f"('{legacy_note}','{legacy_paper}','Existing Week 2 note retained');"
        )
        old_snapshot = backup.snapshot(tools)
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=root / "services/api",
            env=env,
            check=True,
        )
        new_snapshot = backup.snapshot(tools)
        # Accounts add an owner column to papers and collections, so only their number stays equal.
        changed = {"alembic_version", "papers", "collections"}
        assert all(
            new_snapshot[name] == value
            for name, value in old_snapshot.items()
            if name not in changed
        )
        assert all(
            new_snapshot[name]["count"] == old_snapshot[name]["count"]
            for name in ("papers", "collections")
        )
        # Rehearse downgrade/upgrade only in this isolated synthetic database,
        # before creating audio. Existing Week 1-3 records must remain identical.
        subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", "f3140b190003"],
            cwd=root / "services/api",
            env=env,
            check=True,
        )
        assert backup.snapshot(tools) == old_snapshot
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=root / "services/api",
            env=env,
            check=True,
        )
        state = tmp_path / "state.json"
        command = [sys.executable, str(root / "scripts/check_week4_persistence.py"), "--local-app"]
        for action in ("seed", "verify", "resume"):
            subprocess.run([*command, action, "--state", str(state)], cwd=root, env=env, check=True)
        manifest = backup.backup(tools, tmp_path / "backup")
        assert manifest["tables"]["audio_records"]["count"] == 2
        assert manifest["tables"]["audio_sources"]["count"] == 2
        before_source = backup.snapshot(tools)
        receipt = backup.restore_check(tools, tmp_path / "backup", target_name)
        assert receipt["status"] == "passed"
        assert backup.snapshot(tools) == before_source
        # A second restore to an existing target must fail, preserving that target.
        with pytest.raises(RuntimeError):
            backup.restore_check(tools, tmp_path / "backup", target_name)
        assert backup.snapshot(tools, database=target_name) == manifest["tables"]
    finally:
        # Only the randomized synthetic databases owned by this test are removed.
        tools.run("dropdb", ["--maintenance-db=postgres", "--if-exists", target_name])
        tools.run("dropdb", ["--maintenance-db=postgres", "--if-exists", source_name])
