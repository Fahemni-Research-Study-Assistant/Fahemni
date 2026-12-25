"""Small run of scripts/batch_load_test.py, so the load test itself keeps working (#23)."""

import json
import subprocess
import sys
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[2]


def test_small_batch_with_killed_workers(tmp_path):
    out = tmp_path / "load.json"
    # A separate process: under pytest, "scripts" is the folder at the repository root.
    done = subprocess.run(
        [sys.executable, "-m", "scripts.batch_load_test", "--sizes", "12", "--workers", "2",
         "--fake-seconds", "0.3", "--crash", "--out", str(out)],
        check=False, cwd=API_ROOT, capture_output=True, text=True, timeout=180)
    assert done.returncode == 0, done.stdout + done.stderr
    (result,) = json.loads(out.read_text(encoding="utf-8"))["batches"]
    assert result["problems"] == [] and result["unexpected_failures"] == {}
    assert (result["finished"], result["failed"]) == (11, 1)  # the blank page
    assert result["workers_killed"] == 2
    assert result["extra_attempts"] >= 1  # paper 9 gets one simulated error
    assert result["values"]["f1"] == 1.0
    assert result["linked_experiments"]["complete"] == 22
