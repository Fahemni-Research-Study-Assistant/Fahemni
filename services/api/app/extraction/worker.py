"""Background worker for one paper of an extraction batch.

Follows Salma's durable job protocol (app/services/workflow_store.py):

    claim -> [model call per field group -> checkpoint] ... -> complete-extraction
                    \\-> fail -> (transient error) retry -> claim again

- The requested fields are read from the claimed job, so a restarted worker
  rebuilds its instructions from the database, not from memory.
- Model calls run outside database transactions; each group's result is saved
  in the checkpoint cursor, so a crash never repeats a finished group.
- Ollama being down or replying badly is retried automatically (MAX_ATTEMPTS);
  problems retrying cannot fix fail at once and can be retried by the user.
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

from app.concepts.prompt import PromptBudgetError
from app.extraction.builder import (
    ExtractionError,
    build_extraction,
    experiment_count,
    merge_groups,
)
from app.extraction.prompt import PROMPT_VERSION
from app.llm.ollama import LLMConfigError, LLMError, OllamaClient
from app.workflow_schemas import (
    CheckpointWrite,
    ClaimWrite,
    ExtractionComplete,
    ExtractionWrite,
    FailWrite,
    RetryWrite,
)

CURSOR_LIMIT = 30_000  # bytes; storage allows 32 KiB


def _setting(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def fields_per_call() -> int:
    return max(1, _setting("EXTRACTION_FIELDS_PER_CALL", 8))


def max_attempts() -> int:
    return max(1, _setting("EXTRACTION_MAX_ATTEMPTS", 3))


def retry_delays() -> list[int]:
    base = _setting("EXTRACTION_RETRY_DELAY", 10)
    return [base * (3 ** i) for i in range(max_attempts())]  # 10s, 30s, 90s ...


def lease_seconds(model) -> int:
    timeout = int(getattr(model, "timeout", 600))
    return min(3600, max(300, timeout + 120))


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
    detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
    text = f"{type(exc).__name__}: {detail}".replace("\n", " ")
    return text[:500]


def _groups(fields: list[dict]) -> list[list[dict]]:
    size = fields_per_call()
    return [fields[i:i + size] for i in range(0, len(fields), size)]


def _resumable(cursor: dict | None, fields: list[dict], model_name: str) -> list[dict]:
    """Saved group results that still match this batch, model and prompt."""
    if not cursor:
        return []
    same = (
        cursor.get("field_ids") == [f["field_id"] for f in fields]
        and cursor.get("model") == model_name
        and cursor.get("prompt_version") == PROMPT_VERSION
    )
    return list(cursor.get("groups") or []) if same else []


def _cursor(fields, model_name, done, total, warnings) -> dict:
    cursor = {
        "stage": "extracting" if len(done) < total else "ready_to_complete",
        "field_ids": [f["field_id"] for f in fields],
        "model": model_name,
        "prompt_version": PROMPT_VERSION,
        "groups_done": len(done),
        "groups_total": total,
        "groups": done,
        "warnings": warnings[-30:],
    }
    if len(json.dumps(cursor).encode()) > CURSOR_LIMIT:
        # Too large to keep the drafts: keep progress only; a restart redoes them.
        cursor["groups"] = []
        cursor["warnings"] = warnings[-5:]
        cursor["note"] = "Group results too large for the checkpoint; not resumable."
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
                db, job_uuid, ClaimWrite(lease_seconds=lease_seconds(model),
                                         worker_job_id=_current_rq_id())
            )
            state = store.job_dict(db, job, workflow, token=True)
            paper = get_stored_paper(db, job.paper_id)
    except HTTPException as exc:
        return {"status": "skipped", "reason": str(exc.detail)}

    token, revision = state["owner_token"], state["revision"]
    fields = state["fields"] or []
    groups = _groups(fields)
    done = _resumable(state.get("cursor"), fields, model.model_name)
    warnings: list[str] = list((state.get("cursor") or {}).get("warnings") or []) if done else []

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
        try:
            wf = write("fail", FailWrite(owner_token=token, expected_revision=revision,
                                         error_message=_sanitize(exc)))
        except _Lost as lost:
            return {"status": "lost", "reason": str(lost)}
        return {"status": "retry" if transient and allow_retry else "failed",
                "error": _sanitize(exc),
                "attempts": wf.attempts, "revision": wf.revision}

    try:
        if paper is None:
            raise ExtractionError("The paper no longer exists.")
        cursor = state.get("cursor") or {}
        lease = lease_seconds(model)

        def renew():  # heartbeat: same cursor, fresh lease
            write("checkpoint", CheckpointWrite(owner_token=token, expected_revision=revision,
                                                cursor=cursor, lease_seconds=lease))

        for group in groups[len(done):]:
            offset = sum(experiment_count(g) for g in done)
            with _Heartbeat(renew, heartbeat_seconds(lease)) as beat:
                extraction, group_warnings = build_extraction(paper, group, model, offset)
            if beat.error is not None:
                raise beat.error
            done.append({"fields": extraction["fields"]})
            warnings.extend(group_warnings)
            cursor = _cursor(fields, model.model_name, done, len(groups), warnings)
            write("checkpoint", CheckpointWrite(owner_token=token, expected_revision=revision,
                                                cursor=cursor, lease_seconds=lease))

        result = ExtractionWrite.model_validate(
            merge_groups(str(paper["paper_id"]), model.model_name, done))
        wf = write("complete_extraction", ExtractionComplete(
            owner_token=token, expected_revision=revision, extraction=result))
        return {"status": "finished", "extraction_id": wf.result["extraction_id"],
                "warnings": warnings, "attempts": wf.attempts}
    except _Lost as lost:
        return {"status": "lost", "reason": str(lost)}
    except LLMError as exc:  # Ollama down, model missing, bad JSON: may pass next time
        return fail(exc, transient=True)
    except (ExtractionError, PromptBudgetError, LLMConfigError, ValidationError,
            HTTPException) as exc:  # retrying the same input would not help
        return fail(exc, transient=False)


def run_extraction_job(job_id: str, model=None, session_factory=None, sleep=time.sleep) -> dict:
    """RQ entry point: run one paper, retrying transient failures with backoff."""
    session_factory = session_factory or _default_session
    model = model or OllamaClient()
    delays = retry_delays()

    attempts = max_attempts()
    for attempt in range(attempts):
        outcome = run_once(job_id, model, session_factory, allow_retry=attempt < attempts - 1)
        if outcome["status"] != "retry":
            return outcome
        sleep(delays[min(attempt, len(delays) - 1)])
        try:
            with _transaction(session_factory) as db:
                from app.services import workflow_store as store

                store.retry(db, UUID(str(job_id)),
                            RetryWrite(expected_revision=outcome["revision"]))
        except HTTPException as exc:  # someone else retried or claimed it meanwhile
            return {"status": "skipped", "reason": str(exc.detail)}
    return outcome
