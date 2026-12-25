"""Review and apply an explicit retention plan for Week 5 managed backups only."""
import argparse
import hashlib
import hmac
import json
import shutil
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts import week4_backup as w4
from scripts import week5_backup as w5

PLAN_LIFETIME = timedelta(hours=24)
REPO_ROOT = Path(__file__).resolve().parents[1]


def is_junction(path):
    """Detect Windows junctions on Python 3.11 as well as 3.12+."""
    path = Path(path)
    native = getattr(path, "is_junction", None)
    if native is not None:
        return native()
    # Python 3.11 exposes Windows junction metadata through lstat().
    # The Windows mount-point reparse tag is not exported by stat on all OSes.
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return getattr(info, "st_reparse_tag", 0) == getattr(
        stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003
    )


def safe_directory(path):
    """Refuse symlinks/junctions in the directory or any ancestor."""
    path = Path(path).absolute()
    if path != path.resolve() or any(
        p.is_symlink() or is_junction(p) for p in (path, *path.parents)
    ) or not path.is_dir():
        raise ValueError("Expected a real directory without links or junctions.")
    return path


def private_destination(path):
    """Do not create database artifacts in tracked repository paths."""
    path = Path(path).absolute()
    if path.is_relative_to(REPO_ROOT) and not path.is_relative_to(REPO_ROOT / "tmp"):
        raise ValueError("Choose an output outside the repository or under ignored tmp/.")
    return path


def inspect_backup(path, as_of):
    """Return a validated inventory entry, or a conservative skip."""
    entry = {"name": path.name, "state": "unverified"}
    try:
        safe_directory(path)
        meta, manifest, created = w5.validated_backup(path)
        if created > as_of or not w5.has_valid_receipt(path, meta, manifest, created):
            return entry
        digests = {}
        for file in sorted(path.iterdir()):
            if file.is_symlink() or is_junction(file) or not file.is_file():
                return entry
            if file.name.endswith(".json"):
                data = w5.read_json(file)
                if "checked_at_utc" in data and w5.utc_datetime(data["checked_at_utc"]) > as_of:
                    return entry
                digests[file.name] = w4.file_sha256(file)
        # Archive content already checked by validated_backup.
        digests["database.dump"] = manifest["archive_sha256"]
        stamp = hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
        return {
            "name": path.name,
            "state": "verified",
            "database": meta["database"],
            "created_at_utc": created.isoformat(),
            "inventory_sha256": stamp,
        }
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return entry


def make_plan(root, *, days, keep, protected, as_of=None):
    """No deletion; pin at least one restore-verified rollback backup."""
    root = safe_directory(root)
    if type(days) is not int or days < 1 or type(keep) is not int or keep < 2:
        raise ValueError("Retention requires at least one day and two verified copies kept.")
    if not isinstance(protected, (list, tuple)) or not protected or any(
        not isinstance(name, str) or not w5.NAME.fullmatch(name) for name in protected
    ):
        raise ValueError("Name at least one managed rollback backup to protect.")
    as_of = as_of or datetime.now(UTC)
    w5.utc_datetime(as_of.isoformat())
    inventory = [
        inspect_backup(path, as_of)
        for path in sorted(root.iterdir())
        if w5.NAME.fullmatch(path.name)
    ]
    verified = [entry for entry in inventory if entry["state"] == "verified"]
    by_db = {entry["database"] for entry in verified}
    if len(by_db) != 1:
        raise ValueError("Use a dedicated root with verified backups for exactly one database.")
    protected = sorted(set(protected))
    if not set(protected) <= {entry["name"] for entry in verified}:
        raise ValueError("Protected rollback backup is missing or not restore-verified.")
    newest = sorted(
        verified, key=lambda e: (w5.utc_datetime(e["created_at_utc"]), e["name"]), reverse=True
    )
    minimum = {entry["name"] for entry in newest[:keep]}
    cutoff = as_of - timedelta(days=days)
    for entry in verified:
        if entry["name"] in protected:
            entry["state"] = "protected"
        elif entry["name"] in minimum:
            entry["state"] = "keep-newest"
        elif w5.utc_datetime(entry["created_at_utc"]) >= cutoff:
            entry["state"] = "keep-recent"
        else:
            entry["state"] = "eligible"
    return {
        "format_version": 1,
        "root": str(root),
        "generated_at_utc": as_of.isoformat(),
        "days": days,
        "keep": keep,
        "protected": protected,
        "inventory": inventory,
    }


def eligible(plan):
    return [entry["name"] for entry in plan["inventory"] if entry["state"] == "eligible"]


def write_plan(root, output, *, days, keep, protected, as_of=None):
    output = private_destination(output)
    parent = safe_directory(output.parent)
    root = safe_directory(root)
    if parent.is_relative_to(root):
        raise ValueError("Keep the review plan outside the managed backup root.")
    plan = make_plan(root, days=days, keep=keep, protected=protected, as_of=as_of)
    w5.write_new(output, plan)
    print(json.dumps({"eligible": eligible(plan), "protected": plan["protected"],
                      "plan_sha256": w4.file_sha256(output)}, indent=2))
    return plan


def apply_plan(root, plan_path, *, confirm_sha256, now=None):
    """Fail closed if review, policy, inventory or protected backup changed."""
    root = safe_directory(root)
    plan_path = Path(plan_path).absolute()
    parent = safe_directory(plan_path.parent)
    if parent.is_relative_to(root) or plan_path.is_symlink() or is_junction(plan_path):
        raise ValueError("Review plan must be a regular file outside the backup root.")
    raw = plan_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if not isinstance(confirm_sha256, str) or not hmac.compare_digest(
        digest, confirm_sha256.lower()
    ):
        raise ValueError("Review plan checksum mismatch.")
    plan = json.loads(raw)
    if not isinstance(plan, dict) or plan.get("format_version") != 1:
        raise ValueError("Unsupported retention plan.")
    generated = w5.utc_datetime(plan["generated_at_utc"])
    now = now or datetime.now(UTC)
    w5.utc_datetime(now.isoformat())
    if generated > now or now - generated > PLAN_LIFETIME:
        raise ValueError("Retention plan expired or future-dated; create a new plan.")
    recomputed = make_plan(
        root, days=plan["days"], keep=plan["keep"],
        protected=plan["protected"], as_of=generated,
    )
    if recomputed != plan:
        raise ValueError("Retention inventory or policy changed; review a new plan.")
    deleted = []
    # Single operator, no concurrent backup/restore/retention. Revalidate the
    # entire remaining inventory immediately before each non-atomic deletion.
    for name in eligible(plan):
        current = make_plan(
            root, days=plan["days"], keep=plan["keep"],
            protected=plan["protected"], as_of=generated,
        )
        expected = dict(plan, inventory=[
            entry for entry in plan["inventory"] if entry["name"] not in deleted
        ])
        if current != expected:
            raise ValueError("Retention inventory changed during apply; stop and inspect.")
        if name not in eligible(current):
            raise ValueError("Backup no longer eligible.")
        safe_directory(root / name)
        shutil.rmtree(root / name)
        deleted.append(name)
        print(f"Deleted reviewed backup: {name}")
    return {"deleted": deleted, "protected": plan["protected"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--root", type=Path, required=True)
    plan.add_argument("--output", type=Path, required=True)
    plan.add_argument("--days", type=int, required=True)
    plan.add_argument("--keep", type=int, default=2)
    plan.add_argument("--protect", action="append", required=True)
    apply = sub.add_parser("apply")
    apply.add_argument("--root", type=Path, required=True)
    apply.add_argument("--plan", type=Path, required=True)
    apply.add_argument("--confirm-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.action == "plan":
            write_plan(args.root, args.output, days=args.days, keep=args.keep, protected=args.protect)
        else:
            result = apply_plan(args.root, args.plan, confirm_sha256=args.confirm_sha256)
            print(json.dumps(result, indent=2))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        parser.exit(1, f"RETENTION STOPPED: {exc}\n")


if __name__ == "__main__":
    main()
