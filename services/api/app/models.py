from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from app import account_models  # noqa: F401 - papers and collections refer to users
from app.database import Base


class Paper(Base):
    __tablename__ = "papers"

    paper_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=True, index=True)
    filename = Column(Text, nullable=False)
    title = Column(Text, nullable=True)
    doi = Column(Text, nullable=True)
    arxiv_id = Column(Text, nullable=True)
    content_hash = Column(Text, nullable=True)
    page_count = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("page_count > 0", name="ck_papers_page_count_positive"),
        # One person has a paper only once; another person can add it too.
        *(
            Index(
                f"uq_papers_owner_{column}", "owner_id", column, unique=True,
                postgresql_nulls_not_distinct=True,
                postgresql_where=text(f"{column} IS NOT NULL"),
            )
            for column in ("doi", "arxiv_id", "content_hash")
        ),
    )


class Passage(Base):
    __tablename__ = "passages"

    passage_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), nullable=False)
    passage_number = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=False)
    source_id = Column(Text, nullable=False)
    text = Column(Text, nullable=False)
    section_title = Column(Text, nullable=True)
    section_type = Column(Text, nullable=True)
    start_offset = Column(Integer, nullable=True)
    end_offset = Column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint("paper_id", "passage_number", name="uq_passages_paper_number"),
        UniqueConstraint("paper_id", "passage_id", name="uq_passages_paper_id"),
        CheckConstraint("passage_number > 0", name="ck_passages_number_positive"),
        CheckConstraint("page_number > 0", name="ck_passages_page_positive"),
        CheckConstraint(
            "(start_offset IS NULL AND end_offset IS NULL) OR "
            "(start_offset IS NOT NULL AND end_offset IS NOT NULL "
            "AND start_offset >= 0 AND end_offset > start_offset)",
            name="ck_passages_offsets_valid",
        ),
    )


class Job(Base):
    __tablename__ = "jobs"

    job_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), nullable=False)
    worker_job_id = Column(Text, nullable=True)
    job_type = Column(Text, nullable=False)
    status = Column(Text, nullable=False, server_default="queued")
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'started', 'finished', 'failed')",
            name="ck_jobs_status_valid",
        ),
    )


class Note(Base):
    __tablename__ = "notes"

    note_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), nullable=False)
    passage_id = Column(UUID(as_uuid=True), nullable=True)
    page_number = Column(Integer, nullable=True)
    text = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_notes_passage_same_paper",
        ),
        CheckConstraint("page_number > 0", name="ck_notes_page_positive"),
    )