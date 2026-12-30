"""Delete a paper with everything that was made from it."""

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from app.audio_models import AudioRecord
from app.models import Job, Note, Paper, Passage
from app.services.workflow_store import now
from app.study_models import ConceptGraphState, JargonEntry, SavedConcept
from app.workflow_models import (
    BatchRun,
    CollectionPaper,
    CorrectionHistory,
    ExtractionEvidence,
    ExtractionField,
    ExtractionRecord,
    WorkflowJob,
)


def delete_paper(db, paper_id):
    """Its PDF and chat go with the paper row itself (ON DELETE CASCADE). Collections stay."""
    busy = HTTPException(
        409, "Fahemni is still working on this paper (a comparison or a recording). "
             "Try again when it is done.")
    try:
        # Never wait here: a worker holding one of these rows may be waiting for another.
        paper = db.scalar(select(Paper).where(Paper.paper_id == paper_id).with_for_update(nowait=True))
        if paper is None:
            raise HTTPException(404, "Paper not found.")
        pairs = db.execute(
            select(Job, WorkflowJob)
            .outerjoin(WorkflowJob, WorkflowJob.job_id == Job.job_id)
            .where(Job.paper_id == paper_id)
            .with_for_update(nowait=True, of=Job)
        ).all()
    except OperationalError as exc:
        raise busy from exc
    instant = now(db)
    if any(job.status == "started" and wf and wf.lease_expires_at and wf.lease_expires_at > instant
           for job, wf in pairs):
        raise busy

    job_ids = [job.job_id for job, _ in pairs]
    batch_ids = {wf.batch_id for _, wf in pairs if wf and wf.batch_id}
    fields = select(ExtractionField.field_record_id).where(ExtractionField.paper_id == paper_id)
    for model, condition in (
        (AudioRecord, AudioRecord.paper_id == paper_id),  # with its sources
        (CorrectionHistory, CorrectionHistory.field_record_id.in_(fields)),
        (ExtractionEvidence, ExtractionEvidence.paper_id == paper_id),
        (ExtractionField, ExtractionField.paper_id == paper_id),
        (ExtractionRecord, ExtractionRecord.paper_id == paper_id),
        # A waiting RQ message for a deleted job is skipped by the worker.
        (WorkflowJob, WorkflowJob.job_id.in_(job_ids)),
        (Job, Job.job_id.in_(job_ids)),
        # An extraction of only this paper would otherwise stay as an empty one.
        (BatchRun, BatchRun.batch_id.in_(batch_ids) & BatchRun.batch_id.not_in(
            select(WorkflowJob.batch_id).where(WorkflowJob.batch_id.is_not(None)))),
        (CollectionPaper, CollectionPaper.paper_id == paper_id),
        (SavedConcept, SavedConcept.paper_id == paper_id),  # with its evidence
        (ConceptGraphState, ConceptGraphState.paper_id == paper_id),
        (JargonEntry, JargonEntry.paper_id == paper_id),
        (Note, Note.paper_id == paper_id),
        (Passage, Passage.paper_id == paper_id),
        (Paper, Paper.paper_id == paper_id),
    ):
        db.execute(delete(model).where(condition).execution_options(synchronize_session=False))
