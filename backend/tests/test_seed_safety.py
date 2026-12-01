import pytest

from app.config import settings
from app.seed import reset_data, seed, validate_seed_password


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


def test_seed_populates_complete_workflow_in_isolated_schema(monkeypatch):
    import json
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.models.models import (
        JobPosting,
        Organization,
        OrganizationInvitation,
        OrganizationMembership,
        Resume,
        ResumeBatch,
        ResumeBatchItem,
        User,
    )
    from app.services.scan_check import SCANNED_MESSAGE
    from tests.org_helpers import isolated_migration_schema

    with isolated_migration_schema(monkeypatch, "seed_flow") as (_, _, isolated_engine):
        Base.metadata.create_all(bind=isolated_engine)
        IsolatedSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_engine)
        db = IsolatedSession()
        try:
            summary = seed(db, "Workflow-Seed-Pass-123!", run_scoring=False)
            assert summary == {
                "users": 4,
                "organizations": 2,
                "jobs": 5,
                "resumes": 12,
                "scoring_runs": 0,
            }

            users = db.query(User).all()
            assert len(users) == 4
            assert all(u.is_active and u.email_verified_at is not None and not u.two_factor_enabled for u in users)

            orgs = {o.name: o for o in db.query(Organization).all()}
            assert set(orgs) == {"Smart Hiring Labs", "CloudScale Engineering"}
            assert db.query(OrganizationMembership).count() == 6
            invites = db.query(OrganizationInvitation).all()
            assert len(invites) == 1
            assert invites[0].status == "pending"
            assert invites[0].email == "new.hire@example.com"

            jobs = db.query(JobPosting).all()
            assert len(jobs) == 5
            archived_jobs = [j for j in jobs if j.is_archived]
            assert [j.title for j in archived_jobs] == ["Legacy QA Specialist (2025 Cohort)"]

            done_resumes = db.query(Resume).filter(Resume.status == "done").all()
            failed_resumes = db.query(Resume).filter(Resume.status == "failed").all()
            assert len(done_resumes) == 11
            assert len(failed_resumes) == 1
            assert failed_resumes[0].filename == "scanned_image_resume.pdf"
            assert failed_resumes[0].failure_reason == SCANNED_MESSAGE
            for resume in done_resumes:
                payload = json.loads(resume.parsed_data)
                assert payload["skills_reviewed"] is False
                assert isinstance(payload["skills"], list) and len(payload["skills"]) > 0

            assert db.query(ResumeBatch).count() == 5
            assert db.query(ResumeBatchItem).count() == 12

            reset_data(db)
            assert db.query(User).count() == 0
            assert db.query(Resume).count() == 0
        finally:
            db.close()
