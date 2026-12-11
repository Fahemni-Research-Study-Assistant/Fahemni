"""Persist source-linked audio, transcripts and durable job association.

Revision ID: a4190c190004
Revises: f3140b190003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a4190c190004"
down_revision = "f3140b190003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "audio_records",
        sa.Column("audio_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "paper_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("papers.paper_id"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workflow_jobs.job_id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("podcast_mode", sa.Text()),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column("input_sha256", sa.Text(), nullable=False),
        sa.Column("generation", postgresql.JSONB(), nullable=False),
        sa.Column("transcript", sa.Text()),
        sa.Column("segments", postgresql.JSONB(none_as_null=True)),
        sa.Column("audio_data", sa.LargeBinary()),
        sa.Column("media_type", sa.Text()),
        sa.Column("audio_sha256", sa.Text()),
        sa.Column("byte_count", sa.Integer()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("audio_id", "paper_id", name="uq_audio_record_paper"),
        sa.CheckConstraint("kind IN ('read_aloud', 'podcast')", name="ck_audio_kind"),
        sa.CheckConstraint(
            "source_kind IN ('selection', 'section', 'paper')", name="ck_audio_source_kind"
        ),
        sa.CheckConstraint(
            "(kind = 'read_aloud' AND podcast_mode IS NULL) OR "
            "(kind = 'podcast' AND length(trim(podcast_mode)) > 0 AND podcast_mode IS NOT NULL)",
            name="ck_audio_podcast_mode",
        ),
        sa.CheckConstraint(
            "length(trim(input_text)) > 0 AND length(input_sha256) = 64", name="ck_audio_input"
        ),
        sa.CheckConstraint(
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
    op.create_index("ix_audio_records_paper_id", "audio_records", ["paper_id"])
    op.create_table(
        "audio_sources",
        sa.Column("source_record_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("audio_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("paper_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("passage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("passage_sha256", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["audio_id", "paper_id"],
            ["audio_records.audio_id", "audio_records.paper_id"],
            name="fk_audio_source_record",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_audio_source_passage",
        ),
        sa.UniqueConstraint("audio_id", "position", name="uq_audio_source_position"),
        sa.CheckConstraint(
            "position >= 0 AND page_number > 0 AND start_offset >= 0 AND end_offset > start_offset",
            name="ck_audio_source_offsets",
        ),
        sa.CheckConstraint(
            "length(trim(text)) > 0 AND length(passage_sha256) = 64",
            name="ck_audio_source_snapshot",
        ),
    )


def downgrade():
    op.drop_table("audio_sources")
    op.drop_index("ix_audio_records_paper_id", table_name="audio_records")
    op.drop_table("audio_records")
