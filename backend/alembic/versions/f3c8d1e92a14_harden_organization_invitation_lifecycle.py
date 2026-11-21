"""harden organization invitation lifecycle and pending uniqueness

Revision ID: f3c8d1e92a14
Revises: e7a9c4b21f08
Create Date: 2026-11-19 19:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3c8d1e92a14"
down_revision: Union[str, Sequence[str], None] = "e7a9c4b21f08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "organization_invitations",
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "organization_invitations",
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Assign durable lifecycle states to existing invitation records non-destructively.
    op.execute(
        """
        UPDATE organization_invitations
        SET status = 'accepted'
        WHERE accepted_at IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE organization_invitations
        SET status = 'expired'
        WHERE accepted_at IS NULL AND expires_at <= now()
        """
    )
    # If any legacy duplicate pending invitations exist for the same (organization_id, lower(email)),
    # preserve the most recent pending invitation and mark older duplicates as revoked (preserving history).
    op.execute(
        """
        WITH ranked AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY organization_id, lower(email)
                    ORDER BY created_at DESC, id DESC
                ) AS rn
            FROM organization_invitations
            WHERE status = 'pending'
        )
        UPDATE organization_invitations AS inv
        SET status = 'revoked', revoked_at = now()
        FROM ranked
        WHERE inv.id = ranked.id AND ranked.rn > 1
        """
    )

    op.create_check_constraint(
        "ck_org_invitation_status",
        "organization_invitations",
        "status IN ('pending', 'accepted', 'revoked', 'expired')",
    )
    op.create_check_constraint(
        "ck_org_invitation_state_consistency",
        "organization_invitations",
        "(status = 'pending' AND accepted_at IS NULL AND revoked_at IS NULL) "
        "OR (status = 'accepted' AND accepted_at IS NOT NULL AND revoked_at IS NULL) "
        "OR (status = 'revoked' AND revoked_at IS NOT NULL AND accepted_at IS NULL) "
        "OR (status = 'expired' AND accepted_at IS NULL AND revoked_at IS NULL)",
    )
    op.create_index(
        "uq_org_invitation_pending_email",
        "organization_invitations",
        ["organization_id", sa.text("lower(email)")],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    # Pre-ORG-T6 schemas lack status and revoked_at columns and treat any unexpired
    # row with accepted_at IS NULL as an active pending invitation. Delete revoked
    # records before dropping lifecycle columns so a downgrade (or subsequent
    # re-upgrade) can never resurrect previously revoked invitation tokens.
    # Revocation history is intentionally dropped here to preserve the security
    # invariant; accepted, legitimate pending, and expired invitations remain intact.
    op.execute(
        """
        DELETE FROM organization_invitations
        WHERE status = 'revoked' OR revoked_at IS NOT NULL
        """
    )
    op.drop_index(
        "uq_org_invitation_pending_email",
        table_name="organization_invitations",
    )
    op.drop_constraint(
        "ck_org_invitation_state_consistency",
        "organization_invitations",
        type_="check",
    )
    op.drop_constraint(
        "ck_org_invitation_status",
        "organization_invitations",
        type_="check",
    )
    op.drop_column("organization_invitations", "revoked_at")
    op.drop_column("organization_invitations", "status")
