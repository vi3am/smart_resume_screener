"""harden auth_otp_challenges constraints and expires_at index

Revision ID: e9f2a3b4c5d6
Revises: d8b4e1f62a90
Create Date: 2026-11-25 13:42:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "e9f2a3b4c5d6"
down_revision: Union[str, Sequence[str], None] = "d8b4e1f62a90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_auth_otp_attempts_non_negative",
        "auth_otp_challenges",
        "attempts >= 0",
    )
    op.create_check_constraint(
        "ck_auth_otp_max_attempts_positive",
        "auth_otp_challenges",
        "max_attempts > 0",
    )
    op.create_check_constraint(
        "ck_auth_otp_purpose_non_empty",
        "auth_otp_challenges",
        "length(btrim(purpose)) > 0",
    )
    op.create_index(
        "ix_auth_otp_challenges_expires_at",
        "auth_otp_challenges",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_auth_otp_challenges_expires_at", table_name="auth_otp_challenges")
    op.drop_constraint(
        "ck_auth_otp_purpose_non_empty",
        "auth_otp_challenges",
        type_="check",
    )
    op.drop_constraint(
        "ck_auth_otp_max_attempts_positive",
        "auth_otp_challenges",
        type_="check",
    )
    op.drop_constraint(
        "ck_auth_otp_attempts_non_negative",
        "auth_otp_challenges",
        type_="check",
    )
