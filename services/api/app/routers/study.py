"""Week 2 persistence APIs. PUT replaces editable fields; IDs stay immutable."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Note
from app.services import study_store as store
from app.study_models import ConceptGraphState, JargonEntry, SavedConcept
from app.study_schemas import (
    ConceptRead,
    ConceptWrite,
    GraphWrite,
    JargonRead,
    JargonWrite,
    KnownWrite,
    NoteRead,
    NoteWrite,
)

router = APIRouter(prefix="/papers/{paper_id}", tags=["Saved study records"])


def study_db(db: Annotated[Session, Depends(get_db)]):
    try:
        yield db
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Saved record conflicts with a database constraint.") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(503, "Study records could not be read or saved.") from exc
    except Exception:
        db.rollback()
        raise


StudyDB = Annotated[Session, Depends(study_db)]


def write_source_record(db, paper_id, payload, model, key=None, value=None):
    paper = store.require_paper(db, paper_id, lock=True)
    record = store.require_record(db, model, paper_id, key, value) if key is not None else None
    values = payload.model_dump()
    page, _ = store.source(
        db, paper, payload.passage_id, payload.page_number, getattr(payload, "quote", None)
    )
    values["page_number"] = page
    if record is None:
        record = model(paper_id=paper_id, **values)
        db.add(record)
    else:
        for field, val in values.items():
            setattr(record, field, val)
    db.commit()
    db.refresh(record)
    return store.source_record(db, record)


@router.post("/notes", response_model=NoteRead, status_code=201)
def create_note(paper_id: UUID, payload: NoteWrite, db: StudyDB):
    return write_source_record(db, paper_id, payload, Note)


@router.get("/notes", response_model=list[NoteRead])
def list_notes(
    paper_id: UUID, db: StudyDB, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    store.require_paper(db, paper_id, lock=True)
    return [
        store.source_record(db, row)
        for row in store.records(db, Note, paper_id, offset=offset, limit=limit)
    ]


@router.get("/notes/{note_id}", response_model=NoteRead)
def read_note(paper_id: UUID, note_id: UUID, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    return store.source_record(db, store.require_record(db, Note, paper_id, Note.note_id, note_id))


@router.put("/notes/{note_id}", response_model=NoteRead)
def update_note(paper_id: UUID, note_id: UUID, payload: NoteWrite, db: StudyDB):
    return write_source_record(db, paper_id, payload, Note, Note.note_id, note_id)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(paper_id: UUID, note_id: UUID, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    db.delete(store.require_record(db, Note, paper_id, Note.note_id, note_id))
    db.commit()
    return Response(status_code=204)


@router.post("/jargon", response_model=JargonRead, status_code=201)
def create_jargon(paper_id: UUID, payload: JargonWrite, db: StudyDB):
    return write_source_record(db, paper_id, payload, JargonEntry)


@router.get("/jargon", response_model=list[JargonRead])
def list_jargon(
    paper_id: UUID, db: StudyDB, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    store.require_paper(db, paper_id, lock=True)
    return [
        store.source_record(db, row)
        for row in store.records(db, JargonEntry, paper_id, offset=offset, limit=limit)
    ]


@router.get("/jargon/{jargon_id}", response_model=JargonRead)
def read_jargon(paper_id: UUID, jargon_id: UUID, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    return store.source_record(
        db, store.require_record(db, JargonEntry, paper_id, JargonEntry.jargon_id, jargon_id)
    )


@router.put("/jargon/{jargon_id}", response_model=JargonRead)
def update_jargon(paper_id: UUID, jargon_id: UUID, payload: JargonWrite, db: StudyDB):
    return write_source_record(db, paper_id, payload, JargonEntry, JargonEntry.jargon_id, jargon_id)


@router.delete("/jargon/{jargon_id}", status_code=204)
def delete_jargon(paper_id: UUID, jargon_id: UUID, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    db.delete(store.require_record(db, JargonEntry, paper_id, JargonEntry.jargon_id, jargon_id))
    db.commit()
    return Response(status_code=204)


@router.post("/concepts", response_model=ConceptRead, status_code=201)
def create_concept(paper_id: UUID, payload: ConceptWrite, db: StudyDB):
    paper = store.require_paper(db, paper_id, lock=True)
    record = store.write_concept(db, paper, payload)
    store.update_graph_membership(db, paper_id, record.concept_id)
    store.downgrade_graph_if_needed(db, paper_id)
    db.commit()
    db.refresh(record)
    return store.concept_record(db, record)


@router.get("/concepts", response_model=list[ConceptRead])
def list_concepts(
    paper_id: UUID, db: StudyDB, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    store.require_paper(db, paper_id, lock=True)
    return [
        store.concept_record(db, row)
        for row in store.records(db, SavedConcept, paper_id, offset=offset, limit=limit)
    ]


@router.get("/concepts/{concept_id}", response_model=ConceptRead)
def read_concept(paper_id: UUID, concept_id: str, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    return store.concept_record(
        db, store.require_record(db, SavedConcept, paper_id, SavedConcept.concept_id, concept_id)
    )


@router.put("/concepts/{concept_id}", response_model=ConceptRead)
def update_concept(paper_id: UUID, concept_id: str, payload: ConceptWrite, db: StudyDB):
    paper = store.require_paper(db, paper_id, lock=True)
    if payload.concept_id != concept_id:
        raise HTTPException(422, "Concept IDs are immutable; URL and body must match.")
    record = store.require_record(db, SavedConcept, paper_id, SavedConcept.concept_id, concept_id)
    store.write_concept(db, paper, payload, record)
    store.downgrade_graph_if_needed(db, paper_id)
    db.commit()
    db.refresh(record)
    return store.concept_record(db, record)


@router.put("/concepts/{concept_id}/known", response_model=ConceptRead)
def mark_known(paper_id: UUID, concept_id: str, payload: KnownWrite, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    record = store.require_record(db, SavedConcept, paper_id, SavedConcept.concept_id, concept_id)
    record.is_known = payload.is_known
    db.commit()
    db.refresh(record)
    return store.concept_record(db, record)


@router.delete("/concepts/{concept_id}", status_code=204)
def delete_concept(paper_id: UUID, concept_id: str, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    db.delete(store.require_record(db, SavedConcept, paper_id, SavedConcept.concept_id, concept_id))
    store.update_graph_membership(db, paper_id, concept_id, remove=True)
    db.flush()
    # Empty graph metadata should not survive deletion of its last concept.
    if not store.records(db, SavedConcept, paper_id, limit=1):
        state = db.get(ConceptGraphState, paper_id)
        if state is not None:
            db.delete(state)
    db.commit()
    return Response(status_code=204)


@router.put("/saved-concept-graph", response_model=GraphWrite, response_model_exclude_unset=True)
def save_graph(paper_id: UUID, payload: GraphWrite, db: StudyDB):
    paper = store.require_paper(db, paper_id, lock=True)
    store.save_graph(db, paper, payload)
    db.commit()
    return store.read_graph(db, paper_id)


@router.get("/saved-concept-graph", response_model=GraphWrite, response_model_exclude_unset=True)
def read_graph(paper_id: UUID, db: StudyDB):
    store.require_paper(db, paper_id, lock=True)
    return store.read_graph(db, paper_id)
