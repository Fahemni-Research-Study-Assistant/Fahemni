"""Week 2 saved study records; original Week 1 models remain unchanged."""

from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class JargonEntry(Base):
    __tablename__ = "jargon_entries"

    jargon_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), nullable=False, index=True)
    passage_id = Column(UUID(as_uuid=True), nullable=True)
    page_number = Column(Integer, nullable=True)
    term = Column(Text, nullable=False)
    definition = Column(Text, nullable=False)
    explanation_origin = Column(Text, nullable=False)
    quote = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_jargon_passage_same_paper",
        ),
        CheckConstraint("page_number > 0", name="ck_jargon_page_positive"),
        CheckConstraint(
            "explanation_origin IN ('paper', 'additional_background')", name="ck_jargon_origin"
        ),
        CheckConstraint(
            "explanation_origin != 'paper' OR (passage_id IS NOT NULL AND quote IS NOT NULL)",
            name="ck_jargon_paper_evidence",
        ),
        CheckConstraint(
            "length(trim(term)) > 0 AND length(trim(definition)) > 0", name="ck_jargon_text"
        ),
    )


class SavedConcept(Base):
    __tablename__ = "saved_concepts"

    record_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), nullable=False, index=True)
    concept_id = Column(Text, nullable=False)
    label = Column(Text, nullable=False)
    explanation = Column(Text, nullable=False)
    explanation_origin = Column(Text, nullable=False)
    relevance = Column(Text, nullable=False)
    relevance_score = Column(Float, nullable=True)
    is_known = Column(Boolean, nullable=False, server_default="false")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("paper_id", "concept_id", name="uq_saved_concept_key"),
        UniqueConstraint("paper_id", "record_id", name="uq_saved_concept_paper_record"),
        CheckConstraint(
            "explanation_origin IN ('paper', 'additional_background')", name="ck_concept_origin"
        ),
        CheckConstraint("relevance_score >= 0 AND relevance_score <= 1", name="ck_concept_score"),
        CheckConstraint(
            "length(trim(concept_id)) > 0 AND length(trim(label)) > 0 AND length(trim(explanation)) > 0 AND length(trim(relevance)) > 0",
            name="ck_concept_text",
        ),
    )


class ConceptEvidence(Base):
    __tablename__ = "concept_evidence"

    evidence_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), nullable=False)
    concept_record_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    passage_id = Column(UUID(as_uuid=True), nullable=False)
    page_number = Column(Integer, nullable=False)
    quote = Column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["paper_id", "concept_record_id"],
            ["saved_concepts.paper_id", "saved_concepts.record_id"],
            name="fk_evidence_concept_same_paper",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_concept_evidence_same_paper",
        ),
        CheckConstraint("page_number > 0", name="ck_evidence_page_positive"),
        CheckConstraint("length(trim(quote)) > 0", name="ck_evidence_quote"),
    )


class ConceptGraphState(Base):
    __tablename__ = "concept_graph_states"

    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), primary_key=True)
    schema_version = Column(Text, nullable=False)
    model = Column(Text, nullable=True)
    edges = Column(JSONB, nullable=False)
    learning_order = Column(JSONB, nullable=False)
    warnings = Column(JSONB, nullable=False)
