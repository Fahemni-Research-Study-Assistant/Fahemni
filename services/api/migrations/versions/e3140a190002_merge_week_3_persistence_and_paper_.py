"""Merge Week 3 persistence and paper imports

Revision ID: e3140a190002
Revises: d3140a190001, bd4c4d1ed3e9
Create Date: 2026-12-01 22:58:07.377176

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3140a190002'
down_revision: Union[str, Sequence[str], None] = ('d3140a190001', 'bd4c4d1ed3e9')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
