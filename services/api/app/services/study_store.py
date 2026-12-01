"""Paper-scoped study records with checked provenance and atomic graph saves."""

import re

from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models import Paper, Passage
from app.study_models import ConceptEvidence, ConceptGraphState, SavedConcept


def require_paper(db, paper_id, *, lock=False):
    statement = select(Paper).where(Paper.paper_id == paper_id)
    if lock:
        # Coordinate study requests for a paper, including whole-graph replacement.
        statement = statement.with_for_update()
    paper = db.scalar(statement)
    if paper is None:
        raise HTTPException(404, "Paper not found.")
    return paper


def require_record(db, model, paper_id, key, value):
    record = db.scalar(select(model).where(model.paper_id == paper_id, key == value))
    if record is None:
        raise HTTPException(404, "Saved record not found in this paper.")
    return record


def records(db, model, paper_id, *, offset=0, limit=100):
    return db.scalars(
        select(model)
        .where(model.paper_id == paper_id)
        .order_by(model.created_at, model.__table__.primary_key.columns.values()[0])
        .offset(offset)
        .limit(limit)
    ).all()


def source(db, paper, passage_id=None, page_number=None, quote=None):
    if page_number is not None and page_number > paper.page_count:
        raise HTTPException(422, "Page number exceeds this paper's page count.")
    if passage_id is None:
        return page_number, None
    passage = db.scalar(
        select(Passage).where(Passage.paper_id == paper.paper_id, Passage.passage_id == passage_id)
    )
    if passage is None:
        raise HTTPException(422, "Passage does not belong to this paper.")
    if page_number is not None and page_number != passage.page_number:
        raise HTTPException(422, "Page number does not match the passage.")
    if quote is not None:
        def compact(value):
            return re.sub(r"\s+", " ", value).strip()

        if compact(quote) not in compact(passage.text):
            raise HTTPException(422, "Quote was not found in the referenced passage.")
    return passage.page_number, passage.source_id


def source_record(db, record):
    result = {column.name: getattr(record, column.name) for column in record.__table__.columns}
    passage = db.get(Passage, record.passage_id) if record.passage_id else None
    result["source_id"] = passage.source_id if passage else None
    return result


def validate_evidence(db, paper, evidence):
    for item in evidence:
        if item.paper_id != paper.paper_id:
            raise HTTPException(422, "Concept evidence belongs to another paper.")
        source(db, paper, item.passage_id, item.page, item.quote)


def write_concept(db, paper, payload, record=None):
    validate_evidence(db, paper, payload.evidence)
    values = payload.model_dump(exclude={"evidence"})
    if record is None:
        record = SavedConcept(paper_id=paper.paper_id, **values)
        db.add(record)
        db.flush()
    else:
        for key, value in values.items():
            setattr(record, key, value)
        db.execute(
            delete(ConceptEvidence).where(ConceptEvidence.concept_record_id == record.record_id)
        )
    for item in payload.evidence:
        db.add(
            ConceptEvidence(
                paper_id=paper.paper_id,
                concept_record_id=record.record_id,
                passage_id=item.passage_id,
                page_number=item.page,
                quote=item.quote,
            )
        )
    db.flush()
    return record


def concept_record(db, record):
    result = {column.name: getattr(record, column.name) for column in record.__table__.columns}
    evidence = db.scalars(
        select(ConceptEvidence)
        .where(ConceptEvidence.concept_record_id == record.record_id)
        .order_by(ConceptEvidence.page_number, ConceptEvidence.evidence_id)
    ).all()
    result["evidence"] = [
        {
            "paper_id": item.paper_id,
            "passage_id": item.passage_id,
            "page": item.page_number,
            "quote": item.quote,
        }
        for item in evidence
    ]
    return result


def update_graph_membership(db, paper_id, concept_id, *, remove=False):
    state = db.get(ConceptGraphState, paper_id)
    if state is None:
        return
    if remove:
        state.learning_order = [key for key in state.learning_order if key != concept_id]
        state.edges = [
            edge
            for edge in state.edges
            if concept_id not in (edge["prerequisite_id"], edge["dependent_id"])
        ]
    elif concept_id not in state.learning_order:
        state.learning_order = [*state.learning_order, concept_id]


def downgrade_graph_if_needed(db, paper_id):
    state = db.get(ConceptGraphState, paper_id)
    if (
        state is not None
        and state.schema_version == "1.1"
        and db.scalar(
            select(SavedConcept.record_id)
            .where(SavedConcept.paper_id == paper_id, SavedConcept.relevance_score.is_(None))
            .limit(1)
        )
        is not None
    ):
        # An individually saved 1.0 concept cannot be emitted as a 1.1 graph.
        state.schema_version = "1.0"
        state.model = None
        state.warnings = []


def save_graph(db, paper, graph):
    if graph.paper_id != paper.paper_id:
        raise HTTPException(422, "URL paper and graph paper must match.")
    # Validate every source before changing records; the enclosing transaction
    # also rolls back on database failure. Existing known markers survive upserts.
    for concept in graph.concepts:
        validate_evidence(db, paper, concept.evidence)
    old = {
        item.concept_id: item
        for item in db.scalars(
            select(SavedConcept).where(SavedConcept.paper_id == paper.paper_id)
        ).all()
    }
    keep = {item.concept_id for item in graph.concepts}
    for key, item in old.items():
        if key not in keep:
            db.delete(item)
    db.flush()
    for item in graph.concepts:
        write_concept(db, paper, item, old.get(item.concept_id))
    state = db.get(ConceptGraphState, paper.paper_id)
    if state is None:
        state = ConceptGraphState(paper_id=paper.paper_id)
        db.add(state)
    state.schema_version = graph.schema_version
    state.model = graph.model
    state.edges = [item.model_dump() for item in graph.edges]
    state.learning_order = graph.learning_order
    state.warnings = graph.warnings
    db.flush()


def read_graph(db, paper_id):
    state = db.get(ConceptGraphState, paper_id)
    concepts = db.scalars(
        select(SavedConcept)
        .where(SavedConcept.paper_id == paper_id)
        .order_by(SavedConcept.created_at, SavedConcept.concept_id)
    ).all()
    if not concepts:
        raise HTTPException(404, "No saved concepts for this paper.")
    version = state.schema_version if state else "1.0"
    by_id = {item.concept_id: item for item in concepts}
    order = state.learning_order if state else list(by_id)
    output = []
    for key in order:
        row = concept_record(db, by_id[key])
        item = {
            name: row[name]
            for name in (
                "concept_id",
                "label",
                "explanation",
                "explanation_origin",
                "relevance",
                "evidence",
            )
        }
        if version == "1.1":
            item["relevance_score"] = row["relevance_score"]
        output.append(item)
    graph = {
        "schema_version": version,
        "paper_id": str(paper_id),
        "concepts": output,
        "edges": state.edges if state else [],
        "learning_order": order,
    }
    if version == "1.1":
        graph.update(model=state.model, warnings=state.warnings)
    return graph
