"""Managed PostgreSQL backup/restore verification and opt-in file retention.

Reuses the binary-safe Week 4 implementation. Run as python -m scripts.week5_backup.
Only run maintenance as a single operator with API/worker writers paused.
"""

import argparse
import hashlib
import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from scripts import week4_backup as w4

NAME = re.compile(r"backup-\d{8}T\d{6}Z-[a-f0-9]{12}")
TARGET = re.compile(r"fahemni_w4_restore_[a-z0-9_]{1,36}")
HASH = re.compile(r"[a-f0-9]{64}")
# Stable across database names on the same server version; only public application
# tables/columns, constraints and indexes, not cluster roles, permissions or views.
SCHEMA_QUERIES = (
    """SELECT coalesce(jsonb_agg(r ORDER BY table_name, ordinal_position),'[]'::jsonb)
       FROM (SELECT table_name, row_number() OVER (PARTITION BY table_name
       ORDER BY ordinal_position) AS ordinal_position, column_name, data_type, udt_name,
       is_nullable, column_default, character_maximum_length, numeric_precision,
       numeric_scale, datetime_precision, is_identity, identity_generation,
       is_generated, generation_expression, collation_name
       FROM information_schema.columns WHERE table_schema='public') r""",
    """SELECT coalesce(jsonb_agg(r ORDER BY tablename, constraint_name),'[]'::jsonb)
       FROM (SELECT cls.relname tablename, con.conname constraint_name,
       pg_get_constraintdef(con.oid) definition, con.convalidated validated,
       con.condeferrable deferrable, con.condeferred deferred
       FROM pg_constraint con JOIN pg_class cls ON cls.oid=con.conrelid
       JOIN pg_namespace ns ON ns.oid=cls.relnamespace WHERE ns.nspname='public') r""",
    """SELECT coalesce(jsonb_agg(r ORDER BY tablename, indexname),'[]'::jsonb)
       FROM (SELECT tablename, indexname, indexdef FROM pg_indexes
       WHERE schemaname='public') r""",
)


def write_new(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def read_json(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or unsafe metadata file.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("Unexpected metadata.")
    return data


def utc_datetime(value):
    date = datetime.fromisoformat(value)
    if date.tzinfo is None or date.utcoffset() != timedelta(0):
        raise ValueError("Expected UTC timestamp.")
    return date


def schema_fingerprint(tools, *, database=None):
    elements = []
    for query in SCHEMA_QUERIES:
        output = tools.sql("SET search_path=public,pg_catalog; " + query, database=database)
        elements.append(json.loads(output.splitlines()[-1]))
    raw = json.dumps(elements, sort_keys=True, separators=(",", ":")).encode()
    version = tools.sql(
        "SELECT version_num FROM public.alembic_version ORDER BY version_num", database=database
    )
    if not version or len(version.splitlines()) != 1:
        raise ValueError("Expected one applied Alembic revision.")
    return {"schema_sha256": hashlib.sha256(raw).hexdigest(), "alembic_revision": version}


def backup(tools, root, *, now=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Unsafe backup root.")
    now = now or datetime.now(UTC)
    name = f"backup-{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:12]}"
    destination = root / name
    before = schema_fingerprint(tools)
    manifest = w4.backup(tools, destination)
    after = schema_fingerprint(tools)
    if before != after or manifest["tables"] != w4.snapshot(tools):
        raise RuntimeError("Schema or rows changed around backup; no Week 5 verification marker.")
    write_new(
        destination / "week5.json",
        {
            "format_version": 1,
            "created_at_utc": now.isoformat(),
            "database": tools.database,
            "manifest_sha256": w4.file_sha256(destination / "manifest.json"),
            **after,
        },
    )
    print(f"WEEK 5 BACKUP PASS: {destination}; revision {after['alembic_revision']}")
    return destination


def validated_backup(source):
    source = Path(source)
    if not NAME.fullmatch(source.name) or source.is_symlink() or not source.is_dir():
        raise ValueError("Not a managed Week 5 backup directory.")
    meta = read_json(source / "week5.json")
    manifest = read_json(source / "manifest.json")
    dump = source / "database.dump"
    if (
        meta.get("format_version") != 1
        or manifest.get("format_version") != 1
        or manifest.get("archive") != "database.dump"
        or not isinstance(meta.get("database"), str)
        or meta["database"] != manifest.get("database")
        or not HASH.fullmatch(meta.get("schema_sha256", ""))
        or not isinstance(meta.get("alembic_revision"), str)
        or not meta["alembic_revision"]
        or meta.get("manifest_sha256") != w4.file_sha256(source / "manifest.json")
        or dump.is_symlink()
        or not dump.is_file()
        or manifest.get("archive_sha256") != w4.file_sha256(dump)
        or not isinstance(manifest.get("tables"), dict)
        or not manifest["tables"]
    ):
        raise ValueError("Backup metadata or archive validation failed.")
    created = utc_datetime(meta["created_at_utc"])
    if not source.name.startswith("backup-" + created.strftime("%Y%m%dT%H%M%SZ") + "-"):
        raise ValueError("Backup name and timestamp disagree.")
    return meta, manifest, created


def restore_check(tools, source, target):
    source = Path(source)
    meta, manifest, _ = validated_backup(source)
    if target == meta["database"] or not TARGET.fullmatch(target):
        raise ValueError("Restore must use a fresh isolated Week 4 restore-test database alias.")
    receipt = w4.restore_check(tools, source, target)
    actual = schema_fingerprint(tools, database=target)
    expected = {key: meta[key] for key in ("schema_sha256", "alembic_revision")}
    if actual != expected:
        raise RuntimeError("Restore schema or Alembic revision differs; not verified.")
    write_new(
        source / f"week5-{target}.json",
        {
            "format_version": 1,
            "checked_at_utc": datetime.now(UTC).isoformat(),
            "target_database": target,
            "manifest_sha256": meta["manifest_sha256"],
            "archive_sha256": manifest["archive_sha256"],
            "status": receipt["status"],
            **actual,
        },
    )
    print("WEEK 5 RESTORE PASS: rows, schema, constraints, indexes and revision match.")
    return receipt


def has_valid_receipt(source, meta, manifest, created):
    """Only a paired successful Week 4 + Week 5 restore qualifies for retention."""
    try:
        names = {p.name for p in source.iterdir()}
        allowed = {"database.dump", "manifest.json", "week5.json"}
        success = False
        for name in sorted(names):
            if not name.startswith("week5-fahemni_w4_restore_") or not name.endswith(".json"):
                continue
            target = name[len("week5-") : -len(".json")]
            if not TARGET.fullmatch(target) or target == meta["database"]:
                return False
            old_name = target + ".json"
            old = read_json(source / old_name)
            new = read_json(source / name)
            if (
                new.get("format_version") != 1
                or old.get("format_version") != 1
                or new.get("status") != "passed"
                or old.get("status") != "passed"
                or new.get("target_database") != target
                or old.get("target_database") != target
                or new.get("manifest_sha256") != meta["manifest_sha256"]
                or new.get("archive_sha256") != manifest["archive_sha256"]
                or old.get("archive_sha256") != manifest["archive_sha256"]
                or old.get("tables") != manifest["tables"]
                or new.get("schema_sha256") != meta["schema_sha256"]
                or new.get("alembic_revision") != meta["alembic_revision"]
                or utc_datetime(new["checked_at_utc"]) < created
                or utc_datetime(old["checked_at_utc"]) < created
            ):
                return False
            allowed.update((old_name, name))
            success = True
        # Unknown files, directories, orphan receipts, symlinks: never delete.
        return success and names == allowed
    except (OSError, ValueError, KeyError, TypeError):
        return False


def retention(root, *, days, keep=2, apply=False, now=None):
    """Default dry run; retain newest verified backups per source database.

    No database deletion, no recursion into unmanaged directories, no arbitrary
    filesystem paths in metadata. Run offline from any other backup operations.
    """
    if type(days) is not int or days < 1 or type(keep) is not int or keep < 2:
        raise ValueError("Retention requires at least one day and two verified backups kept.")
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("A real managed backup root is required.")
    now = now or datetime.now(UTC)
    verified = {}
    skipped = []
    for source in sorted(root.iterdir()):
        if not NAME.fullmatch(source.name):
            continue
        try:
            meta, manifest, created = validated_backup(source)
            if created > now or not has_valid_receipt(source, meta, manifest, created):
                raise ValueError("Not restore-verified.")
            verified.setdefault(meta["database"], []).append((created, source))
        except (OSError, ValueError, KeyError, TypeError):
            skipped.append(source.name)
    eligible = []
    cutoff = now - timedelta(days=days)
    for entries in verified.values():
        newest = sorted(entries, reverse=True)
        eligible.extend(path for date, path in newest[keep:] if date < cutoff)
    deleted = []
    for path in sorted(eligible):
        if apply:
            # Revalidate immediately before deletion (single-operator maintenance required).
            meta, manifest, created = validated_backup(path)
            if created >= cutoff or not has_valid_receipt(path, meta, manifest, created):
                raise ValueError("Backup changed after retention scan; aborting.")
            shutil.rmtree(path)
            deleted.append(path.name)
    result = {
        "mode": "apply" if apply else "dry-run",
        "eligible": sorted(path.name for path in eligible),
        "deleted": deleted,
        "skipped_unverified": skipped,
    }
    print(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--bin-dir")
    parser.add_argument("--container")
    parser.add_argument("--database", default="fahemni")
    parser.add_argument("--user", default="fahemni")
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("backup")
    create.add_argument("--root", type=Path, required=True)
    restore = sub.add_parser("restore-check")
    restore.add_argument("--input", type=Path, required=True)
    restore.add_argument("--target", required=True)
    prune = sub.add_parser("retention")
    prune.add_argument("--root", type=Path, required=True)
    prune.add_argument("--days", type=int, required=True)
    prune.add_argument("--keep", type=int, default=2)
    prune.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "retention":
            retention(args.root, days=args.days, keep=args.keep, apply=args.apply)
            return
        tools = w4.Tools(
            native=args.native,
            bin_dir=args.bin_dir,
            database=args.database,
            user=args.user,
            container=args.container,
        )
        if args.action == "backup":
            backup(tools, args.root)
        else:
            restore_check(tools, args.input, args.target)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(1, f"WEEK 5 FAILED: {exc}\n")


if __name__ == "__main__":
    main()
