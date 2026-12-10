"""Read-only database & queue inspection queries for /ops-admin (redacts secrets and CV PII)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.config import settings
from app.core.security import mask_email
from app.models.models import (
    AuthOtpChallenge,
    JobPosting,
    Organization,
    OrganizationMembership,
    OrganizationRequest,
    RefreshToken,
    Resume,
    ResumeBatch,
    ResumeBatchItem,
    ScoringResult,
    ScoringRun,
    User,
    UserOAuthAccount,
)
from app.services.resume_queue import (
    get_redis_connection,
    get_resume_queue,
    get_scoring_queue,
    get_worker_fleet_status,
)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _redis_status() -> dict:
    try:
        conn = get_redis_connection()
        conn.ping()
        fleet = get_worker_fleet_status(conn)
        resume_q = get_resume_queue(conn)
        scoring_q = get_scoring_queue(conn)
        return {
            "status": "connected",
            "worker_lock_active": bool(fleet["active"]),
            "worker_lock_ttl": fleet["ttl"],
            "active_workers": int(fleet["active_workers"]),
            "queued_jobs": int(resume_q.count) + int(scoring_q.count),
            "started_jobs": int(resume_q.started_job_registry.count)
            + int(scoring_q.started_job_registry.count),
            "failed_jobs": int(resume_q.failed_job_registry.count)
            + int(scoring_q.failed_job_registry.count),
        }
    except Exception:
        return {
            "status": "unavailable",
            "worker_lock_active": False,
            "worker_lock_ttl": None,
            "active_workers": 0,
            "queued_jobs": None,
            "started_jobs": None,
            "failed_jobs": None,
        }


def get_system_overview(db: Session) -> dict:
    """Aggregate health, queue, model, and retention telemetry without PII or secrets."""
    db_status = "connected"
    alembic_version = "unknown"
    try:
        db.execute(text("SELECT 1"))
        try:
            ver = db.execute(
                text("SELECT version_num FROM public.alembic_version LIMIT 1")
            ).scalar()
            if ver:
                alembic_version = str(ver)
        except SQLAlchemyError:
            db.rollback()
            alembic_version = "unavailable"
    except SQLAlchemyError:
        db.rollback()
        return {
            "database_status": "disconnected",
            "alembic_version": "unavailable",
            "redis": _redis_status(),
            "counts": {
                "total_users": 0,
                "active_users": 0,
                "inactive_users": 0,
                "platform_admins": 0,
                "total_orgs": 0,
                "active_orgs": 0,
                "suspended_orgs": 0,
                "pending_requests": 0,
                "total_jobs": 0,
                "archived_jobs": 0,
                "resumes_total": 0,
                "resumes": {"queued": 0, "processing": 0, "done": 0, "failed": 0},
                "total_batches": 0,
                "total_scoring_runs": 0,
                "expired_resumes": 0,
                "expired_batches": 0,
            },
            "retention_days": settings.RESUME_RETENTION_DAYS,
        }

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=settings.RESUME_RETENTION_DAYS)

    total_users = db.query(func.count(User.id)).scalar() or 0
    active_users = db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    platform_admins = (
        db.query(func.count(User.id)).filter(User.is_platform_admin.is_(True)).scalar() or 0
    )

    total_orgs = db.query(func.count(Organization.id)).scalar() or 0
    suspended_orgs = (
        db.query(func.count(Organization.id))
        .filter(Organization.status == "suspended")
        .scalar()
        or 0
    )
    pending_requests = (
        db.query(func.count(OrganizationRequest.id))
        .filter(OrganizationRequest.status == "pending")
        .scalar()
        or 0
    )

    total_jobs = db.query(func.count(JobPosting.id)).scalar() or 0
    archived_jobs = (
        db.query(func.count(JobPosting.id))
        .filter(JobPosting.is_archived.is_(True))
        .scalar()
        or 0
    )

    resume_status_rows = (
        db.query(Resume.status, func.count(Resume.id)).group_by(Resume.status).all()
    )
    resume_counts = {"queued": 0, "processing": 0, "done": 0, "failed": 0}
    for status_name, count in resume_status_rows:
        if status_name in resume_counts:
            resume_counts[status_name] = int(count)

    total_batches = db.query(func.count(ResumeBatch.id)).scalar() or 0
    total_scoring_runs = db.query(func.count(ScoringRun.id)).scalar() or 0
    expired_resumes = (
        db.query(func.count(Resume.id)).filter(Resume.uploaded_at < cutoff).scalar() or 0
    )
    expired_batches = (
        db.query(func.count(ResumeBatch.id))
        .filter(ResumeBatch.created_at < cutoff)
        .scalar()
        or 0
    )

    return {
        "database_status": db_status,
        "alembic_version": alembic_version,
        "redis": _redis_status(),
        "counts": {
            "total_users": int(total_users),
            "active_users": int(active_users),
            "inactive_users": int(total_users) - int(active_users),
            "platform_admins": int(platform_admins),
            "total_orgs": int(total_orgs),
            "active_orgs": int(total_orgs) - int(suspended_orgs),
            "suspended_orgs": int(suspended_orgs),
            "pending_requests": int(pending_requests),
            "total_jobs": int(total_jobs),
            "archived_jobs": int(archived_jobs),
            "resumes_total": sum(resume_counts.values()),
            "resumes": resume_counts,
            "total_batches": int(total_batches),
            "total_scoring_runs": int(total_scoring_runs),
            "expired_resumes": int(expired_resumes),
            "expired_batches": int(expired_batches),
        },
        "retention_days": settings.RESUME_RETENTION_DAYS,
    }


def list_users_overview(
    db: Session,
    *,
    q: str = "",
    status_filter: str = "all",
    limit: int = 100,
) -> list[dict]:
    query = db.query(
        User.id,
        User.email,
        User.full_name,
        User.is_active,
        User.is_platform_admin,
        User.two_factor_enabled,
        User.email_verified_at,
        User.deleted_at,
        User.created_at,
    )
    cleaned_q = q.strip().lower()
    if cleaned_q:
        like_term = f"%{_escape_like(cleaned_q)}%"
        query = query.filter(
            func.lower(User.email).like(like_term, escape="\\")
            | func.lower(func.coalesce(User.full_name, "")).like(like_term, escape="\\")
        )
    if status_filter == "active":
        query = query.filter(User.is_active.is_(True))
    elif status_filter == "inactive":
        query = query.filter(User.is_active.is_(False))
    elif status_filter == "platform_admin":
        query = query.filter(User.is_platform_admin.is_(True))

    rows = query.order_by(User.id.desc()).limit(limit).all()
    if not rows:
        return []

    user_ids = [row.id for row in rows]
    now = datetime.now(timezone.utc)
    session_counts = dict(
        db.query(RefreshToken.user_id, func.count(RefreshToken.id))
        .filter(
            RefreshToken.user_id.in_(user_ids),
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
        .group_by(RefreshToken.user_id)
        .all()
    )
    oauth_rows = (
        db.query(UserOAuthAccount.user_id, UserOAuthAccount.provider)
        .filter(UserOAuthAccount.user_id.in_(user_ids))
        .all()
    )
    oauth_by_user: dict[int, list[str]] = {}
    for uid, provider in oauth_rows:
        oauth_by_user.setdefault(uid, []).append(provider)

    return [
        {
            "id": row.id,
            "email": row.email,
            "full_name": row.full_name,
            "is_active": row.is_active,
            "is_platform_admin": row.is_platform_admin,
            "two_factor_enabled": row.two_factor_enabled,
            "email_verified_at": row.email_verified_at,
            "deleted_at": row.deleted_at,
            "created_at": row.created_at,
            "active_sessions": int(session_counts.get(row.id, 0)),
            "oauth_providers": sorted(oauth_by_user.get(row.id, [])),
        }
        for row in rows
    ]


def list_recent_otp_challenges(db: Session, *, limit: int = 40) -> list[dict]:
    """Return masked OTP challenge audit metadata without code hashes or staged payloads."""
    rows = (
        db.query(
            AuthOtpChallenge.id,
            AuthOtpChallenge.email,
            AuthOtpChallenge.purpose,
            AuthOtpChallenge.attempts,
            AuthOtpChallenge.max_attempts,
            AuthOtpChallenge.expires_at,
            AuthOtpChallenge.consumed_at,
            AuthOtpChallenge.created_at,
        )
        .order_by(AuthOtpChallenge.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": row.id,
            "masked_email": mask_email(row.email),
            "purpose": row.purpose,
            "attempts": row.attempts,
            "max_attempts": row.max_attempts,
            "expires_at": row.expires_at,
            "consumed_at": row.consumed_at,
            "created_at": row.created_at,
        }
        for row in rows
    ]


def list_organizations_overview(
    db: Session,
    *,
    q: str = "",
    status_filter: str = "all",
    limit: int = 100,
) -> list[dict]:
    query = db.query(Organization)
    cleaned_q = q.strip().lower()
    if cleaned_q:
        query = query.filter(
            func.lower(Organization.name).like(f"%{_escape_like(cleaned_q)}%", escape="\\")
        )
    if status_filter in {"active", "suspended"}:
        query = query.filter(Organization.status == status_filter)

    orgs = query.order_by(Organization.id.desc()).limit(limit).all()
    if not orgs:
        return []

    org_ids = [org.id for org in orgs]
    member_counts = dict(
        db.query(
            OrganizationMembership.organization_id,
            func.count(OrganizationMembership.id),
        )
        .filter(OrganizationMembership.organization_id.in_(org_ids))
        .group_by(OrganizationMembership.organization_id)
        .all()
    )
    job_counts = dict(
        db.query(JobPosting.organization_id, func.count(JobPosting.id))
        .filter(JobPosting.organization_id.in_(org_ids))
        .group_by(JobPosting.organization_id)
        .all()
    )
    membership_rows = (
        db.query(OrganizationMembership, User.id, User.email, User.is_active)
        .join(User, User.id == OrganizationMembership.user_id)
        .filter(OrganizationMembership.organization_id.in_(org_ids))
        .order_by(User.id.asc())
        .all()
    )
    owners_by_org: dict[int, tuple[int, str, bool]] = {}
    recoverable_by_org: dict[int, list[dict]] = {}
    for membership, uid, email, is_active in membership_rows:
        if membership.role == "owner":
            owners_by_org[membership.organization_id] = (uid, email, is_active)
        elif is_active:
            recoverable_by_org.setdefault(membership.organization_id, []).append(
                {"user_id": uid, "email": email, "role": membership.role}
            )

    result = []
    for org in orgs:
        owner_info = owners_by_org.get(org.id)
        result.append(
            {
                "id": org.id,
                "name": org.name,
                "status": org.status,
                "created_at": org.created_at,
                "suspended_at": org.suspended_at,
                "owner_id": owner_info[0] if owner_info else None,
                "owner_email": owner_info[1] if owner_info else None,
                "owner_is_active": owner_info[2] if owner_info else None,
                "member_count": int(member_counts.get(org.id, 0)),
                "job_count": int(job_counts.get(org.id, 0)),
                "recoverable_members": recoverable_by_org.get(org.id, []),
            }
        )
    return result


def list_org_requests_overview(
    db: Session,
    *,
    status_filter: str = "all",
    limit: int = 100,
) -> list[dict]:
    requester = aliased(User)
    query = db.query(
        OrganizationRequest.id,
        OrganizationRequest.organization_name,
        OrganizationRequest.justification,
        OrganizationRequest.status,
        OrganizationRequest.review_note,
        OrganizationRequest.organization_id,
        OrganizationRequest.created_at,
        OrganizationRequest.reviewed_at,
        requester.email.label("requester_email"),
    ).join(requester, requester.id == OrganizationRequest.requested_by)

    if status_filter in {"pending", "approved", "rejected", "cancelled"}:
        query = query.filter(OrganizationRequest.status == status_filter)

    rows = (
        query.order_by(OrganizationRequest.created_at.desc(), OrganizationRequest.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": row.id,
            "organization_name": row.organization_name,
            "requester_email": row.requester_email,
            "justification": row.justification,
            "status": row.status,
            "review_note": row.review_note,
            "organization_id": row.organization_id,
            "created_at": row.created_at,
            "reviewed_at": row.reviewed_at,
        }
        for row in rows
    ]


def get_pipeline_overview(db: Session, *, limit: int = 50) -> dict:
    """Return queue batch & resume metadata without raw CV text, parsed JSON, or storage keys."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=settings.RESUME_RETENTION_DAYS)

    expired_resumes = (
        db.query(func.count(Resume.id)).filter(Resume.uploaded_at < cutoff).scalar() or 0
    )
    expired_batches = (
        db.query(func.count(ResumeBatch.id))
        .filter(ResumeBatch.created_at < cutoff)
        .scalar()
        or 0
    )

    batches = (
        db.query(
            ResumeBatch.id,
            ResumeBatch.job_id,
            ResumeBatch.created_at,
            JobPosting.title.label("job_title"),
        )
        .join(JobPosting, JobPosting.id == ResumeBatch.job_id)
        .order_by(ResumeBatch.created_at.desc(), ResumeBatch.id.desc())
        .limit(25)
        .all()
    )
    batch_ids = [b.id for b in batches]
    batch_item_counts: dict[str, dict[str, int]] = {}
    if batch_ids:
        for batch_id, st, cnt in (
            db.query(
                ResumeBatchItem.batch_id,
                ResumeBatchItem.status,
                func.count(ResumeBatchItem.id),
            )
            .filter(ResumeBatchItem.batch_id.in_(batch_ids))
            .group_by(ResumeBatchItem.batch_id, ResumeBatchItem.status)
            .all()
        ):
            bucket = batch_item_counts.setdefault(
                batch_id, {"queued": 0, "processing": 0, "done": 0, "failed": 0}
            )
            if st in bucket:
                bucket[st] = int(cnt)

    recent_batches = [
        {
            "id": b.id,
            "job_id": b.job_id,
            "job_title": b.job_title,
            "created_at": b.created_at,
            "counts": batch_item_counts.get(
                b.id, {"queued": 0, "processing": 0, "done": 0, "failed": 0}
            ),
        }
        for b in batches
    ]

    recent_resumes = [
        {
            "id": row.id,
            "job_id": row.job_id,
            "filename": row.filename,
            "status": row.status,
            "failure_reason": row.failure_reason,
            "uploaded_at": row.uploaded_at,
        }
        for row in db.query(
            Resume.id,
            Resume.job_id,
            Resume.filename,
            Resume.status,
            Resume.failure_reason,
            Resume.uploaded_at,
        )
        .order_by(Resume.uploaded_at.desc(), Resume.id.desc())
        .limit(limit)
        .all()
    ]

    return {
        "redis": _redis_status(),
        "retention_days": settings.RESUME_RETENTION_DAYS,
        "expired_resumes": int(expired_resumes),
        "expired_batches": int(expired_batches),
        "recent_batches": recent_batches,
        "recent_resumes": recent_resumes,
    }


def list_scoring_runs_overview(db: Session, *, limit: int = 50) -> list[dict]:
    """Return aggregate scoring run telemetry without candidate PII or resume text."""
    runs = (
        db.query(
            ScoringRun.id,
            ScoringRun.job_id,
            ScoringRun.method,
            ScoringRun.weights,
            ScoringRun.resume_count,
            ScoringRun.created_at,
            JobPosting.title.label("job_title"),
            Organization.name.label("organization_name"),
        )
        .join(JobPosting, JobPosting.id == ScoringRun.job_id)
        .join(Organization, Organization.id == JobPosting.organization_id)
        .order_by(ScoringRun.id.desc())
        .limit(limit)
        .all()
    )
    if not runs:
        return []

    run_ids = [r.id for r in runs]
    agg_rows = (
        db.query(
            ScoringResult.scoring_run_id,
            func.count(ScoringResult.id),
            func.avg(ScoringResult.overall_score),
            func.max(ScoringResult.overall_score),
        )
        .filter(ScoringResult.scoring_run_id.in_(run_ids))
        .group_by(ScoringResult.scoring_run_id)
        .all()
    )
    agg_by_run = {
        run_id: {
            "result_count": int(cnt),
            "avg_score": round(float(avg_val), 2) if avg_val is not None else None,
            "max_score": round(float(max_val), 2) if max_val is not None else None,
        }
        for run_id, cnt, avg_val, max_val in agg_rows
    }

    return [
        {
            "id": r.id,
            "job_id": r.job_id,
            "job_title": r.job_title,
            "organization_name": r.organization_name,
            "method": r.method,
            "weights": r.weights,
            "resume_count": r.resume_count,
            "created_at": r.created_at,
            "stats": agg_by_run.get(
                r.id, {"result_count": 0, "avg_score": None, "max_score": None}
            ),
        }
        for r in runs
    ]
