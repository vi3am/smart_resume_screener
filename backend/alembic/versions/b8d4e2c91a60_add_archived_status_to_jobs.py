"""add archived status to jobs

Revision ID: b8d4e2c91a60
Revises: 8a4c72d19f53
Create Date: 2026-11-11 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b8d4e2c91a60"
down_revision: Union[str, Sequence[str], None] = "8a4c72d19f53"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "job_postings",
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("job_postings", "is_archived")
