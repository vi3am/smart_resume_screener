from sqlalchemy import Boolean, Column, Integer, String, DateTime, Text, ForeignKey, Float, Index, func
from sqlalchemy import CheckConstraint, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from app.core.education import EDUCATION_LEVELS
from sqlalchemy.orm import relationship
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=True)
    full_name = Column(String, nullable=True)
    role = Column(String, nullable=False, server_default="recruiter")
    is_platform_admin = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    two_factor_enabled = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    token_version = Column(Integer, nullable=False, default=0, server_default="0")
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    job_postings = relationship("JobPosting", back_populates="recruiter")
    refresh_tokens = relationship("RefreshToken", back_populates="user", cascade="all, delete-orphan")
    oauth_accounts = relationship("UserOAuthAccount", back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        Index("uq_users_email_lower", func.lower(email), unique=True),
    )


class UserOAuthAccount(Base):
    __tablename__ = "user_oauth_accounts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    provider_user_id = Column(String(255), nullable=False)
    provider_email = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="oauth_accounts")

    __table_args__ = (
        UniqueConstraint("provider", "provider_user_id", name="uq_user_oauth_provider_sub"),
        UniqueConstraint("user_id", "provider", name="uq_user_oauth_user_provider"),
    )


class AuthOtpChallenge(Base):
    __tablename__ = "auth_otp_challenges"

    id = Column(String(36), primary_key=True)
    email = Column(String, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    purpose = Column(String(32), nullable=False)
    code_hash = Column(String(64), nullable=False)
    payload_json = Column(JSONB, nullable=True)
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    max_attempts = Column(Integer, nullable=False, default=5, server_default="5")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("attempts >= 0", name="ck_auth_otp_attempts_non_negative"),
        CheckConstraint("max_attempts > 0", name="ck_auth_otp_max_attempts_positive"),
        CheckConstraint("length(btrim(purpose)) > 0", name="ck_auth_otp_purpose_non_empty"),
        Index("ix_auth_otp_email_purpose_created", "email", "purpose", "created_at"),
        Index("ix_auth_otp_challenges_expires_at", "expires_at"),
    )


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    family_id = Column(String(36), nullable=False, index=True)
    replaced_by_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="refresh_tokens")

    __table_args__ = (
        Index("ix_refresh_tokens_expires_at", "expires_at"),
        Index("ix_refresh_tokens_revoked_at", "revoked_at"),
    )


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    status = Column(String(16), nullable=False, default="active", server_default="active")
    suspended_at = Column(DateTime(timezone=True), nullable=True)
    suspended_by = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    reactivated_at = Column(DateTime(timezone=True), nullable=True)
    reactivated_by = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    memberships = relationship(
        "OrganizationMembership",
        back_populates="organization",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'suspended')",
            name="ck_organizations_status",
        ),
        CheckConstraint(
            "(status = 'active' AND suspended_at IS NULL AND suspended_by IS NULL) "
            "OR (status = 'suspended' AND suspended_at IS NOT NULL AND suspended_by IS NOT NULL)",
            name="ck_organizations_status_consistency",
        ),
    )


class OrganizationOwnershipRecovery(Base):
    __tablename__ = "organization_ownership_recoveries"

    id = Column(Integer, primary_key=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_owner_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    new_owner_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    recovered_by = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reason = Column(Text, nullable=True)
    recovered_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class OrganizationRequest(Base):
    __tablename__ = "organization_requests"

    id = Column(Integer, primary_key=True)
    requested_by = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    organization_name = Column(String(160), nullable=False)
    justification = Column(Text, nullable=True)
    status = Column(String(16), nullable=False, default="pending", server_default="pending")
    reviewed_by = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_note = Column(Text, nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_org_requests_status",
        ),
        CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL "
            "AND cancelled_at IS NULL AND organization_id IS NULL) "
            "OR (status = 'approved' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
            "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL) "
            "OR (status = 'rejected' AND reviewed_by IS NOT NULL AND reviewed_by <> requested_by "
            "AND reviewed_at IS NOT NULL AND cancelled_at IS NULL AND organization_id IS NULL) "
            "OR (status = 'cancelled' AND reviewed_by IS NULL AND reviewed_at IS NULL "
            "AND cancelled_at IS NOT NULL AND organization_id IS NULL)",
            name="ck_org_requests_state_consistency",
        ),
        Index(
            "uq_org_requests_pending_requester",
            "requested_by",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "uq_org_requests_organization_id",
            "organization_id",
            unique=True,
            postgresql_where=text("organization_id IS NOT NULL"),
        ),
        Index(
            "ix_org_requests_status_created",
            "status",
            created_at.desc(),
            id.desc(),
        ),
        Index(
            "ix_org_requests_requested_by_created",
            "requested_by",
            created_at.desc(),
            id.desc(),
        ),
    )


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"

    id = Column(Integer, primary_key=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    organization = relationship("Organization", back_populates="memberships")
    user = relationship("User")

    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_membership_org_user"),
        CheckConstraint(
            "role IN ('owner', 'admin', 'recruiter', 'viewer')",
            name="ck_org_membership_role",
        ),
        Index(
            "uq_org_single_owner",
            "organization_id",
            unique=True,
            postgresql_where=text("role = 'owner'"),
        ),
    )


class OrganizationInvitation(Base):
    __tablename__ = "organization_invitations"

    id = Column(String(36), primary_key=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email = Column(String(320), nullable=False)
    role = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False, default="pending", server_default="pending")
    token_hash = Column(String(64), nullable=False, unique=True)
    invited_by = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'recruiter', 'viewer')",
            name="ck_org_invitation_role",
        ),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'revoked', 'expired')",
            name="ck_org_invitation_status",
        ),
        CheckConstraint(
            "(status = 'pending' AND accepted_at IS NULL AND revoked_at IS NULL) "
            "OR (status = 'accepted' AND accepted_at IS NOT NULL AND revoked_at IS NULL) "
            "OR (status = 'revoked' AND revoked_at IS NOT NULL AND accepted_at IS NULL) "
            "OR (status = 'expired' AND accepted_at IS NULL AND revoked_at IS NULL)",
            name="ck_org_invitation_state_consistency",
        ),
        Index(
            "uq_org_invitation_pending_email",
            "organization_id",
            func.lower(email),
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )


class JobPosting(Base):
    __tablename__ = "job_postings"
    id = Column(Integer, primary_key=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recruiter_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    required_skills = Column(ARRAY(Text), nullable=False, server_default=text("'{}'::text[]"))
    min_years_experience = Column(Integer, nullable=False, server_default="0")
    min_education_level = Column(String, nullable=False, server_default="high_school")
    is_archived = Column(Boolean, nullable=False, server_default=text("false"))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())   

    recruiter = relationship("User", back_populates="job_postings")
    organization = relationship("Organization")
    resumes = relationship("Resume", back_populates="job")
    
    __table_args__ = (
        CheckConstraint("min_years_experience >= 0", name="ck_job_postings_min_years_nonneg"),
        CheckConstraint(
            "min_education_level IN (" + ", ".join(f"'{l}'" for l in EDUCATION_LEVELS) + ")",
            name="ck_job_postings_min_education_level",
        ),
    )


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("job_postings.id"), nullable=False)
    filename = Column(String, nullable=False)
    # Legacy nullable column added in migration 2d5a8c1f4b7e; retained non-destructively
    # so ORM metadata stays aligned with existing PostgreSQL schemas.
    stored_filename = Column(String, nullable=True)
    raw_text = Column(Text, nullable=True)
    parsed_data = Column(Text, nullable=True)
    status = Column(String, nullable=False,server_default="processing")
    failure_reason = Column(Text,nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    job = relationship("JobPosting", back_populates="resumes")
    score = relationship("MatchScore", back_populates="resume", uselist=False)
    
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'processing', 'done', 'failed')", name="ck_resumes_status"),
        Index("ix_resumes_job_id_status", "job_id", "status"),
        Index("ix_resumes_uploaded_at", "uploaded_at"),
        Index(
            "uq_resumes_job_filename_active",
            "job_id",
            "filename",
            unique=True,
            postgresql_where=text("status IN ('queued', 'processing', 'done')"),
        ),
    )


class ResumeBatch(Base):
    __tablename__ = "resume_batches"

    id = Column(String(36), primary_key=True)
    job_id = Column(Integer, ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    job = relationship("JobPosting")
    items = relationship("ResumeBatchItem", back_populates="batch", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_resume_batches_job_created", job_id, created_at.desc(), id.desc()),
        Index("ix_resume_batches_created_at", "created_at"),
    )


class ResumeBatchItem(Base):
    __tablename__ = "resume_batch_items"

    id = Column(Integer, primary_key=True)
    batch_id = Column(String(36), ForeignKey("resume_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    resume_id = Column(Integer, ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True, index=True)
    filename = Column(String(255), nullable=False)
    storage_key = Column(String(255), nullable=True)
    status = Column(String(16), nullable=False)
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    batch = relationship("ResumeBatch", back_populates="items")
    resume = relationship("Resume")

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'processing', 'done', 'failed')",
            name="ck_resume_batch_items_status",
        ),
        Index(
            "ix_resume_batch_items_active_status",
            "status",
            "id",
            postgresql_where=text("status IN ('queued', 'processing')"),
        ),
    )


class MatchScore(Base):
    __tablename__ = "match_scores"

    id = Column(Integer, primary_key=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"), unique=True, nullable=False)
    overall_score = Column(Float, nullable=False)
    skills_score = Column(Float, nullable=True)
    experience_score = Column(Float, nullable=True)
    scored_at = Column(DateTime(timezone=True), server_default=func.now())

    resume = relationship("Resume", back_populates="score")
    
    
class ScoringRun(Base):
    __tablename__ = "scoring_runs"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False)
    method = Column(String, nullable=False)
    weights = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    resume_count = Column(Integer, nullable=False, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_scoring_runs_job_id_id", job_id, id.desc()),
    )


class ScoringResult(Base):
    __tablename__ = "scoring_results"

    id = Column(Integer, primary_key=True)
    scoring_run_id = Column(Integer, ForeignKey("scoring_runs.id", ondelete="CASCADE"), nullable=False)
    resume_id = Column(Integer, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True)
    skills_score = Column(Float, nullable=False)
    experience_score = Column(Float, nullable=False)
    education_score = Column(Float, nullable=False)
    semantic_score = Column(Float, nullable=False)
    overall_score = Column(Float, nullable=False)
    matched_skills = Column(ARRAY(Text), nullable=False, server_default=text("'{}'::text[]"))
    missing_skills = Column(ARRAY(Text), nullable=False, server_default=text("'{}'::text[]"))
    relevant_experience_years = Column(Float, nullable=True)

    __table_args__ = (
        UniqueConstraint("scoring_run_id", "resume_id", name="uq_scoring_results_run_resume"),
        Index("ix_scoring_results_run_rank", scoring_run_id, overall_score.desc(), resume_id),
    )


class CandidateDecision(Base):
    __tablename__ = "candidate_decisions"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False)
    resume_id = Column(Integer, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True)
    stage = Column(String(32), nullable=False, default="unreviewed", server_default="unreviewed")
    notes = Column(Text, nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("job_id", "resume_id", name="uq_candidate_decision_job_resume"),
        CheckConstraint(
            "stage IN ('unreviewed', 'shortlisted', 'interview', 'rejected', 'hired')",
            name="ck_candidate_decision_stage",
        ),
    )
