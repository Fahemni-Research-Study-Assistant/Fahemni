"""Background worker for one paper of an extraction batch.

Follows Salma's durable job protocol (app/services/workflow_store.py):

    claim -> model calls -> checkpoint -> complete-extraction
                    \\-> fail (+ retry at once if transient) -> wait -> claim again

- The requested fields are read from the claimed job, so a restarted worker
  rebuilds its instructions from the database, not from memory.
- The fields are read with small questions (cells.py). A model without this method,
  such as the one of the Week 6 and 7 measurements, gets one large question (builder.py).
- The model calls run outside database transactions; their result is saved in the
  checkpoint cursor, so a crash before completion does not repeat them.
- Ollama being down or replying badly, or a short database outage, is retried
  automatically (MAX_ATTEMPTS); any other problem fails the paper at once, so it
  never looks busy when nobody is working on it. The user can retry it.
- One paper failing never touches the other papers' jobs.
"""

import json
import os
import threading
import time
from contextlib import contextmanager
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.concepts.prompt import PromptBudgetError
from app.extraction.builder import (
    ExtractionError,
    build_extraction,
)
from app.extraction.cells import PROMPT_VERSION as CELLS_VERSION
from app.extraction.cells import build_cells
from app.extraction.prompt import PROMPT_VERSION
from app.llm.chat_model import ExtractionModel
from app.llm.ollama import LLMConfigError, LLMError
from app.workflow_schemas import (
    CheckpointWrite,
    ClaimWrite,
    ExtractionComplete,
    ExtractionWrite,
    FailWrite,
    RetryWrite,
)

EVIDENCE_CHECKPOINT_VERSION = "week3-evidence-v2"
CURSOR_LIMIT = 30_000  # bytes; storage allows 32 KiB


def _setting(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def max_attempts() -> int:
    return max(1, _setting("EXTRACTION_MAX_ATTEMPTS", 3))


def retry_delays() -> list[int]:
    base = _setting("EXTRACTION_RETRY_DELAY", 10)
    return [base * (3 ** i) for i in range(max_attempts())]  # 10s, 30s, 90s ...


def lease_seconds() -> int:
    """How long a paper stays reserved after its worker's last sign of life.

    It may be shorter than a model call: the heartbeat renews it. After a crash, the
    paper is free again when it runs out, so a long lease only delays the recovery.
    """
    return min(3600, max(30, _setting("EXTRACTION_LEASE_SECONDS", 300)))


def heartbeat_seconds(lease: int) -> float:
    """How often a running model call renews the lease (a third of the lease)."""
    return float(os.getenv("EXTRACTION_HEARTBEAT_SECONDS", lease / 3))


class _Heartbeat:
    """Renews the job lease in the background while a slow model call runs.

    Without it, one model call longer than the lease would let the database
    hand the job to another worker. Errors (e.g. ownership lost) are kept in
    `error` for the caller; the thread stops at the first one.
    """

    def __init__(self, renew, interval: float):
        self._renew, self._interval = renew, interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.error: Exception | None = None
        self.beats = 0

    def _run(self):
        while not self._stop.wait(self._interval):
            try:
                self._renew()
                self.beats += 1
            except Exception as exc:  # noqa: BLE001 - reported to the caller after the call
                self.error = exc
                return

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc_info):
        self._stop.set()
        self._thread.join()


def _default_session():
    from app.database import SessionLocal

    return SessionLocal()


@contextmanager
def _transaction(session_factory):
    with session_factory() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


def _current_rq_id() -> str | None:
    try:
        from rq import get_current_job

        job = get_current_job()
        return job.id if job else None
    except Exception:  # noqa: BLE001 - outside RQ, or RQ internals changed
        return None


def _sanitize(exc: Exception) -> str:
    if isinstance(exc, SQLAlchemyError):  # its text holds SQL and paper content
        return f"{type(exc).__name__}: The database was unavailable or rejected the write."
    detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
    text = f"{type(exc).__name__}: {detail}".replace("\n", " ")
    return text[:500]


def _method(model):
    """How this model reads a paper: (function, version for the checkpoint)."""
    if getattr(model, "small_questions", False):
        return build_cells, CELLS_VERSION
    return build_extraction, PROMPT_VERSION


def _resumable(cursor: dict | None, fields: list[dict], model_name: str,
               version: str = PROMPT_VERSION) -> dict | None:
    """The saved extraction, if it still matches this batch, model and prompt."""
    if not cursor:
        return None
    same = (
        cursor.get("field_ids") == [f["field_id"] for f in fields]
        and cursor.get("model") == model_name
        and cursor.get("prompt_version") == version
        and cursor.get("evidence_version") == EVIDENCE_CHECKPOINT_VERSION
    )
    return cursor.get("extraction") if same else None


def _cursor(fields: list[dict], model_name: str, extraction: dict, warnings: list[str],
            version: str = PROMPT_VERSION) -> dict:
    cursor = {
        "stage": "extracted",
        "field_ids": [f["field_id"] for f in fields],
        "model": model_name,
        "prompt_version": version,
        "evidence_version": EVIDENCE_CHECKPOINT_VERSION,
        "extraction": extraction,
        "warnings": warnings[-30:],
    }
    if len(json.dumps(cursor).encode()) > CURSOR_LIMIT:
        # Too large to keep the result: a restart repeats the model call.
        cursor["extraction"] = None
        cursor["warnings"] = warnings[-5:]
        cursor["note"] = "Result too large for the checkpoint; not resumable."
    return cursor


class _Lost(Exception):
    """Another worker owns the job now (lease expired or retried)."""


def run_once(job_id: str, model, session_factory, allow_retry: bool = False) -> dict:
    """One claim of the job. Returns {"status": finished|failed|retry|skipped|lost, ...}.

    "retry" is only returned for transient errors when `allow_retry` is true.
    """
    job_uuid = UUID(str(job_id))

    try:
        with _transaction(session_factory) as db:
            from app.services import workflow_store as store
            from app.services.paper_store import get_stored_paper

            job, workflow = store.claim(
                db, job_uuid, ClaimWrite(lease_seconds=lease_seconds(),
                                         worker_job_id=_current_rq_id())
            )
            state = store.job_dict(db, job, workflow, token=True)
            paper = get_stored_paper(db, job.paper_id)
    except HTTPException as exc:
        return {"status": "skipped", "reason": str(exc.detail)}

    token, revision = state["owner_token"], state["revision"]
    fields = state["fields"] or []
    build, version = _method(model)
    extraction = _resumable(state.get("cursor"), fields, model.model_name, version)
    warnings: list[str] = list(state["cursor"].get("warnings") or []) if extraction else []

    def write(action, payload):
        nonlocal revision
        try:
            with _transaction(session_factory) as db:
                from app.services import workflow_store as store

                _, wf = getattr(store, action)(db, job_uuid, payload)
                revision = wf.revision
                return wf
        except HTTPException as exc:
            if exc.status_code == 409:
                raise _Lost(str(exc.detail)) from exc
            raise

    def fail(exc: Exception, transient: bool) -> dict:
        """Mark the job failed, or put it straight back in the queue for a retry.

        Both steps share one transaction: a paper that only waits for its retry never
        looks failed, so the batch is not reported complete, and if this worker dies
        during the wait, the job is still queued for another one.
        """
        again = transient and allow_retry
        try:
            with _transaction(session_factory) as db:
                from app.services import workflow_store as store

                _, wf = store.fail(db, job_uuid, FailWrite(
                    owner_token=token, expected_revision=revision, error_message=_sanitize(exc)))
                if again:
                    _, wf = store.retry(db, job_uuid, RetryWrite(expected_revision=wf.revision))
                attempts = wf.attempts
        except HTTPException as lost:
            if lost.status_code != 409:
                raise
            return {"status": "lost", "reason": str(lost.detail)}
        return {"status": "retry" if again else "failed", "error": _sanitize(exc),
                "attempts": attempts}

    try:
        if paper is None:
            raise ExtractionError("The paper no longer exists.")
        cursor = state.get("cursor") or {}
        lease = lease_seconds()

        def renew():  # heartbeat: same cursor, fresh lease
            write("checkpoint", CheckpointWrite(owner_token=token, expected_revision=revision,
                                                cursor=cursor, lease_seconds=lease))

        if extraction is None:
            with _Heartbeat(renew, heartbeat_seconds(lease)) as beat:
                extraction, warnings = build(paper, fields, model)
            if beat.error is not None:
                raise beat.error
            cursor = _cursor(fields, model.model_name, extraction, warnings, version)
            write("checkpoint", CheckpointWrite(owner_token=token, expected_revision=revision,
                                                cursor=cursor, lease_seconds=lease))

        result = ExtractionWrite.model_validate(extraction)
        wf = write("complete_extraction", ExtractionComplete(
            owner_token=token, expected_revision=revision, extraction=result))
        return {"status": "finished", "extraction_id": wf.result["extraction_id"],
                "warnings": warnings, "attempts": wf.attempts}
    except _Lost as lost:
        # A 409 can also refuse the result itself (the paper already has a different
        # saved extraction). Then the job is still ours and must end as failed, not
        # stay "started" forever. If it really is lost, fail() changes nothing.
        return fail(ExtractionError(str(lost)), transient=False)
    except LLMError as exc:  # Ollama down, model missing, bad JSON: may pass next time
        return fail(exc, transient=True)
    except (ExtractionError, PromptBudgetError, LLMConfigError, ValidationError,
            HTTPException) as exc:  # retrying the same input would not help
        return fail(exc, transient=False)
    except SQLAlchemyError as exc:  # still down: fail() raises too, and the lease expires
        return fail(exc, transient=True)
    except Exception as exc:  # noqa: BLE001 - a bug or RQ timeout must not look like progress
        return fail(exc, transient=False)


def run_extraction_job(job_id: str, model=None, session_factory=None, sleep=time.sleep) -> dict:
    """RQ entry point: run one paper, retrying transient failures with backoff."""
    session_factory = session_factory or _default_session
    model = model or ExtractionModel()
    delays = retry_delays()

    attempts = max_attempts()
    for attempt in range(attempts):
        outcome = run_once(job_id, model, session_factory, allow_retry=attempt < attempts - 1)
        if outcome["status"] != "retry":
            return outcome
        sleep(delays[min(attempt, len(delays) - 1)])  # the job is queued meanwhile
    return outcome
