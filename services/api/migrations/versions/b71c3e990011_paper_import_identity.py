"""Add nullable import identities without changing existing records."""
from alembic import op
import sqlalchemy as sa

revision = "b71c3e990011"
down_revision = "89d83822a3d7"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("doi", "arxiv_id", "content_hash"):
        op.add_column("papers", sa.Column(name, sa.Text(), nullable=True))
        op.create_index(f"ix_papers_{name}", "papers", [name], unique=True)


def downgrade():
    for name in ("content_hash", "arxiv_id", "doi"):
        op.drop_index(f"ix_papers_{name}", table_name="papers")
        op.drop_column("papers", name)
