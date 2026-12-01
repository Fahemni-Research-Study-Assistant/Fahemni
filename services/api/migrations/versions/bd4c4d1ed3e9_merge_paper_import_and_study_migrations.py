"""Merge paper import and study migrations

Revision ID: bd4c4d1ed3e9
Revises: b71c3e990011, c2e9a1b04f67
Create Date: 2026-12-01 23:40:27.069067

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bd4c4d1ed3e9'
down_revision: Union[str, Sequence[str], None] = ('b71c3e990011', 'c2e9a1b04f67')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
