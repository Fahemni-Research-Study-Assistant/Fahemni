"""Binary-safe PostgreSQL backup and verification in a NEW restore-test database.

Default: Docker Compose tools in the postgres container. Native PostgreSQL tools
can be selected for CI. No restore command targets or drops the live database.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit


class Tools:
    def __init__(
        self, *, native=False, bin_dir=None, database="fahemni", user="fahemni", container=None
    ):
        self.native = native
        self.bin_dir = Path(bin_dir) if bin_dir else None
        self.database = database
        self.user = user
        self.container = container
        self.env = dict(os.environ, PGCONNECT_TIMEOUT="10")
        if native and self.env.get("DATABASE_URL"):
            url = urlsplit(self.env["DATABASE_URL"].replace("postgresql+psycopg:", "postgresql:"))
            if url.scheme != "postgresql" or not url.hostname or not url.path.strip("/"):
                raise ValueError("Native DATABASE_URL must identify a PostgreSQL database.")
            self.database = unquote(url.path.lstrip("/"))
            self.user = unquote(url.username or user)
            self.env.update(PGHOST=url.hostname, PGPORT=str(url.port or 5432))
            if url.password:
                self.env["PGPASSWORD"] = unquote(url.password)

    def run(self, executable, args, *, database=None, stdin=None, stdout=None):
        target = database or self.database
        executable_path = str(self.bin_dir / executable) if self.bin_dir else executable
        if self.native:
            command = [executable_path]
        elif self.container:
            command = ["docker", "exec", "-i", self.container, executable]
        else:
            command = ["docker", "compose", "exec", "-T", "postgres", executable]
        command += ["-U", self.user]
        if executable in {"createdb", "dropdb"}:
            command += list(args)
        else:
            command += ["-d", target, *args]
        result = subprocess.run(
            command,
            stdin=stdin,
            stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self.env,
            check=False,
        )
        if result.returncode:
            # Client diagnostics may include connection strings or document content.
            raise RuntimeError(
                f"{executable} failed (exit {result.returncode}); "
                "check service readiness, credentials and tool/server versions."
            )
        return result.stdout

    def sql(self, sql, *, database=None):
        return (
            self.run(
                "psql", ["-X", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", sql], database=database
            )
            .decode()
            .strip()
        )


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot(tools, *, database=None):
    # UTC settings make timestamptz row representations independent of client zone.
    prefix = "SET timezone='UTC'; SET bytea_output='hex'; "
    names = json.loads(
        tools.sql(
            "SELECT coalesce(json_agg(tablename ORDER BY tablename),'[]'::json) "
            "FROM pg_tables WHERE schemaname='public'",
            database=database,
        )
    )
    result = {}
    for name in names:
        quoted = '"' + name.replace('"', '""') + '"'
        output = tools.sql(
            prefix + "SELECT json_build_object('count',count(*),'rows_md5',"
            "md5(coalesce(string_agg(row_hash,'' ORDER BY row_hash),''))) "
            "FROM (SELECT md5(row_to_json(t)::text) AS row_hash "
            f"FROM public.{quoted} t) hashed",
            database=database,
        )
        # SET statements emit command tags before the final JSON row.
        result[name] = json.loads(output.splitlines()[-1])
    return result


def backup(tools, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    dump = destination / "database.dump"
    before = snapshot(tools)
    with dump.open("xb") as stream:
        tools.run("pg_dump", ["--format=custom", "--no-owner", "--no-acl"], stdout=stream)
    after = snapshot(tools)
    if before != after:
        raise RuntimeError(
            "Database changed during backup. Pause API/worker writes and retry "
            "in a new output directory; this directory is not a verified backup."
        )
    manifest = {
        "format_version": 1,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "server_version": tools.sql("SHOW server_version"),
        "database": tools.database,
        "archive": "database.dump",
        "archive_sha256": file_sha256(dump),
        "tables": after,
        "scope": "All PostgreSQL public tables, including audio BYTEA and transcripts. "
        "Excludes Redis, external model files and import_data filesystem.",
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"BACKUP PASS: {len(after)} tables; audio bytes and transcripts included.")
    return manifest


def restore_check(tools, source, target):
    if not re.fullmatch(r"fahemni_w4_restore_[a-z0-9_]{1,36}", target):
        raise ValueError(
            "Restore target must start with fahemni_w4_restore_ and use "
            "1-36 lowercase letters/digits/underscores after it."
        )
    if target == tools.database:
        raise ValueError("Restore test cannot target the source database.")
    source = Path(source)
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    dump = source / "database.dump"
    if manifest.get("format_version") != 1 or manifest.get("archive") != "database.dump":
        raise ValueError("Unsupported backup manifest.")
    if file_sha256(dump) != manifest["archive_sha256"]:
        raise ValueError("Archive checksum mismatch; restore was not attempted.")
    # createdb fails if target already exists. Never --clean, DROP DATABASE or overwrite.
    tools.run("createdb", ["--maintenance-db=postgres", "--template=template0", target])
    with dump.open("rb") as stream:
        tools.run(
            "pg_restore",
            ["--exit-on-error", "--no-owner", "--no-acl"],
            database=target,
            stdin=stream,
        )
    actual = snapshot(tools, database=target)
    if actual != manifest["tables"]:
        raise RuntimeError("Restored table counts/content differ from the backup manifest.")
    receipt = {
        "format_version": 1,
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "target_database": target,
        "archive_sha256": manifest["archive_sha256"],
        "tables": actual,
        "status": "passed",
    }
    with (source / f"{target}.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    print(f"RESTORE PASS: {len(actual)} tables match; live database untouched. Target: {target}")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="Use local PostgreSQL tools")
    parser.add_argument("--bin-dir", help="Native PostgreSQL bin directory")
    parser.add_argument("--container", help="Existing PostgreSQL container ID (CI only)")
    parser.add_argument("--database", default="fahemni")
    parser.add_argument("--user", default="fahemni")
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("backup")
    create.add_argument("--output", required=True, type=Path)
    restore = sub.add_parser("restore-check")
    restore.add_argument("--input", required=True, type=Path)
    restore.add_argument("--target", required=True)
    args = parser.parse_args()
    try:
        tools = Tools(
            native=args.native,
            bin_dir=args.bin_dir,
            database=args.database,
            user=args.user,
            container=args.container,
        )
        if args.action == "backup":
            backup(tools, args.output)
        else:
            restore_check(tools, args.input, args.target)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
