"""add organization memberships and tenant-scoped jobs

Revision ID: f2c1a8b7d640
Revises: e14f7b29c630
Create Date: 2026-11-10 16:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2c1a8b7d640"
down_revision: Union[str, Sequence[str], None] = "e14f7b29c630"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_membership_org_user"),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'recruiter', 'viewer')",
            name="ck_org_membership_role",
        ),
    )
    op.create_index(
        "ix_organization_memberships_organization_id",
        "organization_memberships",
        ["organization_id"],
    )
    op.create_index(
        "ix_organization_memberships_user_id",
        "organization_memberships",
        ["user_id"],
    )
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "invited_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "role IN ('admin', 'recruiter', 'viewer')",
            name="ck_org_invitation_role",
        ),
    )
    op.create_index(
        "ix_organization_invitations_organization_id",
        "organization_invitations",
        ["organization_id"],
    )

    op.execute(
        """
        INSERT INTO organizations (name, created_by)
        SELECT COALESCE(NULLIF(BTRIM(full_name), ''), SPLIT_PART(email, '@', 1)) || '''s workspace',
               id
        FROM users
        """
    )
    op.execute(
        """
        INSERT INTO organization_memberships (organization_id, user_id, role)
        SELECT id, created_by, 'owner'
        FROM organizations
        """
    )

    op.add_column("job_postings", sa.Column("organization_id", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE job_postings AS jobs
        SET organization_id = organizations.id
        FROM organizations
        WHERE organizations.created_by = jobs.recruiter_id
        """
    )
    op.alter_column("job_postings", "organization_id", nullable=False)
    op.create_foreign_key(
        "fk_job_postings_organization_id",
        "job_postings",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_job_postings_organization_id", "job_postings", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_job_postings_organization_id", table_name="job_postings")
    op.drop_constraint("fk_job_postings_organization_id", "job_postings", type_="foreignkey")
    op.drop_column("job_postings", "organization_id")
    op.drop_index(
        "ix_organization_invitations_organization_id",
        table_name="organization_invitations",
    )
    op.drop_table("organization_invitations")
    op.drop_index(
        "ix_organization_memberships_user_id",
        table_name="organization_memberships",
    )
    op.drop_index(
        "ix_organization_memberships_organization_id",
        table_name="organization_memberships",
    )
    op.drop_table("organization_memberships")
    op.drop_table("organizations")
