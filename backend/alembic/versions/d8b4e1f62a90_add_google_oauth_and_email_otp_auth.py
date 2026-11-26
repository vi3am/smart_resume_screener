"""add google oauth accounts and email otp challenges

Revision ID: d8b4e1f62a90
Revises: c7f3a8e52d41
Create Date: 2026-11-23 11:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d8b4e1f62a90"
down_revision: Union[str, Sequence[str], None] = "c7f3a8e52d41"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(),
        nullable=True,
    )
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "two_factor_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.create_table(
        "user_oauth_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_user_id", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "provider",
            "provider_user_id",
            name="uq_user_oauth_provider_sub",
        ),
        sa.UniqueConstraint(
            "user_id",
            "provider",
            name="uq_user_oauth_user_provider",
        ),
    )
    op.create_index(
        "ix_user_oauth_accounts_user_id",
        "user_oauth_accounts",
        ["user_id"],
    )

    op.create_table(
        "auth_otp_challenges",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_auth_otp_challenges_email", "auth_otp_challenges", ["email"])
    op.create_index("ix_auth_otp_challenges_user_id", "auth_otp_challenges", ["user_id"])
    op.create_index(
        "ix_auth_otp_email_purpose_created",
        "auth_otp_challenges",
        ["email", "purpose", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_auth_otp_email_purpose_created", table_name="auth_otp_challenges")
    op.drop_index("ix_auth_otp_challenges_user_id", table_name="auth_otp_challenges")
    op.drop_index("ix_auth_otp_challenges_email", table_name="auth_otp_challenges")
    op.drop_table("auth_otp_challenges")

    op.drop_index("ix_user_oauth_accounts_user_id", table_name="user_oauth_accounts")
    op.drop_table("user_oauth_accounts")

    op.drop_column("users", "two_factor_enabled")
    op.drop_column("users", "email_verified_at")
    op.execute(
        "UPDATE users SET hashed_password = '!passwordless-downgraded' "
        "WHERE hashed_password IS NULL"
    )
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(),
        nullable=False,
    )
