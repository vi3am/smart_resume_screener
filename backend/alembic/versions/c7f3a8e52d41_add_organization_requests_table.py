"""add organization_requests table for organization creation approval workflow

Revision ID: c7f3a8e52d41
Revises: b6e2f9c41d30
Create Date: 2026-11-20 13:02:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7f3a8e52d41"
down_revision: Union[str, Sequence[str], None] = "b6e2f9c41d30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organization_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "requested_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("organization_name", sa.String(length=160), nullable=False),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "reviewed_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_org_requests_status",
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL "
            "AND cancelled_at IS NULL AND organization_id IS NULL) "
            "OR (status = 'approved' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
            "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL AND organization_id IS NOT NULL) "
            "OR (status = 'rejected' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
            "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL AND organization_id IS NULL) "
            "OR (status = 'cancelled' AND reviewed_by IS NULL AND reviewed_at IS NULL "
            "AND cancelled_at IS NOT NULL AND organization_id IS NULL)",
            name="ck_org_requests_state_consistency",
        ),
    )
    op.create_index(
        "uq_org_requests_pending_requester",
        "organization_requests",
        ["requested_by"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "uq_org_requests_organization_id",
        "organization_requests",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NOT NULL"),
    )
    op.create_index(
        "ix_org_requests_status_created",
        "organization_requests",
        ["status", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_org_requests_requested_by_created",
        "organization_requests",
        ["requested_by", sa.text("created_at DESC"), sa.text("id DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_org_requests_requested_by_created", table_name="organization_requests")
    op.drop_index("ix_org_requests_status_created", table_name="organization_requests")
    op.drop_index("uq_org_requests_organization_id", table_name="organization_requests")
    op.drop_index("uq_org_requests_pending_requester", table_name="organization_requests")
    op.drop_table("organization_requests")
