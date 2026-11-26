"""add relevant_experience_years to scoring_results

Revision ID: e9a1c3f74b20
Revises: e9f2a3b4c5d6
Create Date: 2026-11-25 13:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e9a1c3f74b20"
down_revision: Union[str, Sequence[str], None] = "e9f2a3b4c5d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "scoring_results",
        sa.Column("relevant_experience_years", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scoring_results", "relevant_experience_years")
