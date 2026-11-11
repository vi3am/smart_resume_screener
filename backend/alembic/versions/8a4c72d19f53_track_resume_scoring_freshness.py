"""track resume changes and scoring coverage

Revision ID: 8a4c72d19f53
Revises: f2c1a8b7d640
Create Date: 2026-11-11 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a4c72d19f53"
down_revision: Union[str, Sequence[str], None] = "f2c1a8b7d640"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column(
        "scoring_runs",
        sa.Column("resume_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("scoring_runs", "resume_count")
    op.drop_column("resumes", "updated_at")
