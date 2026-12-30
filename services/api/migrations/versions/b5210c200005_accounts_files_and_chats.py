"""Accounts, owners of papers and collections, saved PDFs and saved chats.

Revision ID: b5210c200005
Revises: a4190c190004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b5210c200005"
down_revision = "a4190c190004"
branch_labels = None
depends_on = None

IDENTITIES = ("doi", "arxiv_id", "content_hash")


def upgrade():
    op.create_table(
        "users",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("failed_logins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "user_sessions",
        sa.Column("token_sha256", sa.Text(), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    for name, column in (("paper_files", sa.Column("data", sa.LargeBinary(), nullable=False)),
                         ("paper_chats", sa.Column("messages", postgresql.JSONB(), nullable=False))):
        op.create_table(
            name,
            sa.Column("paper_id", postgresql.UUID(as_uuid=True),
                      sa.ForeignKey("papers.paper_id", ondelete="CASCADE"), primary_key=True),
            column,
        )
    # NULL: added before accounts existed. The first account takes these over (app/accounts.py).
    for table in ("papers", "collections"):
        op.add_column(table, sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=True))
        op.create_foreign_key(f"fk_{table}_owner", table, "users", ["owner_id"], ["user_id"])
        op.create_index(f"ix_{table}_owner_id", table, ["owner_id"])
    # Two people may add the same paper; one person still has it only once.
    for column in IDENTITIES:
        op.drop_index(f"ix_papers_{column}", table_name="papers")
        op.create_index(f"uq_papers_owner_{column}", "papers", ["owner_id", column], unique=True,
                        postgresql_nulls_not_distinct=True,
                        postgresql_where=sa.text(f"{column} IS NOT NULL"))


def downgrade():
    # Fails, changing nothing, while two people have the same paper: it cannot be merged safely.
    for column in IDENTITIES:
        op.drop_index(f"uq_papers_owner_{column}", table_name="papers")
        op.create_index(f"ix_papers_{column}", "papers", [column], unique=True)
    for table in ("collections", "papers"):
        op.drop_index(f"ix_{table}_owner_id", table_name=table)
        op.drop_constraint(f"fk_{table}_owner", table, type_="foreignkey")
        op.drop_column(table, "owner_id")
    for table in ("paper_chats", "paper_files", "user_sessions", "users"):
        op.drop_table(table)
