"""Helper for test_batch_restart.py: a fake model and a worker process to kill.

Run as a script, it works on one extraction job like the real RQ worker, then
hangs at a chosen moment so the test can kill the process there:

    python batch_restart_worker.py <job_id> <model|complete> <call log>

- model:    hangs during the model call (the job is claimed, nothing is saved)
- complete: hangs after the checkpoint, before the result is saved
"""

import re
import sys
import time
from pathlib import Path


class LoggedModel:
    """Answers from the paper text and logs one line per call, across processes."""

    model_name = "fake-qwen"
    timeout = 600

    def __init__(self, log, before_reply=None):
        self.log, self.before_reply = Path(log), before_reply

    def chat_json(self, system, user, schema):
        name, accuracy = re.search(r"(Model N\d+) reaches ([\d.]+%)", user).groups()
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(name + "\n")
        if self.before_reply:
            self.before_reply(name)
        evidence = [{"passage_id": "P1", "quote": f"{name} reaches {accuracy} accuracy"}]
        return {"paper": {}, "experiments": [{
            field_id: {"status": "reported", "value": value, "evidence": evidence}
            for field_id, value in (("model", name), ("accuracy", accuracy))
        }]}


def hang(*_):
    print("HANGING", flush=True)
    time.sleep(120)


if __name__ == "__main__":
    from app.extraction.worker import run_extraction_job
    from app.services import workflow_store

    job_id, moment, log = sys.argv[1:]
    if moment == "complete":
        workflow_store.complete_extraction = hang
    run_extraction_job(job_id, LoggedModel(log, hang if moment == "model" else None))
