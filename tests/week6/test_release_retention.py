"""Approval-bound retention tests; no real application backups are deleted."""
import json
from datetime import UTC, datetime, timedelta

import pytest

from scripts import week4_backup as w4
from scripts import week5_backup as w5
from scripts import week6_retention as retention

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)


def managed(root, *, day, index, database="synthetic", verified=True):
    created = NOW - timedelta(days=day)
    path = root / f"backup-{created.strftime('%Y%m%dT%H%M%SZ')}-{index:012x}"
    path.mkdir()
    (path / "database.dump").write_bytes(f"synthetic archive {index}".encode())
    manifest = {
        "format_version": 1, "archive": "database.dump", "database": database,
        "archive_sha256": w4.file_sha256(path / "database.dump"),
        "tables": {"papers": {"count": 1, "rows_md5": "0" * 32}},
    }
    w5.write_new(path / "manifest.json", manifest)
    meta = {
        "format_version": 1, "database": database, "created_at_utc": created.isoformat(),
        "manifest_sha256": w4.file_sha256(path / "manifest.json"),
        "schema_sha256": "a" * 64, "alembic_revision": "synthetic",
    }
    w5.write_new(path / "week5.json", meta)
    if verified:
        target = f"fahemni_w4_restore_{index}"
        receipt = {
            "format_version": 1, "checked_at_utc": created.isoformat(),
            "target_database": target, "status": "passed",
            "archive_sha256": manifest["archive_sha256"],
        }
        w5.write_new(path / f"{target}.json", {**receipt, "tables": manifest["tables"]})
        w5.write_new(path / f"week5-{target}.json", {
            **receipt, **{key: meta[key] for key in (
                "schema_sha256", "alembic_revision", "manifest_sha256"
            )},
        })
    return path


@pytest.fixture
def inventory(tmp_path):
    root = tmp_path / "managed"
    root.mkdir()
    protected = managed(root, day=100, index=1)
    expired = managed(root, day=90, index=2)
    expired2 = managed(root, day=80, index=3)
    newer = managed(root, day=5, index=4)
    newest = managed(root, day=3, index=5)
    recent = managed(root, day=6, index=6)
    return root, protected, expired, expired2, newer, newest, recent


def write_plan(tmp_path, inventory):
    root, protected, *_ = inventory
    path = tmp_path / "plan.json"
    plan = retention.write_plan(root, path, days=30, keep=2,
                                protected=[protected.name], as_of=NOW)
    return path, plan


def test_review_and_apply_keeps_pinned_and_newest(inventory, tmp_path):
    root, protected, expired, expired2, newer, newest, recent = inventory
    unmanaged = root / "unrelated"
    unmanaged.mkdir()
    path, plan = write_plan(tmp_path, inventory)
    assert set(retention.eligible(plan)) == {expired.name, expired2.name}
    assert all(x.exists() for x in inventory)
    result = retention.apply_plan(
        root, path, confirm_sha256=w4.file_sha256(path), now=NOW
    )
    assert set(result["deleted"]) == {expired.name, expired2.name}
    assert not expired.exists() and not expired2.exists()
    assert all(x.exists() for x in (protected, newer, newest, recent, unmanaged))


@pytest.mark.parametrize("change", ["new-backup", "archive", "receipt", "protected", "extra"])
def test_stale_plan_cannot_delete(inventory, tmp_path, change):
    root, protected, expired, expired2, *_ = inventory
    path, _ = write_plan(tmp_path, inventory)
    digest = w4.file_sha256(path)
    if change == "new-backup":
        managed(root, day=1, index=10)
    elif change == "archive":
        (expired / "database.dump").write_bytes(b"changed")
    elif change == "receipt":
        (expired / "week5-fahemni_w4_restore_2.json").write_text("{}")
    elif change == "protected":
        (protected / "database.dump").write_bytes(b"changed")
    else:
        (expired / "unmanaged.txt").write_text("keep")
    with pytest.raises(ValueError):
        retention.apply_plan(root, path, confirm_sha256=digest, now=NOW)
    assert expired.exists() and expired2.exists() and protected.exists()


@pytest.mark.parametrize("case", ["unverified", "future", "future-receipt", "orphan"])
def test_unsafe_old_backup_ineligible(inventory, case):
    root, protected, *_ = inventory
    bad = managed(root, day=-1 if case == "future" else 120, index=10,
                  verified=case != "unverified")
    if case == "future-receipt":
        p = bad / "week5-fahemni_w4_restore_10.json"
        data = json.loads(p.read_text())
        data["checked_at_utc"] = (NOW + timedelta(days=1)).isoformat()
        p.write_text(json.dumps(data))
    if case == "orphan":
        (bad / "fahemni_w4_restore_10.json").unlink()
    plan = retention.make_plan(root, days=30, keep=2, protected=[protected.name], as_of=NOW)
    assert {"name": bad.name, "state": "unverified"} in plan["inventory"]


def test_invalid_checksum_expired_and_root_mismatch(inventory, tmp_path):
    root, _, expired, *_ = inventory
    path, _ = write_plan(tmp_path, inventory)
    digest = w4.file_sha256(path)
    with pytest.raises(ValueError, match="checksum"):
        retention.apply_plan(root, path, confirm_sha256="0" * 64, now=NOW)
    with pytest.raises(ValueError, match="expired"):
        retention.apply_plan(root, path, confirm_sha256=digest, now=NOW + timedelta(days=2))
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(ValueError):
        retention.apply_plan(other, path, confirm_sha256=digest, now=NOW)
    assert expired.exists()


@pytest.mark.parametrize("days, keep, pins", [(0, 2, True), (30, 1, True), (30, 2, False)])
def test_invalid_policy_refused(inventory, days, keep, pins):
    root, protected, *_ = inventory
    with pytest.raises(ValueError):
        retention.make_plan(root, days=days, keep=keep,
                            protected=[protected.name] if pins else [], as_of=NOW)


def test_mixed_source_and_wrong_pin_refused(inventory):
    root, protected, *_ = inventory
    with pytest.raises(ValueError, match="Protected"):
        retention.make_plan(root, days=30, keep=2,
                            protected=["backup-20260101T000000Z-000000000000"], as_of=NOW)
    managed(root, day=10, index=10, database="different")
    with pytest.raises(ValueError, match="exactly one"):
        retention.make_plan(root, days=30, keep=2, protected=[protected.name], as_of=NOW)


def test_link_refused(inventory, tmp_path):
    root, protected, *_ = inventory
    external = tmp_path / "external"
    external.mkdir()
    alias = root / "backup-20260101T000000Z-000000000000"
    try:
        alias.symlink_to(external, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable.")
    plan = retention.make_plan(root, days=30, keep=2, protected=[protected.name], as_of=NOW)
    assert {"name": alias.name, "state": "unverified"} in plan["inventory"]
    assert external.exists()


def test_private_artifact_destination_refuses_repo_source():
    with pytest.raises(ValueError, match="outside the repository"):
        retention.private_destination(retention.REPO_ROOT / "docs" / "plan.json")
    assert retention.private_destination(retention.REPO_ROOT / "tmp" / "plan.json")
