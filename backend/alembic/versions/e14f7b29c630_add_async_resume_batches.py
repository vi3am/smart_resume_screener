"""add persistent asynchronous resume batches

Revision ID: e14f7b29c630
Revises: 2d5a8c1f4b7e
Create Date: 2026-11-10 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e14f7b29c630"
down_revision: Union[str, Sequence[str], None] = "2d5a8c1f4b7e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_resumes_status", "resumes", type_="check")
    op.create_check_constraint(
        "ck_resumes_status",
        "resumes",
        "status IN ('queued', 'processing', 'done', 'failed')",
    )
    op.drop_index("uq_resumes_job_filename_active", table_name="resumes")
    op.create_index(
        "uq_resumes_job_filename_active",
        "resumes",
        ["job_id", "filename"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'processing', 'done')"),
    )

    op.create_table(
        "resume_batches",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("job_postings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_resume_batches_job_id", "resume_batches", ["job_id"])

    op.create_table(
        "resume_batch_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "batch_id",
            sa.String(length=36),
            sa.ForeignKey("resume_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resume_id",
            sa.Integer(),
            sa.ForeignKey("resumes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'done', 'failed')",
            name="ck_resume_batch_items_status",
        ),
    )
    op.create_index("ix_resume_batch_items_batch_id", "resume_batch_items", ["batch_id"])
    op.create_index("ix_resume_batch_items_resume_id", "resume_batch_items", ["resume_id"])


def downgrade() -> None:
    op.execute(
        "UPDATE resumes SET status = 'failed', "
        "failure_reason = COALESCE(failure_reason, "
        "'Queued processing was cancelled by schema downgrade.') "
        "WHERE status = 'queued'"
    )
    op.drop_index("ix_resume_batch_items_resume_id", table_name="resume_batch_items")
    op.drop_index("ix_resume_batch_items_batch_id", table_name="resume_batch_items")
    op.drop_table("resume_batch_items")
    op.drop_index("ix_resume_batches_job_id", table_name="resume_batches")
    op.drop_table("resume_batches")

    op.drop_index("uq_resumes_job_filename_active", table_name="resumes")
    op.create_index(
        "uq_resumes_job_filename_active",
        "resumes",
        ["job_id", "filename"],
        unique=True,
        postgresql_where=sa.text("status IN ('processing', 'done')"),
    )
    op.drop_constraint("ck_resumes_status", "resumes", type_="check")
    op.create_check_constraint(
        "ck_resumes_status",
        "resumes",
        "status IN ('processing', 'done', 'failed')",
    )
