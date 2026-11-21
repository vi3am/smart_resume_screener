"""enforce single owner per organization via partial unique index

Revision ID: a4d9e2f83b25
Revises: f3c8d1e92a14
Create Date: 2026-11-19 19:29:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4d9e2f83b25"
down_revision: Union[str, Sequence[str], None] = "f3c8d1e92a14"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_org_single_owner",
        "organization_memberships",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("role = 'owner'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_org_single_owner",
        table_name="organization_memberships",
    )
