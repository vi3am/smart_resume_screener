import pytest

from app.config import settings
from app.seed import reset_data, validate_seed_password


def test_seed_refuses_to_clear_non_test_database(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://localhost/resume_screener")

    with pytest.raises(RuntimeError, match="Refusing to clear a non-test database"):
        reset_data(None)


def test_seed_password_must_be_unique_length_range():
    with pytest.raises(ValueError, match="at least 16"):
        validate_seed_password("too-short")
    with pytest.raises(ValueError, match="at most 72"):
        validate_seed_password("x" * 73)

    validate_seed_password("a unique seed password")


def test_reset_data_deletes_populated_org_requests_recoveries_and_batches_in_safe_fk_order(monkeypatch):
    import uuid
    from sqlalchemy.orm import sessionmaker
    from app.core.security import hash_password
    from app.database import Base
    from app.models.models import (
        JobPosting,
        MatchScore,
        Organization,
        OrganizationInvitation,
        OrganizationMembership,
        OrganizationOwnershipRecovery,
        OrganizationRequest,
        RefreshToken,
        Resume,
        ResumeBatch,
        ResumeBatchItem,
        ScoringResult,
        ScoringRun,
        User,
    )
    from tests.org_helpers import isolated_migration_schema

    with isolated_migration_schema(monkeypatch, "seed_rst") as (_, _, isolated_engine):
        Base.metadata.create_all(bind=isolated_engine)
        IsolatedSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_engine)
        db = IsolatedSession()
        try:
            admin = User(
                email=f"seed_pa_{uuid.uuid4().hex}@example.com",
                hashed_password=hash_password("Seed-Test-Pass-123!"),
                is_active=True,
                is_platform_admin=True,
            )
            owner = User(
                email=f"seed_owner_{uuid.uuid4().hex}@example.com",
                hashed_password=hash_password("Seed-Test-Pass-123!"),
                is_active=True,
                is_platform_admin=False,
            )
            member = User(
                email=f"seed_member_{uuid.uuid4().hex}@example.com",
                hashed_password=hash_password("Seed-Test-Pass-123!"),
                is_active=True,
                is_platform_admin=False,
            )
            db.add_all([admin, owner, member])
            db.flush()

            org = Organization(name="Seed Reset Org", created_by=admin.id, status="active")
            db.add(org)
            db.flush()

            db.add_all(
                [
                    OrganizationMembership(organization_id=org.id, user_id=owner.id, role="owner"),
                    OrganizationMembership(organization_id=org.id, user_id=member.id, role="admin"),
                    OrganizationInvitation(
                        id=str(uuid.uuid4()),
                        organization_id=org.id,
                        email="invitee@example.com",
                        role="viewer",
                        status="pending",
                        token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                        invited_by=owner.id,
                        expires_at=admin.created_at,
                    ),
                    OrganizationOwnershipRecovery(
                        organization_id=org.id,
                        previous_owner_user_id=owner.id,
                        new_owner_user_id=member.id,
                        recovered_by=admin.id,
                        reason="Audit test row",
                    ),
                    OrganizationRequest(
                        requested_by=owner.id,
                        organization_name="Seed Reset Org",
                        status="approved",
                        reviewed_by=admin.id,
                        reviewed_at=admin.created_at,
                        organization_id=org.id,
                    ),
                    OrganizationRequest(
                        requested_by=member.id,
                        organization_name="Pending Seed Org",
                        status="pending",
                    ),
                    RefreshToken(
                        user_id=owner.id,
                        token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                        family_id=str(uuid.uuid4()),
                        expires_at=admin.created_at,
                    ),
                ]
            )
            job = JobPosting(
                organization_id=org.id,
                recruiter_id=owner.id,
                title="Seed Engineer",
                description="Test seed reset deletion order.",
            )
            db.add(job)
            db.flush()

            resume = Resume(job_id=job.id, filename="cv.pdf", status="done", raw_text="Python")
            db.add(resume)
            db.flush()

            batch = ResumeBatch(id=str(uuid.uuid4()), job_id=job.id)
            db.add(batch)
            db.flush()

            db.add(
                ResumeBatchItem(
                    batch_id=batch.id,
                    resume_id=resume.id,
                    filename="cv.pdf",
                    status="done",
                )
            )
            db.add(MatchScore(resume_id=resume.id, overall_score=85.0))
            run = ScoringRun(job_id=job.id, method="hybrid_v2", resume_count=1)
            db.add(run)
            db.flush()
            db.add(
                ScoringResult(
                    scoring_run_id=run.id,
                    resume_id=resume.id,
                    skills_score=80.0,
                    experience_score=80.0,
                    education_score=80.0,
                    semantic_score=80.0,
                    overall_score=80.0,
                )
            )
            db.commit()

            reset_data(db)

            for model in (
                ScoringResult,
                ScoringRun,
                MatchScore,
                ResumeBatchItem,
                ResumeBatch,
                RefreshToken,
                Resume,
                JobPosting,
                OrganizationRequest,
                OrganizationOwnershipRecovery,
                OrganizationMembership,
                OrganizationInvitation,
                Organization,
                User,
            ):
                assert db.query(model).count() == 0, f"Expected 0 rows in {model.__tablename__}"
        finally:
            db.close()
