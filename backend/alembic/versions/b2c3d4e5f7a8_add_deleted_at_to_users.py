"""add deleted_at column to users for PII-scrubbing account deletion

Revision ID: b2c3d4e5f7a8
Revises: a1b2c3d4e6f7
Create Date: 2026-11-29 13:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f7a8"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "deleted_at")
