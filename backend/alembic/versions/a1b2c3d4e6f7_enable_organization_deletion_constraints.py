"""enable organization deletion FK cascades and request audit preservation

Revision ID: a1b2c3d4e6f7
Revises: f1b2c3d4e5f6
Create Date: 2026-11-29 13:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e6f7"
down_revision: Union[str, Sequence[str], None] = "f1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_ORG_REQUEST_STATE_CHECK = (
    "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL "
    "AND cancelled_at IS NULL AND organization_id IS NULL) "
    "OR (status = 'approved' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
    "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL) "
    "OR (status = 'rejected' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
    "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL AND organization_id IS NULL) "
    "OR (status = 'cancelled' AND reviewed_by IS NULL AND reviewed_at IS NULL "
    "AND cancelled_at IS NOT NULL AND organization_id IS NULL)"
)

_OLD_ORG_REQUEST_STATE_CHECK = (
    "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL "
    "AND cancelled_at IS NULL AND organization_id IS NULL) "
    "OR (status = 'approved' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
    "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL AND organization_id IS NOT NULL) "
    "OR (status = 'rejected' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
    "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL AND organization_id IS NULL) "
    "OR (status = 'cancelled' AND reviewed_by IS NULL AND reviewed_at IS NULL "
    "AND cancelled_at IS NOT NULL AND organization_id IS NULL)"
)


def _find_fk_name(table_name: str, column_name: str, default_name: str) -> str:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for fk in inspector.get_foreign_keys(table_name):
        if fk.get("constrained_columns") == [column_name] and fk.get("name"):
            return fk["name"]
    return default_name


def upgrade() -> None:
    recoveries_fk = _find_fk_name(
        "organization_ownership_recoveries",
        "organization_id",
        "organization_ownership_recoveries_organization_id_fkey",
    )
    op.drop_constraint(
        recoveries_fk,
        "organization_ownership_recoveries",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "organization_ownership_recoveries_organization_id_fkey",
        "organization_ownership_recoveries",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )

    requests_fk = _find_fk_name(
        "organization_requests",
        "organization_id",
        "organization_requests_organization_id_fkey",
    )
    op.drop_constraint(
        requests_fk,
        "organization_requests",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "organization_requests_organization_id_fkey",
        "organization_requests",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.drop_constraint(
        "ck_org_requests_state_consistency",
        "organization_requests",
        type_="check",
    )
    op.create_check_constraint(
        "ck_org_requests_state_consistency",
        "organization_requests",
        _NEW_ORG_REQUEST_STATE_CHECK,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_org_requests_state_consistency",
        "organization_requests",
        type_="check",
    )
    op.create_check_constraint(
        "ck_org_requests_state_consistency",
        "organization_requests",
        _OLD_ORG_REQUEST_STATE_CHECK,
    )

    requests_fk = _find_fk_name(
        "organization_requests",
        "organization_id",
        "organization_requests_organization_id_fkey",
    )
    op.drop_constraint(
        requests_fk,
        "organization_requests",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "organization_requests_organization_id_fkey",
        "organization_requests",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    recoveries_fk = _find_fk_name(
        "organization_ownership_recoveries",
        "organization_id",
        "organization_ownership_recoveries_organization_id_fkey",
    )
    op.drop_constraint(
        recoveries_fk,
        "organization_ownership_recoveries",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "organization_ownership_recoveries_organization_id_fkey",
        "organization_ownership_recoveries",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
    )
