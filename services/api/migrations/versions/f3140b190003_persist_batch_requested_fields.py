"""Save batch field definitions without inventing configuration for legacy rows.

Revision ID: f3140b190003
Revises: e3140a190002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f3140b190003"
down_revision = "e3140a190002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "batch_runs", sa.Column("fields", postgresql.JSONB(none_as_null=True), nullable=True)
    )
    op.create_check_constraint(
        "ck_batch_requested_fields",
        "batch_runs",
        "CASE WHEN fields IS NULL THEN true "
        "WHEN jsonb_typeof(fields) = 'array' "
        "THEN jsonb_array_length(fields) BETWEEN 1 AND 200 ELSE false END",
    )


def downgrade():
    op.drop_constraint("ck_batch_requested_fields", "batch_runs", type_="check")
    op.drop_column("batch_runs", "fields")
