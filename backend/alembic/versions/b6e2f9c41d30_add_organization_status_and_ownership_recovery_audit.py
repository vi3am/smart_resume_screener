"""add organization status, suspension metadata, and ownership recovery audit table

Revision ID: b6e2f9c41d30
Revises: a4d9e2f83b25
Create Date: 2026-11-20 12:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6e2f9c41d30"
down_revision: Union[str, Sequence[str], None] = "a4d9e2f83b25"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="active",
        ),
    )
    op.add_column(
        "organizations",
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "organizations",
        sa.Column(
            "suspended_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.add_column(
        "organizations",
        sa.Column("reactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "organizations",
        sa.Column(
            "reactivated_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "ck_organizations_status",
        "organizations",
        "status IN ('active', 'suspended')",
    )
    op.create_check_constraint(
        "ck_organizations_status_consistency",
        "organizations",
        "(status = 'active' AND suspended_at IS NULL AND suspended_by IS NULL) "
        "OR (status = 'suspended' AND suspended_at IS NOT NULL AND suspended_by IS NOT NULL)",
    )

    op.create_table(
        "organization_ownership_recoveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "previous_owner_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "new_owner_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "recovered_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "recovered_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_organization_ownership_recoveries_organization_id",
        "organization_ownership_recoveries",
        ["organization_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_organization_ownership_recoveries_organization_id",
        table_name="organization_ownership_recoveries",
    )
    op.drop_table("organization_ownership_recoveries")
    op.drop_constraint(
        "ck_organizations_status_consistency",
        "organizations",
        type_="check",
    )
    op.drop_constraint(
        "ck_organizations_status",
        "organizations",
        type_="check",
    )
    op.drop_column("organizations", "reactivated_by")
    op.drop_column("organizations", "reactivated_at")
    op.drop_column("organizations", "suspended_by")
    op.drop_column("organizations", "suspended_at")
    op.drop_column("organizations", "status")
