"""Persistence interfaces for Salma's Week 3 database workstream."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import select

from app.accounts import CurrentUser, require_own_papers
from app.models import Job
from app.routers.study import StudyDB
from app.services import workflow_store as store
from app.workflow_models import (
    BatchRun,
    Collection,
    CollectionPaper,
    CorrectionHistory,
    ExtractionField,
    ExtractionRecord,
    WorkflowJob,
)
from app.workflow_schemas import (
    BatchWrite,
    CheckpointWrite,
    ClaimWrite,
    CollectionWrite,
    CorrectionWrite,
    ExtractionComplete,
    ExtractionWrite,
    FailWrite,
    MembersWrite,
    RetryWrite,
)

router = APIRouter(tags=["Collections, extractions and checkpoints"])


def collection_columns(record):
    return store.columns(record, exclude=("owner_id",))


@router.post("/collections", status_code=201)
def create_collection(payload: CollectionWrite, db: StudyDB, user: CurrentUser):
    record = Collection(**payload.model_dump(), owner_id=user.user_id)
    db.add(record)
    db.flush()
    result = collection_columns(record)
    db.commit()
    return result


@router.get("/collections")
def list_collections(
    db: StudyDB, user: CurrentUser, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    return [
        collection_columns(row)
        for row in db.scalars(
            select(Collection)
            .where(Collection.owner_id == user.user_id)
            .order_by(Collection.created_at, Collection.collection_id)
            .offset(offset)
            .limit(limit)
        )
    ]


def collection_dict(db, record):
    rows = db.scalars(
        select(CollectionPaper)
        .where(CollectionPaper.collection_id == record.collection_id)
        .order_by(CollectionPaper.paper_id)
    ).all()
    return {**collection_columns(record), "paper_ids": [row.paper_id for row in rows]}


@router.get("/collections/{collection_id}")
def read_collection(collection_id: UUID, db: StudyDB):
    return collection_dict(db, store.require_collection(db, collection_id))


@router.put("/collections/{collection_id}")
def update_collection(collection_id: UUID, payload: CollectionWrite, db: StudyDB):
    record = store.require_collection(db, collection_id)
    for key, value in payload.model_dump().items():
        setattr(record, key, value)
    db.flush()
    result = collection_dict(db, record)
    db.commit()
    return result


@router.delete("/collections/{collection_id}", status_code=204)
def delete_collection(collection_id: UUID, db: StudyDB, include_results: bool = False):
    if include_results:
        store.delete_collection_with_results(db, collection_id)
        db.commit()
        return Response(status_code=204)
    record = store.require_collection(db, collection_id)
    if (
        db.scalar(
            select(CollectionPaper).where(CollectionPaper.collection_id == collection_id).limit(1)
        )
        is not None
        or db.scalar(select(BatchRun).where(BatchRun.collection_id == collection_id).limit(1))
        is not None
    ):
        raise HTTPException(
            409, "Only empty collections without saved job/history records can be deleted."
        )
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@router.post("/collections/{collection_id}/papers")
def add_papers(collection_id: UUID, payload: MembersWrite, db: StudyDB, user: CurrentUser):
    require_own_papers(db, user, payload.paper_ids)
    store.add_members(db, collection_id, payload)
    result = collection_dict(db, store.require_collection(db, collection_id))
    db.commit()
    return result


@router.delete("/collections/{collection_id}/papers/{paper_id}", status_code=204)
def remove_paper(collection_id: UUID, paper_id: UUID, db: StudyDB):
    store.require_collection(db, collection_id)
    member = db.get(CollectionPaper, (collection_id, paper_id))
    if member is None:
        raise HTTPException(404, "Collection member not found.")
    has_extraction = db.scalar(
        select(ExtractionRecord.extraction_id)
        .where(
            ExtractionRecord.collection_id == collection_id, ExtractionRecord.paper_id == paper_id
        )
        .limit(1)
    )
    has_job = db.scalar(
        select(WorkflowJob.job_id)
        .join(Job, Job.job_id == WorkflowJob.job_id)
        .where(WorkflowJob.collection_id == collection_id, Job.paper_id == paper_id)
        .limit(1)
    )
    if has_extraction or has_job:
        raise HTTPException(
            409, "Member has saved results or job history; retain it for provenance."
        )
    db.delete(member)
    db.commit()
    return Response(status_code=204)


@router.post("/collections/{collection_id}/extractions", status_code=201)
def save_extraction(collection_id: UUID, payload: ExtractionWrite, db: StudyDB):
    record = store.save_extraction(db, collection_id, payload)
    result = store.extraction_dict(db, record)
    db.commit()
    return result


@router.get("/collections/{collection_id}/extractions")
def list_extractions(
    collection_id: UUID,
    db: StudyDB,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    store.require_collection(db, collection_id)
    rows = db.scalars(
        select(ExtractionRecord)
        .where(ExtractionRecord.collection_id == collection_id)
        .order_by(ExtractionRecord.created_at, ExtractionRecord.extraction_id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [store.extraction_dict(db, row) for row in rows]


@router.get("/extractions/{extraction_id}")
def read_extraction(extraction_id: UUID, db: StudyDB):
    record = store.require(db, ExtractionRecord, extraction_id)
    store.require_collection(db, record.collection_id)
    db.refresh(record)
    return store.extraction_dict(db, record)


@router.put("/extractions/{extraction_id}/fields/{field_record_id}")
def correct_field(
    extraction_id: UUID, field_record_id: UUID, payload: CorrectionWrite, db: StudyDB
):
    field = store.correct_field(db, extraction_id, field_record_id, payload)
    result = store.field_dict(db, field)
    db.commit()
    return result


@router.get("/extractions/{extraction_id}/fields/{field_record_id}/history")
def field_history(
    extraction_id: UUID,
    field_record_id: UUID,
    db: StudyDB,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    record = store.require(db, ExtractionRecord, extraction_id)
    store.require_collection(db, record.collection_id)
    field = store.require(db, ExtractionField, field_record_id)
    if field.extraction_id != extraction_id:
        raise HTTPException(404, "Field not found in this extraction.")
    return [
        store.columns(row)
        for row in db.scalars(
            select(CorrectionHistory)
            .where(CorrectionHistory.field_record_id == field_record_id)
            .order_by(CorrectionHistory.version)
            .offset(offset)
            .limit(limit)
        )
    ]


@router.post("/collections/{collection_id}/batches", status_code=201)
def create_batch(collection_id: UUID, payload: BatchWrite, db: StudyDB):
    record = store.create_batch(db, collection_id, payload)
    result = store.batch_dict(db, record)
    db.commit()
    return result


@router.get("/collections/{collection_id}/batches/{batch_id}")
def read_batch(collection_id: UUID, batch_id: UUID, db: StudyDB):
    store.require_collection(db, collection_id)
    record = store.require(db, BatchRun, batch_id)
    if record.collection_id != collection_id:
        raise HTTPException(404, "Batch does not belong to this collection.")
    return store.batch_dict(db, record)


@router.get("/workflow-jobs/{job_id}")
def read_job(job_id: UUID, db: StudyDB):
    return store.job_dict(db, *store.job_pair(db, job_id))


def job_result(db, pair, *, token=False):
    result = store.job_dict(db, *pair, token=token)
    db.commit()
    return result


@router.post("/workflow-jobs/{job_id}/claim")
def claim_job(job_id: UUID, payload: ClaimWrite, db: StudyDB):
    return job_result(db, store.claim(db, job_id, payload), token=True)


@router.put("/workflow-jobs/{job_id}/checkpoint")
def checkpoint_job(job_id: UUID, payload: CheckpointWrite, db: StudyDB):
    return job_result(db, store.checkpoint(db, job_id, payload))


@router.post("/workflow-jobs/{job_id}/complete-extraction")
def complete_extraction(job_id: UUID, payload: ExtractionComplete, db: StudyDB):
    return job_result(db, store.complete_extraction(db, job_id, payload))


@router.post("/workflow-jobs/{job_id}/fail")
def fail_job(job_id: UUID, payload: FailWrite, db: StudyDB):
    return job_result(db, store.fail(db, job_id, payload))


@router.post("/workflow-jobs/{job_id}/retry")
def retry_job(job_id: UUID, payload: RetryWrite, db: StudyDB):
    return job_result(db, store.retry(db, job_id, payload))
