"""Issue #19: immutable audio inputs, source snapshots and completed output."""

from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import deferred

from app.database import Base


class AudioRecord(Base):
    __tablename__ = "audio_records"

    audio_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    paper_id = Column(UUID(as_uuid=True), ForeignKey("papers.paper_id"), nullable=False, index=True)
    job_id = Column(
        UUID(as_uuid=True), ForeignKey("workflow_jobs.job_id"), nullable=False, unique=True
    )
    kind = Column(Text, nullable=False)
    podcast_mode = Column(Text, nullable=True)
    source_kind = Column(Text, nullable=False)
    input_text = Column(Text, nullable=False)
    input_sha256 = Column(Text, nullable=False)
    generation = Column(JSONB, nullable=False)
    transcript = Column(Text, nullable=True)
    segments = Column(JSONB(none_as_null=True), nullable=True)
    audio_data = deferred(Column(LargeBinary, nullable=True))
    media_type = Column(Text, nullable=True)
    audio_sha256 = Column(Text, nullable=True)
    byte_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("audio_id", "paper_id", name="uq_audio_record_paper"),
        CheckConstraint("kind IN ('read_aloud', 'podcast')", name="ck_audio_kind"),
        CheckConstraint(
            "source_kind IN ('selection', 'section', 'paper')", name="ck_audio_source_kind"
        ),
        CheckConstraint(
            "(kind = 'read_aloud' AND podcast_mode IS NULL) OR "
            "(kind = 'podcast' AND length(trim(podcast_mode)) > 0 AND podcast_mode IS NOT NULL)",
            name="ck_audio_podcast_mode",
        ),
        CheckConstraint(
            "length(trim(input_text)) > 0 AND length(input_sha256) = 64", name="ck_audio_input"
        ),
        CheckConstraint(
            "(audio_data IS NULL AND transcript IS NULL AND segments IS NULL "
            "AND media_type IS NULL AND audio_sha256 IS NULL AND byte_count IS NULL "
            "AND completed_at IS NULL) OR "
            "(audio_data IS NOT NULL AND transcript IS NOT NULL AND length(trim(transcript)) > 0 "
            "AND segments IS NOT NULL AND media_type IN ('audio/wav','audio/mpeg','audio/ogg') "
            "AND audio_sha256 IS NOT NULL AND length(audio_sha256) = 64 "
            "AND byte_count IS NOT NULL AND byte_count BETWEEN 1 AND 26214400 "
            "AND byte_count = octet_length(audio_data) AND completed_at IS NOT NULL)",
            name="ck_audio_output_complete",
        ),
    )


class AudioSource(Base):
    __tablename__ = "audio_sources"

    source_record_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    audio_id = Column(UUID(as_uuid=True), nullable=False)
    paper_id = Column(UUID(as_uuid=True), nullable=False)
    passage_id = Column(UUID(as_uuid=True), nullable=False)
    position = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=False)
    source_id = Column(Text, nullable=False)
    start_offset = Column(Integer, nullable=False)
    end_offset = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    passage_sha256 = Column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["audio_id", "paper_id"],
            ["audio_records.audio_id", "audio_records.paper_id"],
            name="fk_audio_source_record",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_audio_source_passage",
        ),
        UniqueConstraint("audio_id", "position", name="uq_audio_source_position"),
        CheckConstraint(
            "position >= 0 AND page_number > 0 AND start_offset >= 0 AND end_offset > start_offset",
            name="ck_audio_source_offsets",
        ),
        CheckConstraint(
            "length(trim(text)) > 0 AND length(passage_sha256) = 64",
            name="ck_audio_source_snapshot",
        ),
    )
