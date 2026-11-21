"""Portable development worker; not a production process-isolation solution."""

from rq.timeouts import TimerDeathPenalty
from rq.worker import SimpleWorker


class DemoWorker(SimpleWorker):
    death_penalty_class = TimerDeathPenalty
