"""Helper for test_audio_recovery.py: a fake speech engine and an RQ worker to kill.

Run as a script, it takes one job from the real queue like the Compose worker, then
hangs at a chosen moment so the test can kill the process there:

    python audio_recovery_worker.py <claim|speech> <call log>

- claim:  hangs before the job is claimed (RQ says "started", the database does not)
- speech: hangs while speech is generated (the job is claimed, nothing is saved)
"""

import sys
import time
from pathlib import Path

from app.audio.synth import FakeSynthesizer
from rq import SimpleWorker
from rq.timeouts import TimerDeathPenalty


class PortableWorker(SimpleWorker):
    """Runs jobs without fork and with a timer timeout, so it also works on Windows."""

    death_penalty_class = TimerDeathPenalty


class LoggedSynthesizer(FakeSynthesizer):
    """Logs one line per call, across processes."""

    def __init__(self, log, before_reply=None, fail_first=0):
        super().__init__(fail_first)
        self.log, self.before_reply = Path(log), before_reply

    def synthesize(self, request, progress):
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(request.sources[0] + "\n")
        if self.before_reply:
            self.before_reply()
        return super().synthesize(request, progress)


def hang(*_):
    print("HANGING", flush=True)
    time.sleep(120)


if __name__ == "__main__":
    from app.audio import dispatch, worker
    from app.services import workflow_store

    moment, log = sys.argv[1:]
    if moment == "claim":
        workflow_store.claim = hang
    worker.get_synthesizer = lambda: LoggedSynthesizer(log, hang)
    queue = dispatch.audio_queue()
    PortableWorker([queue], connection=queue.connection).work(
        burst=True, logging_level="ERROR")  # stdout only carries HANGING
