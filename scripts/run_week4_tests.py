"""Run migrations and backend acceptance in a separately created Week 4 test DB."""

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
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"fahemni_week4_test_[a-zA-Z0-9_]+", args.database_name):
        raise SystemExit("Use a separately created fahemni_week4_test_* database.")
    url = make_url(os.environ["DATABASE_URL"])
    if args.database_name == url.database:
        raise SystemExit("Test database must differ from the application database.")
    environment = dict(os.environ)
    environment["DATABASE_URL"] = url.set(database=args.database_name).render_as_string(
        hide_password=False
    )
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
            "tests",
            "-v",
            "-rs",
            f"--junitxml={args.evidence_dir / 'backend-tests.xml'}",
        ],
    ]
    for command in commands:
        result = subprocess.run(command, env=environment, check=False)
        if result.returncode:
            print("WEEK 4 TEST RUN FAILED", flush=True)
            return result.returncode
    print("WEEK 4 TEST RUN PASSED - isolated database; application records unchanged.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
