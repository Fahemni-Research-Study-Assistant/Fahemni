"""Run migrations and backend tests against an explicitly named test database."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy.engine import make_url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-name", required=True)
    parser.add_argument("--evidence-dir", type=Path, default=Path("/evidence"))
    args = parser.parse_args()
    if not re.fullmatch(r"fahemni_week3_test_[a-zA-Z0-9_]+", args.database_name):
        raise SystemExit("Use a separately created fahemni_week3_test_* database.")
    url = make_url(os.environ["DATABASE_URL"])
    if url.database == args.database_name:
        raise SystemExit(
            "Test database must be different from the configured application database."
        )
    environment = dict(os.environ)
    environment["DATABASE_URL"] = url.set(database=args.database_name).render_as_string(
        hide_password=False
    )
    # Fahemni's Compose application uses Redis DB 0. Import integration tests use
    # a separate DB index, namespaced queues and their normal test cleanup.
    redis_url = urlsplit(environment.get("REDIS_URL", "redis://redis:6379/0"))
    environment["REDIS_URL"] = urlunsplit(redis_url._replace(path="/15"))
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    commands = [
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        [sys.executable, "-m", "alembic", "check"],
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_workflow_persistence.py",
            "tests/test_batch_field_contract.py",
            "-v",
            f"--junitxml={args.evidence_dir / 'week3-tests.xml'}",
        ],
        [
            sys.executable,
            "-m",
            "pytest",
            "tests",
            "-v",
            f"--junitxml={args.evidence_dir / 'backend-tests.xml'}",
        ],
    ]
    print(
        "Running against the separate Week 3 test database; application database is unchanged.",
        flush=True,
    )
    for command in commands:
        result = subprocess.run(command, env=environment, check=False)
        if result.returncode:
            print("WEEK 3 TEST RUN FAILED", flush=True)
            return result.returncode
    print("WEEK 3 TEST RUN PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
