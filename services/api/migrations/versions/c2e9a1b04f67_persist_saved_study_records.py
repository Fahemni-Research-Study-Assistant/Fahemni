"""persist saved study records

Revision ID: c2e9a1b04f67
Revises: 89d83822a3d7
Create Date: 2026-12-01 22:09:11.323525

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c2e9a1b04f67"
down_revision: str | Sequence[str] | None = "89d83822a3d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "concept_graph_states",
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("schema_version", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("edges", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("learning_order", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.paper_id"],
        ),
        sa.PrimaryKeyConstraint("paper_id"),
    )
    op.create_table(
        "saved_concepts",
        sa.Column("record_id", sa.UUID(), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("concept_id", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("explanation_origin", sa.Text(), nullable=False),
        sa.Column("relevance", sa.Text(), nullable=False),
        sa.Column("relevance_score", sa.Float(), nullable=True),
        sa.Column("is_known", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "explanation_origin IN ('paper', 'additional_background')", name="ck_concept_origin"
        ),
        sa.CheckConstraint(
            "length(trim(concept_id)) > 0 AND length(trim(label)) > 0 AND length(trim(explanation)) > 0 AND length(trim(relevance)) > 0",
            name="ck_concept_text",
        ),
        sa.CheckConstraint(
            "relevance_score >= 0 AND relevance_score <= 1", name="ck_concept_score"
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.paper_id"],
        ),
        sa.PrimaryKeyConstraint("record_id"),
        sa.UniqueConstraint("paper_id", "concept_id", name="uq_saved_concept_key"),
        sa.UniqueConstraint("paper_id", "record_id", name="uq_saved_concept_paper_record"),
    )
    op.create_index(
        op.f("ix_saved_concepts_paper_id"), "saved_concepts", ["paper_id"], unique=False
    )
    op.create_table(
        "concept_evidence",
        sa.Column("evidence_id", sa.UUID(), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("concept_record_id", sa.UUID(), nullable=False),
        sa.Column("passage_id", sa.UUID(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.CheckConstraint("length(trim(quote)) > 0", name="ck_evidence_quote"),
        sa.CheckConstraint("page_number > 0", name="ck_evidence_page_positive"),
        sa.ForeignKeyConstraint(
            ["paper_id", "concept_record_id"],
            ["saved_concepts.paper_id", "saved_concepts.record_id"],
            name="fk_evidence_concept_same_paper",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_concept_evidence_same_paper",
        ),
        sa.PrimaryKeyConstraint("evidence_id"),
    )
    op.create_index(
        op.f("ix_concept_evidence_concept_record_id"),
        "concept_evidence",
        ["concept_record_id"],
        unique=False,
    )
    op.create_table(
        "jargon_entries",
        sa.Column("jargon_id", sa.UUID(), nullable=False),
        sa.Column("paper_id", sa.UUID(), nullable=False),
        sa.Column("passage_id", sa.UUID(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("term", sa.Text(), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("explanation_origin", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "explanation_origin != 'paper' OR (passage_id IS NOT NULL AND quote IS NOT NULL)",
            name="ck_jargon_paper_evidence",
        ),
        sa.CheckConstraint(
            "explanation_origin IN ('paper', 'additional_background')", name="ck_jargon_origin"
        ),
        sa.CheckConstraint(
            "length(trim(term)) > 0 AND length(trim(definition)) > 0", name="ck_jargon_text"
        ),
        sa.CheckConstraint("page_number > 0", name="ck_jargon_page_positive"),
        sa.ForeignKeyConstraint(
            ["paper_id", "passage_id"],
            ["passages.paper_id", "passages.passage_id"],
            name="fk_jargon_passage_same_paper",
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.paper_id"],
        ),
        sa.PrimaryKeyConstraint("jargon_id"),
    )
    op.create_index(
        op.f("ix_jargon_entries_paper_id"), "jargon_entries", ["paper_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_jargon_entries_paper_id"), table_name="jargon_entries")
    op.drop_table("jargon_entries")
    op.drop_index(op.f("ix_concept_evidence_concept_record_id"), table_name="concept_evidence")
    op.drop_table("concept_evidence")
    op.drop_index(op.f("ix_saved_concepts_paper_id"), table_name="saved_concepts")
    op.drop_table("saved_concepts")
    op.drop_table("concept_graph_states")
