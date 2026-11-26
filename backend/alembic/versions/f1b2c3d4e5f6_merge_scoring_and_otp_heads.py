"""merge scoring relevant_experience_years and otp challenge constraints heads

Revision ID: f1b2c3d4e5f6
Revises: e9a1c3f74b20, e9f2a3b4c5d6
Create Date: 2026-11-25 13:48:00.000000

"""
from typing import Sequence, Union


revision: str = "f1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = ("e9a1c3f74b20", "e9f2a3b4c5d6")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
