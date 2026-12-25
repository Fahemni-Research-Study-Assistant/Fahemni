"""Rehearse a trusted PostgreSQL backup upgrade and restore-based rollback.

Run only on an isolated development/staging PostgreSQL server, with sufficient
space for several copies. This tool never migrates or drops the source database
and never switches an application connection.
"""
import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from sqlalchemy import create_engine, make_url, text

from scripts import week4_backup as w4
from scripts import week5_backup as w5
from scripts.week6_retention import private_destination, safe_directory

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "services/api"
REVISION = re.compile(r"[a-zA-Z0-9_]{1,64}")
IDENTITY_SQL = (
    "SELECT json_build_object('cluster',system_identifier::text,"
    "'role',current_user,'version',current_setting('server_version_num')) "
    "FROM pg_control_system()"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def database_url(value):
    url = make_url(value)
    require(
        url.drivername == "postgresql+psycopg" and url.host and url.username
        and url.database and not url.query,
        "Use an explicit postgresql+psycopg TCP DATABASE_URL without query parameters.",
    )
    return url


def migration_preflight(source, expected_head):
    """Require an exact single head and a known ancestor, not a moving tag."""
    require(
        isinstance(source, str) and REVISION.fullmatch(source)
        and isinstance(expected_head, str) and REVISION.fullmatch(expected_head),
        "Use exact Alembic revision IDs.",
    )
    scripts = ScriptDirectory.from_config(Config(str(API / "alembic.ini")))
    require(scripts.get_heads() == [expected_head], "Candidate head does not match expected head.")
    try:
        require(scripts.get_revision(source).revision == source, "Unknown source revision.")
        # Includes both parents of merge revisions. No destructive branch rewrite.
        ancestors = {rev.revision for rev in scripts.walk_revisions(base="base", head=expected_head)}
        require(source in ancestors, "Source revision is not an ancestor of the candidate.")
    except (CommandError, ValueError, AttributeError) as exc:
        raise ValueError("Source revision is not a known candidate ancestor.") from exc
    digest = hashlib.sha256()
    for path in sorted((API / "migrations").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        digest.update(path.relative_to(API).as_posix().encode() + b"\x00")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\x00")
    return digest.hexdigest()


def verify_cluster(tools, url, manifest):
    """Prevent a Docker/host mismatch before any database creation."""
    server = json.loads(tools.sql(IDENTITY_SQL, database="postgres"))
    engine = create_engine(url.set(database="postgres"), connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as connection:
            host = connection.execute(text(IDENTITY_SQL)).scalar_one()
    finally:
        engine.dispose()
    require(server == host, "Host migration URL and PostgreSQL tools use different cluster/role.")
    require(
        str(manifest.get("server_version", "")).split(".", 1)[0]
        == str(int(server["version"]) // 10000),
        "Backup and target must use the same PostgreSQL major version.",
    )
    return int(server["version"]) // 10000


def migrate(url, target, action, revision, *, sql_file=None):
    """Online migrations restricted to generated scratch names; SQL plans are offline."""
    require(
        w5.TARGET.fullmatch(target) or re.fullmatch(r"fahemni_w6_fresh_[a-f0-9]{12}", target),
        "Migration target is not an isolated rehearsal database.",
    )
    require(target != url.database, "Refusing migration of the configured source database.")
    require(action == "upgrade" or (sql_file is not None and action == "downgrade"),
            "Online downgrade is not supported; restore the baseline instead.")
    actual_url = url.set(database=target)
    # Offline rendering is deliberately given a non-connecting placeholder.
    if sql_file is not None:
        actual_url = make_url(f"postgresql+psycopg://offline@127.0.0.1:1/{target}")
    env = dict(os.environ, DATABASE_URL=actual_url.render_as_string(hide_password=False))
    args = [sys.executable, "-m", "alembic", action, revision]
    if sql_file is not None:
        args.append("--sql")
    result = subprocess.run(
        args, cwd=API, env=env, capture_output=True, check=False, timeout=240
    )
    if result.returncode:
        raise RuntimeError("Alembic command failed; inspect the isolated database locally.")
    if sql_file is not None:
        with Path(sql_file).open("xb") as stream:
            stream.write(result.stdout)


def public_columns(tools, database):
    query = """SELECT coalesce(json_object_agg(table_name, cols),'{}'::json)
        FROM (SELECT c.table_name, json_agg(c.column_name ORDER BY c.ordinal_position) cols
              FROM information_schema.columns c JOIN pg_tables t
                ON t.schemaname=c.table_schema AND t.tablename=c.table_name
              WHERE c.table_schema='public' AND c.table_name<>'alembic_version'
              GROUP BY c.table_name) listed"""
    return json.loads(tools.sql(query, database=database))


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def projection(tools, database, columns):
    """Compare all pre-existing public application columns, ignoring new columns."""
    actual = public_columns(tools, database)
    require(
        all(name in actual and set(cols) <= set(actual[name]) for name, cols in columns.items()),
        "Candidate drops an existing table or column; migration-specific review required.",
    )
    result = {}
    for table, cols in sorted(columns.items()):
        selection = ", ".join(map(quote, cols))
        value = tools.sql(
            "SET timezone='UTC'; SET bytea_output='hex'; "
            "SELECT json_build_object('count',count(*),'rows_md5',"
            "md5(coalesce(string_agg(row_hash,'' ORDER BY row_hash),''))) "
            "FROM (SELECT md5(row_to_json(t)::text) AS row_hash "
            f"FROM (SELECT {selection} FROM public.{quote(table)}) t) hashed",
            database=database,
        )
        result[table] = json.loads(value.splitlines()[-1])
    return result


def new_alias(prefix):
    return prefix + uuid4().hex[:12]


def rehearse(tools, url, source, output, expected_head):
    """Use actual clone migration, isolated candidate backup and verified rollback.

    Original archive is read-only. A failure never becomes a success report;
    restore-based rollback is attempted even after a failed upgrade.
    """
    source = safe_directory(source)
    output = private_destination(output)
    parent = safe_directory(output.parent)
    require(not parent.is_relative_to(source), "Output must be outside the original backup.")
    meta, manifest, _ = w5.validated_backup(source)
    revision = meta["alembic_revision"]
    bundle = migration_preflight(revision, expected_head)
    major = verify_cluster(tools, url, manifest)
    output.mkdir(mode=0o700, exist_ok=False)
    report = {
        "format_version": 1, "status": "failed", "source_revision": revision,
        "candidate_revision": expected_head, "migration_bundle_sha256": bundle,
        "postgres_major": major, "steps": {}, "scratch_databases": {},
        "rollback_status": "not-attempted",
    }
    steps = report["steps"]
    aliases = report["scratch_databases"]
    stage = "copy-baseline"
    copied = output / "baseline" / source.name
    baseline_ready = False

    def alias(label, prefix="fahemni_w4_restore_"):
        name = new_alias(prefix)
        require(name not in {url.database, meta["database"]}, "Unsafe generated database name.")
        require(tools.sql(f"SELECT count(*) FROM pg_database WHERE datname='{name}'",
                          database="postgres") == "0", "Generated database already exists.")
        aliases[label] = name
        return name

    try:
        copied.mkdir(parents=True, mode=0o700)
        for name in ("database.dump", "manifest.json", "week5.json"):
            shutil.copyfile(source / name, copied / name)
        copied_meta, copied_manifest, _ = w5.validated_backup(copied)
        require((copied_meta, copied_manifest) == (meta, manifest), "Backup changed during copy.")
        baseline_ready = True
        steps[stage] = "passed"

        stage = "restore-baseline"
        upgraded = alias("upgrade")
        w5.restore_check(tools, copied, upgraded)
        before_cols = public_columns(tools, upgraded)
        before_rows = projection(tools, upgraded, before_cols)
        steps[stage] = "passed"

        stage = "render-sql"
        if revision != expected_head:
            migrate(url, upgraded, "upgrade", f"{revision}:{expected_head}",
                    sql_file=output / "upgrade-review.sql")
            migrate(url, upgraded, "downgrade", f"{expected_head}:{revision}",
                    sql_file=output / "downgrade-review-DO-NOT-EXECUTE.sql")
        else:
            for name in ("upgrade-review.sql", "downgrade-review-DO-NOT-EXECUTE.sql"):
                (output / name).write_text("-- No schema revision change required.\n", encoding="utf-8")
        steps[stage] = "passed"

        stage = "upgrade-preserves-records"
        migrate(url, upgraded, "upgrade", expected_head)
        require(
            projection(tools, upgraded, before_cols) == before_rows,
            "Existing records changed during upgrade; release blocked.",
        )
        candidate = w5.schema_fingerprint(tools, database=upgraded)
        require(candidate["alembic_revision"] == expected_head, "Unexpected applied revision.")
        report["preserved_application_tables"] = len(before_rows)
        steps[stage] = "passed"

        stage = "fresh-schema-parity"
        fresh = alias("fresh", "fahemni_w6_fresh_")
        tools.run("createdb", ["--maintenance-db=postgres", "--template=template0", fresh])
        migrate(url, fresh, "upgrade", expected_head)
        require(
            w5.schema_fingerprint(tools, database=fresh) == candidate,
            "Upgraded and fresh candidate schemas differ.",
        )
        steps[stage] = "passed"

        stage = "idempotent-upgrade"
        snapshot = w4.snapshot(tools, database=upgraded)
        migrate(url, upgraded, "upgrade", expected_head)
        require(
            snapshot == w4.snapshot(tools, database=upgraded)
            and candidate == w5.schema_fingerprint(tools, database=upgraded),
            "Second upgrade changed the candidate.",
        )
        steps[stage] = "passed"

        stage = "candidate-backup-restore"
        candidate_tools = copy.copy(tools)
        candidate_tools.database = upgraded
        candidate_archive = w5.backup(candidate_tools, output / "candidate")
        candidate_copy = alias("candidate_restore")
        w5.restore_check(candidate_tools, candidate_archive, candidate_copy)
        require(
            w4.snapshot(tools, database=candidate_copy) == snapshot,
            "Candidate restore differs from the verified upgraded copy.",
        )
        steps[stage] = "passed"

    except Exception:  # noqa: BLE001 - always attempt isolated rollback, even on unexpected failure
        steps[stage] = "failed"
    finally:
        if baseline_ready:
            try:
                rollback = alias("rollback")
                w5.restore_check(tools, copied, rollback)
                # w5 compares every public row, schema and revision to original archive.
                require(
                    w4.snapshot(tools, database=rollback) == manifest["tables"],
                    "Rollback rows differ from the baseline.",
                )
                report["rollback_status"] = "passed"
                steps["restore-rollback"] = "passed"
            except Exception:  # noqa: BLE001 - any failed rollback must block the release
                report["rollback_status"] = "failed"
                steps["restore-rollback"] = "failed"
        if set(steps) == {
            "copy-baseline", "restore-baseline", "render-sql", "upgrade-preserves-records",
            "fresh-schema-parity", "idempotent-upgrade", "candidate-backup-restore",
            "restore-rollback",
        } and all(status == "passed" for status in steps.values()):
            report["status"] = "passed"
        w5.write_new(output / "rehearsal.json", report)
    print(json.dumps(report, indent=2))
    if report["status"] != "passed":
        raise RuntimeError("Release rehearsal blocked; see rehearsal.json for failed step.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--bin-dir")
    parser.add_argument("--container", help="Explicit disposable PostgreSQL container ID.")
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)
    args = parser.parse_args()
    try:
        require(bool(args.native) != bool(args.container), "Select native OR an explicit container.")
        require(not args.bin_dir or args.native, "--bin-dir requires --native.")
        url = database_url(os.environ["DATABASE_URL"])
        tools = w4.Tools(
            native=args.native, bin_dir=args.bin_dir, container=args.container,
            database=url.database, user=url.username,
        )
        rehearse(tools, url, args.backup, args.output, args.expected_head)
    except (ValueError, RuntimeError) as exc:
        parser.exit(1, f"WEEK 6 BLOCKED: {exc}\n")
    except Exception:  # noqa: BLE001 - raw SQL/connection errors may contain private data
        parser.exit(1, "WEEK 6 BLOCKED: verify configuration, backup and service readiness.\n")


if __name__ == "__main__":
    main()
