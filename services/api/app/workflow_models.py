"""Week 3 durable records; extends the original jobs without replacing them."""

from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class Collection(Base):
    __tablename__ = "collections"
    collection_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True, index=True)
    name = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CollectionPaper(Base):
    __tablename__ = "collection_papers"
    collection_id = Column(
        UUID(as_uuid=True), ForeignKey("collections.collection_id"), primary_key=True
    )
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), primary_key=True)
    added_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ExtractionRecord(Base):
    __tablename__ = "extraction_records"
    extraction_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    collection_id = Column(UUID(as_uuid=True), nullable=False)
    paper_id = Column(UUID(as_uuid=True), nullable=False)
    schema_version = Column(Text, nullable=False)
    model = Column(Text, nullable=True)
    prompt_version = Column(Text, nullable=True)
    input_sha256 = Column(Text, nullable=False)
    revision = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "paper_id"],
            ["collection_papers.collection_id", "collection_papers.paper_id"],
            name="fk_extraction_member",
        ),
        UniqueConstraint("collection_id", "paper_id", name="uq_collection_extraction"),
        UniqueConstraint("extraction_id", "paper_id", name="uq_extraction_paper"),
    )


class ExtractionField(Base):
    __tablename__ = "extraction_fields"
    field_record_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    extraction_id = Column(UUID(as_uuid=True), nullable=False)
    paper_id = Column(UUID(as_uuid=True), nullable=False)
    field_id = Column(Text, nullable=False)
    status = Column(Text, nullable=False)
    value = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    review_state = Column(Text, nullable=False, default="unreviewed")
    version = Column(Integer, nullable=False, default=1)
    original = Column(JSONB, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(
            ["extraction_id", "paper_id"],
            ["extraction_records.extraction_id", "extraction_records.paper_id"],
            name="fk_field_extraction_paper",
        ),
        UniqueConstraint("extraction_id", "field_id", name="uq_extraction_field"),
        UniqueConstraint("field_record_id", "paper_id", name="uq_field_paper"),
        CheckConstraint(
            "status IN ('reported','not_reported','not_applicable','needs_review')",
            name="ck_field_status",
        ),
        CheckConstraint(
            "(status = 'reported' AND value IS NOT NULL) OR (status != 'reported' AND value IS NULL AND reason IS NOT NULL)",
            name="ck_field_value_status",
        ),
        CheckConstraint(
            "review_state IN ('unreviewed','accepted','corrected')", name="ck_field_review"
        ),
        CheckConstraint("version > 0", name="ck_field_version"),
    )


class ExtractionEvidence(Base):
    __tablename__ = "extraction_evidence"
    evidence_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    field_record_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    paper_id = Column(UUID(as_uuid=True), nullable=False)
    passage_id = Column(UUID(as_uuid=True), nullable=False)
    page = Column(Integer, nullable=False)
    quote = Column(Text, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(
            ["field_record_id", "paper_id"],
            ["extraction_fields.field_record_id", "extraction_fields.paper_id"],
            name="fk_extraction_evidence_field",
        ),
        ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_extraction_evidence_source",
        ),
        CheckConstraint("page > 0", name="ck_extraction_evidence_page"),
    )


class CorrectionHistory(Base):
    __tablename__ = "correction_history"
    correction_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    field_record_id = Column(
        UUID(as_uuid=True),
        ForeignKey("extraction_fields.field_record_id"),
        nullable=False,
        index=True,
    )
    version = Column(Integer, nullable=False)
    before = Column(JSONB, nullable=False)
    after = Column(JSONB, nullable=False)
    change_reason = Column(Text, nullable=False)
    actor = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("field_record_id", "version", name="uq_correction_version"),)


class BatchRun(Base):
    __tablename__ = "batch_runs"
    batch_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    collection_id = Column(
        UUID(as_uuid=True), ForeignKey("collections.collection_id"), nullable=False, index=True
    )
    request_key = Column(Text, nullable=False, unique=True)
    request_sha256 = Column(Text, nullable=False)
    # NULL identifies an older batch whose requested fields were never saved.
    fields = Column(JSONB(none_as_null=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "CASE WHEN fields IS NULL THEN true "
            "WHEN jsonb_typeof(fields) = 'array' "
            "THEN jsonb_array_length(fields) BETWEEN 1 AND 200 ELSE false END",
            name="ck_batch_requested_fields",
        ).ddl_if(dialect="postgresql"),
    )


class WorkflowJob(Base):
    __tablename__ = "workflow_jobs"
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.job_id"), primary_key=True)
    batch_id = Column(
        UUID(as_uuid=True), ForeignKey("batch_runs.batch_id"), nullable=True, index=True
    )
    collection_id = Column(
        UUID(as_uuid=True), ForeignKey("collections.collection_id"), nullable=True
    )
    request_key = Column(Text, nullable=False, unique=True)
    request_sha256 = Column(Text, nullable=False)
    revision = Column(Integer, nullable=False, default=0)
    cursor = Column(JSONB, nullable=False, default=dict)
    owner_token = Column(UUID(as_uuid=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    result = Column(JSONB, nullable=True)
    completion_sha256 = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    __table_args__ = (
        CheckConstraint("revision >= 0 AND attempts >= 0", name="ck_workflow_counters"),
        CheckConstraint(
            "(owner_token IS NULL) = (lease_expires_at IS NULL)", name="ck_workflow_lease_pair"
        ),
    )
