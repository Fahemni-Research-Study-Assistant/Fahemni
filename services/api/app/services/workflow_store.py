"""Transactional storage. No model calls, RQ dispatch or external HTTP inside a transaction."""

import hashlib
import json
import re
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import OperationalError

from app.models import Job, Paper
from app.services.study_store import source
from app.workflow_models import (
    BatchRun,
    Collection,
    CollectionPaper,
    CorrectionHistory,
    ExtractionEvidence,
    ExtractionField,
    ExtractionRecord,
    WorkflowJob,
)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    ).hexdigest()


def columns(row, exclude=()):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name not in exclude}


def require(db, model, key, *, lock=False):
    statement = select(model).where(next(iter(model.__table__.primary_key.columns)) == key)
    if lock:
        statement = statement.with_for_update()
    row = db.scalar(statement)
    if row is None:
        raise HTTPException(404, "Record not found.")
    return row


def require_collection(db, collection_id):
    return require(db, Collection, collection_id, lock=True)


def delete_collection_with_results(db, collection_id):
    """Erase a collection with its results, corrections and job history. Papers are kept."""
    collection = require_collection(db, collection_id)
    batches = select(BatchRun.batch_id).where(BatchRun.collection_id == collection_id)
    busy = HTTPException(409, "A paper in this collection is being read. Try again when it is done.")
    try:
        # A worker locks its job before the collection, so waiting here could deadlock.
        pairs = db.execute(
            select(Job, WorkflowJob)
            .join(WorkflowJob, Job.job_id == WorkflowJob.job_id)
            .where(
                or_(WorkflowJob.collection_id == collection_id, WorkflowJob.batch_id.in_(batches))
            )
            .with_for_update(nowait=True)
        ).all()
    except OperationalError as exc:
        raise busy from exc
    instant = now(db)
    if any(
        job.status == "started" and wf.lease_expires_at and wf.lease_expires_at > instant
        for job, wf in pairs
    ):
        raise busy

    job_ids = [job.job_id for job, _ in pairs]
    records = select(ExtractionRecord.extraction_id).where(
        ExtractionRecord.collection_id == collection_id
    )
    fields = select(ExtractionField.field_record_id).where(
        ExtractionField.extraction_id.in_(records)
    )
    for model, condition in (
        (CorrectionHistory, CorrectionHistory.field_record_id.in_(fields)),
        (ExtractionEvidence, ExtractionEvidence.field_record_id.in_(fields)),
        (ExtractionField, ExtractionField.extraction_id.in_(records)),
        (ExtractionRecord, ExtractionRecord.collection_id == collection_id),
        # A waiting RQ message for a deleted job is skipped by the worker.
        (WorkflowJob, WorkflowJob.job_id.in_(job_ids)),
        (Job, Job.job_id.in_(job_ids)),
        (BatchRun, BatchRun.collection_id == collection_id),
        (CollectionPaper, CollectionPaper.collection_id == collection_id),
    ):
        db.execute(delete(model).where(condition).execution_options(synchronize_session=False))
    db.delete(collection)
    db.flush()


def require_member(db, collection_id, paper_id):
    if db.get(CollectionPaper, (collection_id, paper_id)) is None:
        raise HTTPException(422, "Paper must be a member of this collection.")
    return require(db, Paper, paper_id)


def add_members(db, collection_id, payload):
    require_collection(db, collection_id)
    for paper_id in payload.paper_ids:
        require(db, Paper, paper_id)
    for paper_id in payload.paper_ids:
        if db.get(CollectionPaper, (collection_id, paper_id)) is None:
            db.add(CollectionPaper(collection_id=collection_id, paper_id=paper_id))
    db.flush()


def validate_fields(db, paper, fields):
    for field in fields:
        for evidence in field.evidence:
            if evidence.paper_id != paper.paper_id:
                raise HTTPException(422, "Extraction evidence belongs to another paper.")
            source(db, paper, evidence.passage_id, evidence.page, evidence.quote)


def evidence_dict(db, field):
    rows = db.scalars(
        select(ExtractionEvidence)
        .where(ExtractionEvidence.field_record_id == field.field_record_id)
        .order_by(ExtractionEvidence.page, ExtractionEvidence.passage_id, ExtractionEvidence.quote)
    ).all()
    return [
        {
            "paper_id": str(row.paper_id),
            "passage_id": str(row.passage_id),
            "page": row.page,
            "quote": row.quote,
        }
        for row in rows
    ]


def field_dict(db, field):
    return {**columns(field), "evidence": evidence_dict(db, field)}


def extraction_dict(db, record):
    fields = db.scalars(
        select(ExtractionField)
        .where(ExtractionField.extraction_id == record.extraction_id)
        .order_by(ExtractionField.field_id)
    ).all()
    return {
        **columns(record, exclude=("input_sha256",)),
        "fields": [field_dict(db, f) for f in fields],
    }


def save_evidence(db, field, evidence):
    for item in evidence:
        db.add(
            ExtractionEvidence(
                field_record_id=field.field_record_id,
                paper_id=field.paper_id,
                passage_id=item.passage_id,
                page=item.page,
                quote=item.quote,
            )
        )


def save_extraction(db, collection_id, payload):
    # Collection lock also coordinates corrections with an idempotent worker replay.
    require_collection(db, collection_id)
    paper = require_member(db, collection_id, payload.paper_id)
    fingerprint = digest(payload.model_dump(mode="json"))
    old = db.scalar(
        select(ExtractionRecord).where(
            ExtractionRecord.collection_id == collection_id,
            ExtractionRecord.paper_id == paper.paper_id,
        )
    )
    if old is not None:
        if old.input_sha256 != fingerprint:
            raise HTTPException(
                409,
                "An extraction already exists. Correct fields explicitly; do not overwrite reviewed data.",
            )
        return old
    validate_fields(db, paper, payload.fields)
    record = ExtractionRecord(
        collection_id=collection_id,
        paper_id=paper.paper_id,
        schema_version=payload.schema_version,
        model=payload.model,
        prompt_version=payload.prompt_version,
        input_sha256=fingerprint,
    )
    db.add(record)
    db.flush()
    for item in payload.fields:
        field = ExtractionField(
            extraction_id=record.extraction_id,
            paper_id=paper.paper_id,
            **item.model_dump(exclude={"evidence"}),
            original=item.model_dump(mode="json"),
        )
        db.add(field)
        db.flush()
        save_evidence(db, field, item.evidence)
    db.flush()
    return record


def correct_field(db, extraction_id, field_record_id, payload):
    record = require(db, ExtractionRecord, extraction_id)
    require_collection(db, record.collection_id)
    # A correction may have committed while this request waited for the lock.
    # Refresh the aggregate revision before incrementing it.
    db.refresh(record)
    field = require(db, ExtractionField, field_record_id, lock=True)
    if field.extraction_id != extraction_id:
        raise HTTPException(404, "Field not found in this extraction.")
    if field.field_id != payload.field_id:
        raise HTTPException(422, "Field IDs are immutable.")
    if field.version != payload.expected_version:
        raise HTTPException(409, "Field changed. Reload its current version before editing.")
    validate_fields(db, require(db, Paper, record.paper_id), [payload])

    def state():
        return {
            **{
                key: getattr(field, key)
                for key in ("field_id", "status", "value", "reason", "review_state", "version")
            },
            "evidence": evidence_dict(db, field),
        }

    before = state()
    for name in ("status", "value", "reason", "review_state"):
        setattr(field, name, getattr(payload, name))
    field.version += 1
    record.revision += 1
    db.execute(
        delete(ExtractionEvidence).where(
            ExtractionEvidence.field_record_id == field.field_record_id
        )
    )
    save_evidence(db, field, payload.evidence)
    db.flush()
    db.add(
        CorrectionHistory(
            field_record_id=field.field_record_id,
            version=field.version,
            before=before,
            after=state(),
            change_reason=payload.change_reason,
            actor=payload.actor,
        )
    )
    db.flush()
    return field


def new_job(db, paper_id, kind, request_key, request_sha256, *, collection_id=None, batch_id=None):
    job = Job(paper_id=paper_id, job_type=kind)
    db.add(job)
    db.flush()
    workflow = WorkflowJob(
        job_id=job.job_id,
        collection_id=collection_id,
        batch_id=batch_id,
        request_key=request_key,
        request_sha256=request_sha256,
    )
    db.add(workflow)
    db.flush()
    return job, workflow


def job_pair(db, job_id):
    workflow = require(db, WorkflowJob, job_id, lock=True)
    return require(db, Job, job_id, lock=True), workflow


def requested_fields(db, workflow, *, required=False):
    batch = db.get(BatchRun, workflow.batch_id) if workflow.batch_id else None
    fields = batch.fields if batch is not None else None
    if required and not fields:
        raise HTTPException(
            409,
            "Batch has no saved requested fields. Create a new batch with fields and a new request_key; existing history is retained.",
        )
    return fields


def validate_requested_output(fields, extraction):
    wanted = {item["field_id"] for item in fields}
    found = set()
    for item in extraction.fields:
        if item.field_id in wanted:
            role = item.field_id
        else:
            match = re.fullmatch(r"exp[1-9]\d*\.(.+)", item.field_id)
            role = match.group(1) if match else None
        if role not in wanted:
            raise HTTPException(
                422, f"Extracted field '{item.field_id}' was not requested by this batch."
            )
        found.add(role)
    if wanted - found:
        raise HTTPException(
            422,
            "Missing requested roles: "
            + ", ".join(sorted(wanted - found))
            + ". Use an explicit unreported/review status when no supported value is available.",
        )


def stop_batch(db, batch):
    """Forget the papers of a batch that nobody is reading. Returns their paper IDs.

    A paper that is being read is left alone, and so are finished and failed ones. The
    others have no result, so without their job they can be read again or removed. An
    RQ message for a deleted job is skipped by the worker.
    """
    waiting = db.execute(
        select(Job.job_id, Job.paper_id)
        .join(WorkflowJob, Job.job_id == WorkflowJob.job_id)
        .where(
            WorkflowJob.batch_id == batch.batch_id,
            or_(
                Job.status == "queued",
                # Its worker died.
                (Job.status == "started") & (WorkflowJob.lease_expires_at <= now(db)),
            ),
        )
        .order_by(Job.job_id)
        # A locked job is being claimed at this moment. Waiting for it could deadlock.
        .with_for_update(skip_locked=True)
    ).all()
    job_ids = [job_id for job_id, _ in waiting]
    for model in (WorkflowJob, Job):
        db.execute(
            delete(model)
            .where(model.job_id.in_(job_ids))
            .execution_options(synchronize_session=False)
        )
    if db.scalar(select(WorkflowJob.job_id).where(WorkflowJob.batch_id == batch.batch_id).limit(1)) is None:
        db.delete(batch)  # nothing of it is left
    db.flush()
    return [paper_id for _, paper_id in waiting]


def job_dict(db, job, workflow, *, token=False):
    value = {
        **columns(job),
        **columns(workflow, exclude=("owner_token", "completion_sha256", "request_sha256")),
        "fields": requested_fields(db, workflow),
    }
    if token:
        value["owner_token"] = workflow.owner_token
    return value


def create_batch(db, collection_id, payload):
    require_collection(db, collection_id)
    fingerprint = digest({"collection_id": str(collection_id), **payload.model_dump(mode="json")})
    old = db.scalar(select(BatchRun).where(BatchRun.request_key == payload.request_key))
    if old is not None:
        if old.request_sha256 != fingerprint:
            raise HTTPException(409, "Request key was already used for a different batch.")
        return old
    for paper_id in payload.paper_ids:
        require_member(db, collection_id, paper_id)
    batch = BatchRun(
        collection_id=collection_id,
        request_key=payload.request_key,
        request_sha256=fingerprint,
        fields=[item.model_dump() for item in payload.fields],
    )
    db.add(batch)
    db.flush()
    for paper_id in payload.paper_ids:
        new_job(
            db,
            paper_id,
            "extraction",
            f"batch:{batch.batch_id}:{paper_id}",
            fingerprint,
            collection_id=collection_id,
            batch_id=batch.batch_id,
        )
    return batch


def batch_dict(db, batch):
    pairs = db.execute(
        select(Job, WorkflowJob)
        .join(WorkflowJob, Job.job_id == WorkflowJob.job_id)
        .where(WorkflowJob.batch_id == batch.batch_id)
        .order_by(Job.created_at, Job.job_id)
    ).all()
    counts = {key: 0 for key in ("queued", "started", "finished", "failed")}
    for job, _ in pairs:
        counts[job.status] += 1
    return {
        **columns(batch, exclude=("request_sha256",)),
        "total": len(pairs),
        "counts": counts,
        "jobs": [job_dict(db, job, state) for job, state in pairs],
    }


def now(db):
    return db.scalar(select(func.clock_timestamp()))


def claim(db, job_id, payload):
    job, workflow = job_pair(db, job_id)
    if job.job_type == "extraction":
        requested_fields(db, workflow, required=True)
    instant = now(db)
    if job.status != "queued" and not (
        job.status == "started" and workflow.lease_expires_at <= instant
    ):
        raise HTTPException(409, "Job is not queued and has no expired lease to reclaim.")
    job.status = "started"
    job.worker_job_id = payload.worker_job_id
    job.started_at = instant
    job.finished_at = None
    job.error_message = None
    workflow.owner_token = uuid4()
    workflow.lease_expires_at = instant + timedelta(seconds=payload.lease_seconds)
    workflow.attempts += 1
    workflow.revision += 1
    db.flush()
    return job, workflow


def owned(db, job, workflow, payload):
    if (
        job.status != "started"
        or workflow.owner_token != payload.owner_token
        or workflow.lease_expires_at <= now(db)
    ):
        raise HTTPException(409, "Lease expired, job inactive, or worker ownership changed.")
    if workflow.revision != payload.expected_revision:
        raise HTTPException(409, "Stale job revision. Reload or reclaim before writing.")


def checkpoint(db, job_id, payload):
    job, workflow = job_pair(db, job_id)
    owned(db, job, workflow, payload)
    workflow.cursor = payload.cursor
    workflow.revision += 1
    workflow.lease_expires_at = now(db) + timedelta(seconds=payload.lease_seconds)
    db.flush()
    return job, workflow


def completion_replay(job, workflow, payload, fingerprint):
    if job.status != "finished":
        return False
    if workflow.owner_token == payload.owner_token and workflow.completion_sha256 == fingerprint:
        return True
    raise HTTPException(409, "Completed job cannot be replaced by a different result.")


def finish(db, job, workflow, fingerprint, result):
    job.status = "finished"
    job.finished_at = now(db)
    job.error_message = None
    workflow.result = result
    workflow.completion_sha256 = fingerprint
    workflow.revision += 1
    db.flush()


def complete_extraction(db, job_id, payload):
    job, workflow = job_pair(db, job_id)
    if job.job_type != "extraction" or workflow.collection_id is None:
        raise HTTPException(409, "This is not an extraction job.")
    fingerprint = digest(payload.model_dump(mode="json"))
    if completion_replay(job, workflow, payload, fingerprint):
        return job, workflow
    owned(db, job, workflow, payload)
    if job.paper_id != payload.extraction.paper_id:
        raise HTTPException(422, "Result belongs to another paper.")
    validate_requested_output(requested_fields(db, workflow, required=True), payload.extraction)
    record = save_extraction(db, workflow.collection_id, payload.extraction)
    finish(
        db,
        job,
        workflow,
        fingerprint,
        {"kind": "extraction", "extraction_id": str(record.extraction_id)},
    )
    return job, workflow


def fail(db, job_id, payload):
    job, workflow = job_pair(db, job_id)
    owned(db, job, workflow, payload)
    job.status = "failed"
    job.error_message = payload.error_message
    job.finished_at = now(db)
    workflow.revision += 1
    db.flush()
    return job, workflow


def retry(db, job_id, payload):
    job, workflow = job_pair(db, job_id)
    if job.job_type == "extraction":
        requested_fields(db, workflow, required=True)
    if job.status != "failed" or workflow.revision != payload.expected_revision:
        raise HTTPException(409, "Retry requires the current revision of a failed job.")
    job.status = "queued"
    job.started_at = None
    job.finished_at = None
    job.error_message = None
    workflow.owner_token = None
    workflow.lease_expires_at = None
    workflow.revision += 1
    db.flush()
    return job, workflow
