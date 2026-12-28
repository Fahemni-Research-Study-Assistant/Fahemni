"""The final evaluation command, rehearsed with a fake model and a small batch (#33)."""

import json
import subprocess
import sys
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[2]


def command(*args):
    # A separate process: under pytest, "scripts" is the folder at the repository root.
    return subprocess.run([sys.executable, "-m", "scripts.final_evaluation", *args], check=False,
                          cwd=API_ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300)


def test_rehearsal_goes_through_every_step(tmp_path):
    out = tmp_path / "rehearsal.json"
    done = command("rehearse", "--rounds", "2", "--batch-size", "12", "--out", str(out))
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["rehearsal"] and report["same_scores_in_every_round"]
    assert report["rounds"][0]["extraction"]["summary"]["total"]["f1"] == 1.0
    assert report["rounds"][0]["concept"]["summary"]["concept_f1"] == 1.0
    batch = report["batch"]
    assert (batch["attempted"], batch["successful"], batch["failed"]) == (12, 11, 1)
    assert batch["details"]["interrupted_papers"] and not batch["not_accounted_for"]


def test_a_finished_measurement_is_not_overwritten(tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    done = command("run", "--out", str(out))  # stops before it asks for Ollama
    assert done.returncode != 0 and out.read_text(encoding="utf-8") == "{}"
