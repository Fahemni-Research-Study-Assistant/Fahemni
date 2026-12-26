"""The acceptance command itself: accepts a working system, rejects a broken one (#28)."""

import json
import os
import subprocess
import sys
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[2]


def quick_check(out, **env):
    # A separate process: under pytest, "scripts" is the folder at the repository root.
    return subprocess.run(
        [sys.executable, "-m", "scripts.acceptance_check", "--quick", "--out", str(out)],
        check=False, cwd=API_ROOT, capture_output=True, text=True, encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8", **env}, timeout=300)


def test_working_system_is_accepted(tmp_path):
    out = tmp_path / "accepted.json"
    done = quick_check(out)
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["accepted"] and len(report["checks"]) == 7


def test_system_without_redis_is_not_accepted(tmp_path):
    out = tmp_path / "rejected.json"
    done = quick_check(out, REDIS_URL="redis://127.0.0.1:1/0")
    assert done.returncode == 1 and "NOT ACCEPTED" in done.stdout
    assert not json.loads(out.read_text(encoding="utf-8"))["accepted"]
