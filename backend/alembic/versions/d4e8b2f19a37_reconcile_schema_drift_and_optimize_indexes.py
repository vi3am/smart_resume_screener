"""add query-backed indexes and drop redundant indexes

Revision ID: d4e8b2f19a37
Revises: c3f9a1d84e21
Create Date: 2026-11-19 14:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e8b2f19a37"
down_revision: Union[str, Sequence[str], None] = "c3f9a1d84e21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add targeted indexes backing frequent application queries.
    op.create_index("ix_job_postings_recruiter_id", "job_postings", ["recruiter_id"])
    op.create_index("ix_resumes_job_id_status", "resumes", ["job_id", "status"])
    op.create_index("ix_resumes_uploaded_at", "resumes", ["uploaded_at"])
    op.create_index(
        "ix_resume_batches_job_created",
        "resume_batches",
        ["job_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_resume_batch_items_active_status",
        "resume_batch_items",
        ["status", "id"],
        postgresql_where=sa.text("status IN ('queued', 'processing')"),
    )
    op.create_index(
        "ix_scoring_runs_job_id_id",
        "scoring_runs",
        ["job_id", sa.text("id DESC")],
    )
    op.create_index(
        "ix_scoring_results_run_rank",
        "scoring_results",
        ["scoring_run_id", sa.text("overall_score DESC"), "resume_id"],
    )

    # Drop indexes that duplicate primary keys or leftmost prefixes of unique/composite indexes.
    op.drop_index("ix_users_id", table_name="users", if_exists=True)
    op.drop_index("ix_job_postings_id", table_name="job_postings", if_exists=True)
    op.drop_index("ix_resumes_id", table_name="resumes", if_exists=True)
    op.drop_index("ix_match_scores_id", table_name="match_scores", if_exists=True)
    op.drop_index(
        "ix_organization_memberships_organization_id",
        table_name="organization_memberships",
        if_exists=True,
    )
    op.drop_index("ix_resume_batches_job_id", table_name="resume_batches", if_exists=True)
    op.drop_index("ix_scoring_runs_job_id", table_name="scoring_runs", if_exists=True)
    op.drop_index(
        "ix_scoring_results_scoring_run_id",
        table_name="scoring_results",
        if_exists=True,
    )


def downgrade() -> None:
    op.create_index(
        "ix_scoring_results_scoring_run_id",
        "scoring_results",
        ["scoring_run_id"],
    )
    op.create_index("ix_scoring_runs_job_id", "scoring_runs", ["job_id"])
    op.create_index("ix_resume_batches_job_id", "resume_batches", ["job_id"])
    op.create_index(
        "ix_organization_memberships_organization_id",
        "organization_memberships",
        ["organization_id"],
    )
    op.create_index("ix_match_scores_id", "match_scores", ["id"])
    op.create_index("ix_resumes_id", "resumes", ["id"])
    op.create_index("ix_job_postings_id", "job_postings", ["id"])
    op.create_index("ix_users_id", "users", ["id"])

    op.drop_index("ix_scoring_results_run_rank", table_name="scoring_results")
    op.drop_index("ix_scoring_runs_job_id_id", table_name="scoring_runs")
    op.drop_index("ix_resume_batch_items_active_status", table_name="resume_batch_items")
    op.drop_index("ix_resume_batches_job_created", table_name="resume_batches")
    op.drop_index("ix_resumes_uploaded_at", table_name="resumes")
    op.drop_index("ix_resumes_job_id_status", table_name="resumes")
    op.drop_index("ix_job_postings_recruiter_id", table_name="job_postings")
