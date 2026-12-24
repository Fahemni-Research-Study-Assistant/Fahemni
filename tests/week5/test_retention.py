from datetime import UTC, datetime, timedelta

import pytest

from scripts import week4_backup as w4
from scripts import week5_backup as w5

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)


def managed(root, *, day, index, database="fahemni", verified=True):
    """Synthetic metadata only; real pg_dump/restore tested separately."""
    created = NOW - timedelta(days=day)
    path = root / f"backup-{created.strftime('%Y%m%dT%H%M%SZ')}-{index:012x}"
    path.mkdir()
    (path / "database.dump").write_bytes(f"test archive {index}".encode())
    manifest = {
        "format_version": 1,
        "archive": "database.dump",
        "database": database,
        "archive_sha256": w4.file_sha256(path / "database.dump"),
        "tables": {"papers": {"count": 1, "rows_md5": "0" * 32}},
    }
    w5.write_new(path / "manifest.json", manifest)
    meta = {
        "format_version": 1,
        "database": database,
        "created_at_utc": created.isoformat(),
        "manifest_sha256": w4.file_sha256(path / "manifest.json"),
        "schema_sha256": "a" * 64,
        "alembic_revision": "test-revision",
    }
    w5.write_new(path / "week5.json", meta)
    if verified:
        target = f"fahemni_w4_restore_{index}"
        receipt = {
            "format_version": 1,
            "checked_at_utc": created.isoformat(),
            "target_database": target,
            "status": "passed",
            "archive_sha256": manifest["archive_sha256"],
        }
        w5.write_new(path / f"{target}.json", {**receipt, "tables": manifest["tables"]})
        w5.write_new(
            path / f"week5-{target}.json",
            {
                **receipt,
                "schema_sha256": meta["schema_sha256"],
                "alembic_revision": meta["alembic_revision"],
                "manifest_sha256": meta["manifest_sha256"],
            },
        )
    return path


def test_dry_run_and_explicit_apply_keep_two_newest_verified(tmp_path):
    old = managed(tmp_path, day=40, index=1)
    middle = managed(tmp_path, day=35, index=2)
    latest = managed(tmp_path, day=31, index=3)
    pending = managed(tmp_path, day=60, index=4, verified=False)
    other = managed(tmp_path, day=60, index=5, database="other")
    unmanaged = tmp_path / "unrelated"
    unmanaged.mkdir()
    result = w5.retention(tmp_path, days=30, now=NOW)
    assert result["eligible"] == [old.name]
    assert result["deleted"] == []
    assert all(p.exists() for p in (old, middle, latest, pending, other, unmanaged))
    result = w5.retention(tmp_path, days=30, now=NOW, apply=True)
    assert result["deleted"] == [old.name]
    assert not old.exists()
    assert all(p.exists() for p in (middle, latest, pending, other, unmanaged))


@pytest.mark.parametrize("problem", ["archive", "metadata", "extra", "receipt", "orphan", "future"])
def test_unsafe_or_incomplete_backup_never_deleted(tmp_path, problem):
    old = managed(tmp_path, day=-1 if problem == "future" else 90, index=1)
    managed(tmp_path, day=10, index=2)
    managed(tmp_path, day=11, index=3)
    if problem == "archive":
        (old / "database.dump").write_bytes(b"corrupt")
    elif problem == "metadata":
        (old / "manifest.json").write_text("{}")
    elif problem == "extra":
        (old / "unrelated.txt").write_text("keep")
    elif problem == "receipt":
        (old / "week5-fahemni_w4_restore_1.json").write_text("{}")
    elif problem == "orphan":
        (old / "week5-fahemni_w4_restore_1.json").unlink()
    result = w5.retention(tmp_path, days=30, now=NOW, apply=True)
    assert old.name in result["skipped_unverified"]
    assert result["deleted"] == []
    assert old.exists()


def test_recent_backup_not_deleted_even_with_minimum_satisfied(tmp_path):
    for i in range(1, 5):
        managed(tmp_path, day=i, index=i)
    assert w5.retention(tmp_path, days=30, now=NOW)["eligible"] == []


@pytest.mark.parametrize("days, keep", [(0, 2), (-1, 2), (30, 1)])
def test_retention_rejects_unsafe_policy(tmp_path, days, keep):
    with pytest.raises(ValueError, match="at least"):
        w5.retention(tmp_path, days=days, keep=keep, apply=True)


def test_symlink_directory_ignored(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "backup-20260101T000000Z-000000000000"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable.")
    assert link.name in w5.retention(tmp_path, days=30, now=NOW, apply=True)["skipped_unverified"]
    assert real.exists()


def test_corrupt_archive_rejected_without_database_commands(tmp_path):
    path = managed(tmp_path, day=1, index=1)
    (path / "database.dump").write_bytes(b"corrupt")

    class NoDatabaseCalls:
        def __getattr__(self, name):
            raise AssertionError(f"Unexpected database access: {name}")

    with pytest.raises(ValueError, match="validation"):
        w5.restore_check(NoDatabaseCalls(), path, "fahemni_w4_restore_new")


def test_restore_rejects_live_target_before_database_calls(tmp_path):
    path = managed(tmp_path, day=1, index=1)

    class NoDatabaseCalls:
        def __getattr__(self, name):
            raise AssertionError(f"Unexpected database access: {name}")

    with pytest.raises(ValueError, match="isolated"):
        w5.restore_check(NoDatabaseCalls(), path, "fahemni")


def test_backup_changes_do_not_create_week5_marker(tmp_path, monkeypatch):
    class Tool:
        database = "fahemni"

    fingerprints = iter(
        [
            {"schema_sha256": "a" * 64, "alembic_revision": "before"},
            {"schema_sha256": "b" * 64, "alembic_revision": "after"},
        ]
    )
    monkeypatch.setattr(w5, "schema_fingerprint", lambda *_args, **_kw: next(fingerprints))

    def fake_backup(_tools, path):
        path.mkdir()
        return {"tables": {"papers": {"count": 1}}}

    monkeypatch.setattr(w4, "backup", fake_backup)
    with pytest.raises(RuntimeError, match="changed"):
        w5.backup(Tool(), tmp_path, now=NOW)
    folders = list(tmp_path.iterdir())
    assert len(folders) == 1
    assert not (folders[0] / "week5.json").exists()


def test_schema_mismatch_does_not_create_success_receipt(tmp_path, monkeypatch):
    folder = managed(tmp_path, day=1, index=1, verified=False)
    target = "fahemni_w4_restore_mismatch"
    monkeypatch.setattr(w4, "restore_check", lambda *_: {"status": "passed"})
    monkeypatch.setattr(
        w5,
        "schema_fingerprint",
        lambda *_args, **_kw: {"schema_sha256": "b" * 64, "alembic_revision": "test-revision"},
    )
    with pytest.raises(RuntimeError, match="schema"):
        w5.restore_check(object(), folder, target)
    assert not (folder / f"week5-{target}.json").exists()
    assert w5.retention(tmp_path, days=30, now=NOW)["skipped_unverified"] == [folder.name]
