"""FastAPI Ops Admin router mounted at settings.OPS_ADMIN_PATH (server-rendered Jinja2)."""
from datetime import datetime, timezone
import logging
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from redis.exceptions import RedisError
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import is_ops_actor_email
from app.core.security import normalize_email
from app.database import get_db
from app.models.models import Organization, OrganizationMembership, RefreshToken, User
from app.ops_admin.auth import (
    OPS_FLASH_COOKIE_NAME,
    OpsActorConflictError,
    apply_ops_security_headers,
    check_ops_login_rate_limit,
    clear_flash_cookie,
    clear_ops_session_cookie,
    client_ip_from_request,
    create_ops_session_token,
    get_or_create_ops_actor,
    read_flash,
    read_ops_session,
    record_ops_login_failure,
    set_flash_cookie,
    set_ops_session_cookie,
    verify_csrf_token,
    verify_ops_credentials,
)
from app.ops_admin.queries import (
    get_pipeline_overview,
    get_system_overview,
    list_org_requests_overview,
    list_organizations_overview,
    list_recent_otp_challenges,
    list_scoring_runs_overview,
    list_users_overview,
)
from app.services.organization_lifecycle import (
    delete_organization_as_platform_admin,
    reactivate_organization,
    recover_organization_ownership,
    suspend_organization,
    update_organization_as_platform_admin,
)
from app.services.organization_requests import (
    approve_organization_request,
    reject_organization_request,
)
from app.services.quotas import enforce_user_organization_ownership_limit
from app.services.resume_queue import (
    enqueue_pending_resume_items,
    fail_interrupted_resume_items,
    get_redis_connection,
    get_worker_fleet_status,
)
from app.services.resume_retention import (
    delete_expired_auth_artifacts,
    delete_expired_batches,
    delete_expired_resumes,
    delete_expired_upload_files,
)
from app.services.resume_uploads import UPLOAD_DIR

logger = logging.getLogger(__name__)
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _ensure_enabled() -> None:
    if not settings.OPS_ADMIN_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


def _ops_url(subpath: str = "", **params: str) -> str:
    base = settings.OPS_ADMIN_PATH
    target = f"{base}{subpath}" if subpath else f"{base}/"
    filtered = {k: v for k, v in params.items() if v}
    if filtered:
        return f"{target}?{urlencode(filtered)}"
    return target


def _redirect_with_flash(subpath: str, level: str, message: str, **params: str):
    response = RedirectResponse(
        url=_ops_url(subpath, **params),
        status_code=status.HTTP_303_SEE_OTHER,
    )
    set_flash_cookie(response, level, message)
    return apply_ops_security_headers(response)


def _render_template(
    request: Request,
    template_name: str,
    context: dict,
    *,
    status_code: int = 200,
    consume_flash: bool = True,
):
    has_flash_cookie = bool(consume_flash and request.cookies.get(OPS_FLASH_COOKIE_NAME))
    flash = read_flash(request) if has_flash_cookie else None
    render_context = {
        **context,
        "base_path": settings.OPS_ADMIN_PATH,
        "app_name": settings.APP_NAME,
        "debug_mode": settings.DEBUG,
    }
    if flash:
        render_context["flash"] = flash
    response = templates.TemplateResponse(
        request=request,
        name=template_name,
        context=render_context,
        status_code=status_code,
    )
    if has_flash_cookie:
        clear_flash_cookie(response)
    return apply_ops_security_headers(response)


def _require_ops_post_session(request: Request) -> dict[str, str]:
    session = read_ops_session(request)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ops admin session required",
        )
    return session


def _require_csrf(session: dict[str, str], csrf_token: str | None) -> None:
    if not verify_csrf_token(session, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF token",
        )


router = APIRouter(
    prefix=settings.OPS_ADMIN_PATH,
    dependencies=[Depends(_ensure_enabled)],
    include_in_schema=False,
)


@router.get("/login")
def login_page(request: Request):
    if read_ops_session(request) is not None:
        resp = RedirectResponse(url=_ops_url("/"), status_code=status.HTTP_303_SEE_OTHER)
        return apply_ops_security_headers(resp)
    return _render_template(
        request,
        "login.html",
        {"title": "Sign in", "error": None, "username": ""},
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
):
    client_ip = client_ip_from_request(request)
    if not check_ops_login_rate_limit(client_ip):
        logger.warning("ops_admin_login_rate_limited ip=%s", client_ip)
        return _render_template(
            request,
            "login.html",
            {
                "title": "Sign in",
                "error": "Too many failed login attempts. Wait before trying again.",
                "username": username.strip(),
            },
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            consume_flash=False,
        )

    if not verify_ops_credentials(username, password):
        record_ops_login_failure(client_ip)
        logger.warning("ops_admin_login_failed ip=%s", client_ip)
        return _render_template(
            request,
            "login.html",
            {
                "title": "Sign in",
                "error": "Invalid ops administrator credentials.",
                "username": username.strip(),
            },
            status_code=status.HTTP_401_UNAUTHORIZED,
            consume_flash=False,
        )

    session_token, _ = create_ops_session_token(username.strip())
    response = RedirectResponse(url=_ops_url("/"), status_code=status.HTTP_303_SEE_OTHER)
    set_ops_session_cookie(response, session_token)
    set_flash_cookie(response, "success", "Signed in to backend ops console.")
    logger.info("ops_admin_login_success actor=%s", username.strip())
    return apply_ops_security_headers(response)


@router.post("/logout")
def logout_submit(
    request: Request,
    csrf_token: str = Form(default=""),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    logger.info("ops_admin_logout actor=%s", session["username"])
    response = RedirectResponse(
        url=_ops_url("/login"),
        status_code=status.HTTP_303_SEE_OTHER,
    )
    clear_ops_session_cookie(response)
    set_flash_cookie(response, "info", "Signed out of backend ops console.")
    return apply_ops_security_headers(response)


@router.get("")
@router.get("/")
def overview_page(request: Request, db: Session = Depends(get_db)):
    session = read_ops_session(request)
    if session is None:
        resp = RedirectResponse(url=_ops_url("/login"), status_code=status.HTTP_303_SEE_OTHER)
        return apply_ops_security_headers(resp)
    return _render_template(
        request,
        "overview.html",
        {
            "title": "Overview",
            "active_nav": "overview",
            "session": session,
            "overview": get_system_overview(db),
        },
    )


@router.get("/users")
def users_page(
    request: Request,
    q: str = Query(default="", max_length=100),
    status_filter: str = Query(default="all", alias="status"),
    db: Session = Depends(get_db),
):
    session = read_ops_session(request)
    if session is None:
        resp = RedirectResponse(url=_ops_url("/login"), status_code=status.HTTP_303_SEE_OTHER)
        return apply_ops_security_headers(resp)
    return _render_template(
        request,
        "users.html",
        {
            "title": "Users & Auth Audit",
            "active_nav": "users",
            "session": session,
            "q": q,
            "status_filter": status_filter,
            "users": list_users_overview(db, q=q, status_filter=status_filter),
            "otp_challenges": list_recent_otp_challenges(db),
        },
    )


@router.post("/users/{user_id}/toggle-active")
def toggle_user_active(
    user_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)

    target = db.query(User).filter(User.id == user_id).with_for_update().first()
    if target is None:
        return _redirect_with_flash("/users", "error", f"User #{user_id} not found.")
    if is_ops_actor_email(target.email):
        db.rollback()
        return _redirect_with_flash(
            "/users", "error", "Cannot deactivate the system ops actor account."
        )
    if target.deleted_at is not None:
        db.rollback()
        return _redirect_with_flash(
            "/users", "error", "Cannot reactivate a deleted user account."
        )

    target.is_active = not bool(target.is_active)
    revoked_count = 0
    if not target.is_active:
        target.token_version = int(target.token_version or 0) + 1
        revoked_count = int(
            db.query(RefreshToken)
            .filter(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
            .update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
        )
    db.commit()
    action = "activated" if target.is_active else f"deactivated (revoked {revoked_count} session(s))"
    logger.info(
        "ops_admin_action actor=%s action=toggle_user_active target_user_id=%s active=%s",
        session["username"],
        target.id,
        target.is_active,
    )
    return _redirect_with_flash("/users", "success", f"User #{target.id} {action}.")


@router.post("/users/{user_id}/revoke-sessions")
def revoke_user_sessions(
    user_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)

    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        return _redirect_with_flash("/users", "error", f"User #{user_id} not found.")

    target.token_version = int(target.token_version or 0) + 1
    revoked_count = int(
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    )
    db.commit()
    logger.info(
        "ops_admin_action actor=%s action=revoke_user_sessions target_user_id=%s count=%s",
        session["username"],
        target.id,
        revoked_count,
    )
    return _redirect_with_flash(
        "/users",
        "success",
        f"Revoked {revoked_count} active refresh token(s) for user #{target.id}.",
    )


@router.get("/organizations")
def organizations_page(
    request: Request,
    q: str = Query(default="", max_length=100),
    org_status: str = Query(default="all"),
    req_status: str = Query(default="all"),
    db: Session = Depends(get_db),
):
    session = read_ops_session(request)
    if session is None:
        resp = RedirectResponse(url=_ops_url("/login"), status_code=status.HTTP_303_SEE_OTHER)
        return apply_ops_security_headers(resp)
    return _render_template(
        request,
        "organizations.html",
        {
            "title": "Organizations & Requests",
            "active_nav": "organizations",
            "session": session,
            "q": q,
            "org_status": org_status,
            "req_status": req_status,
            "organizations": list_organizations_overview(
                db, q=q, status_filter=org_status
            ),
            "requests": list_org_requests_overview(db, status_filter=req_status),
        },
    )


@router.post("/organizations/create")
def create_organization_action(
    request: Request,
    csrf_token: str = Form(default=""),
    name: str = Form(default=""),
    owner_email: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)

    clean_name = name.strip()
    clean_owner_email = normalize_email(owner_email) if owner_email.strip() else ""
    if len(clean_name) < 2 or len(clean_name) > 160:
        return _redirect_with_flash(
            "/organizations", "error", "Organization name must be 2-160 characters."
        )
    if not clean_owner_email:
        return _redirect_with_flash(
            "/organizations", "error", "Initial owner email is required."
        )
    if is_ops_actor_email(clean_owner_email):
        return _redirect_with_flash(
            "/organizations", "error", "Cannot assign the system ops actor as an organization owner."
        )

    try:
        actor = get_or_create_ops_actor(db)
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))

    owner_user = (
        db.query(User)
        .filter(func.lower(User.email) == clean_owner_email)
        .with_for_update()
        .first()
    )
    if owner_user is None:
        db.rollback()
        return _redirect_with_flash(
            "/organizations", "error", f"Owner user '{clean_owner_email}' not found."
        )
    if not owner_user.is_active:
        db.rollback()
        return _redirect_with_flash(
            "/organizations", "error", "Initial owner account must be active."
        )
    try:
        enforce_user_organization_ownership_limit(db, owner_user, is_self=False)
    except HTTPException as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc.detail))

    organization = Organization(name=clean_name, created_by=actor.id, status="active")
    try:
        db.add(organization)
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=owner_user.id,
                role="owner",
            )
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("ops_admin_action action=create_org failed")
        return _redirect_with_flash(
            "/organizations", "error", "Could not create organization due to database error."
        )

    logger.info(
        "ops_admin_action actor=%s action=create_org org_id=%s owner_user_id=%s",
        session["username"],
        organization.id,
        owner_user.id,
    )
    return _redirect_with_flash(
        "/organizations",
        "success",
        f"Created organization '{organization.name}' (#{organization.id}).",
    )


@router.post("/organizations/{org_id}/suspend")
def suspend_organization_action(
    org_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    try:
        actor = get_or_create_ops_actor(db)
        status_out = suspend_organization(db, org_id, actor)
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    logger.info(
        "ops_admin_action actor=%s action=suspend_org org_id=%s",
        session["username"],
        org_id,
    )
    return _redirect_with_flash(
        "/organizations", "success", f"Suspended organization '{status_out.name}' (#{org_id})."
    )


@router.post("/organizations/{org_id}/reactivate")
def reactivate_organization_action(
    org_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    try:
        actor = get_or_create_ops_actor(db)
        status_out = reactivate_organization(db, org_id, actor)
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    logger.info(
        "ops_admin_action actor=%s action=reactivate_org org_id=%s",
        session["username"],
        org_id,
    )
    return _redirect_with_flash(
        "/organizations", "success", f"Reactivated organization '{status_out.name}' (#{org_id})."
    )


@router.post("/organizations/{org_id}/recover-ownership")
def recover_ownership_action(
    org_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    new_owner_user_id: int = Form(...),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    clean_reason = reason.strip()
    if len(clean_reason) > 500:
        return _redirect_with_flash(
            "/organizations", "error", "Recovery reason must be 500 characters or fewer."
        )
    target_owner = db.query(User.id, User.email).filter(User.id == new_owner_user_id).first()
    if target_owner is not None and is_ops_actor_email(target_owner.email):
        return _redirect_with_flash(
            "/organizations", "error", "Cannot transfer organization ownership to the system ops actor."
        )
    try:
        actor = get_or_create_ops_actor(db)
        recovery = recover_organization_ownership(
            db, org_id, new_owner_user_id, clean_reason or None, actor
        )
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    logger.info(
        "ops_admin_action actor=%s action=recover_ownership org_id=%s new_owner_id=%s",
        session["username"],
        org_id,
        recovery.new_owner_user_id,
    )
    return _redirect_with_flash(
        "/organizations",
        "success",
        f"Recovered ownership of organization #{org_id} to user #{recovery.new_owner_user_id}.",
    )


@router.post("/organizations/{org_id}/rename")
def rename_organization_action(
    org_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    name: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    clean_name = name.strip()
    if not clean_name or len(clean_name) > 160:
        return _redirect_with_flash(
            "/organizations", "error", "Organization name must be 1-160 characters."
        )
    try:
        actor = get_or_create_ops_actor(db)
        updated = update_organization_as_platform_admin(db, org_id, clean_name, actor)
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    except SQLAlchemyError:
        db.rollback()
        logger.exception("ops_admin_action action=rename_org failed")
        return _redirect_with_flash(
            "/organizations", "error", "Could not rename organization due to database error."
        )
    logger.info(
        "ops_admin_action actor=%s action=rename_org org_id=%s",
        session["username"],
        org_id,
    )
    return _redirect_with_flash(
        "/organizations", "success", f"Renamed organization #{org_id} to '{updated.name}'."
    )


@router.post("/organizations/{org_id}/delete")
def delete_organization_action(
    org_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    confirm_name: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    clean_confirm = confirm_name.strip()
    if not clean_confirm or len(clean_confirm) > 160:
        return _redirect_with_flash(
            "/organizations", "error", "Confirmation name is required to delete an organization."
        )
    try:
        actor = get_or_create_ops_actor(db)
        deleted_out = delete_organization_as_platform_admin(db, org_id, clean_confirm, actor)
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    except SQLAlchemyError:
        db.rollback()
        logger.exception("ops_admin_action action=delete_org failed")
        return _redirect_with_flash(
            "/organizations", "error", "Could not delete organization due to database error."
        )
    logger.info(
        "ops_admin_action actor=%s action=delete_org org_id=%s",
        session["username"],
        org_id,
    )
    return _redirect_with_flash(
        "/organizations",
        "success",
        f"Deleted organization '{deleted_out.name}' (#{org_id}).",
    )


@router.post("/organization-requests/{request_id}/approve")
def approve_org_request_action(
    request_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    review_note: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    clean_note = review_note.strip()
    if len(clean_note) > 500:
        return _redirect_with_flash(
            "/organizations", "error", "Review note must be 500 characters or fewer."
        )
    try:
        actor = get_or_create_ops_actor(db)
        approved = approve_organization_request(
            db, request_id, actor, clean_note or None
        )
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    logger.info(
        "ops_admin_action actor=%s action=approve_org_request request_id=%s org_id=%s",
        session["username"],
        request_id,
        approved.organization_id,
    )
    return _redirect_with_flash(
        "/organizations",
        "success",
        f"Approved request #{request_id} -> Organization #{approved.organization_id}.",
    )


@router.post("/organization-requests/{request_id}/reject")
def reject_org_request_action(
    request_id: int,
    request: Request,
    csrf_token: str = Form(default=""),
    reason: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    clean_reason = reason.strip()
    if len(clean_reason) > 500:
        return _redirect_with_flash(
            "/organizations", "error", "Rejection reason must be 500 characters or fewer."
        )
    try:
        actor = get_or_create_ops_actor(db)
        reject_organization_request(db, request_id, actor, clean_reason or None)
    except OpsActorConflictError as exc:
        db.rollback()
        return _redirect_with_flash("/organizations", "error", str(exc))
    except HTTPException as exc:
        return _redirect_with_flash("/organizations", "error", str(exc.detail))
    logger.info(
        "ops_admin_action actor=%s action=reject_org_request request_id=%s",
        session["username"],
        request_id,
    )
    return _redirect_with_flash(
        "/organizations", "success", f"Rejected organization request #{request_id}."
    )


@router.get("/pipeline")
def pipeline_page(request: Request, db: Session = Depends(get_db)):
    session = read_ops_session(request)
    if session is None:
        resp = RedirectResponse(url=_ops_url("/login"), status_code=status.HTTP_303_SEE_OTHER)
        return apply_ops_security_headers(resp)
    return _render_template(
        request,
        "pipeline.html",
        {
            "title": "Queue & Retention",
            "active_nav": "pipeline",
            "session": session,
            "pipeline": get_pipeline_overview(db),
        },
    )


@router.post("/pipeline/reconcile-queued")
def reconcile_queued_action(
    request: Request,
    csrf_token: str = Form(default=""),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    try:
        recovered = enqueue_pending_resume_items()
    except (RedisError, OSError) as exc:
        logger.error("ops_admin_action action=reconcile_queued failed error=%s", type(exc).__name__)
        return _redirect_with_flash(
            "/pipeline", "error", "Redis is unavailable; could not re-enqueue queued resumes."
        )
    logger.info(
        "ops_admin_action actor=%s action=reconcile_queued count=%s",
        session["username"],
        recovered,
    )
    return _redirect_with_flash(
        "/pipeline", "success", f"Re-enqueued {recovered} pending queued resume item(s)."
    )


@router.post("/pipeline/fail-interrupted")
def fail_interrupted_action(
    request: Request,
    csrf_token: str = Form(default=""),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    try:
        conn = get_redis_connection()
        worker_active = bool(get_worker_fleet_status(conn)["active"])
    except (RedisError, OSError) as exc:
        logger.error("ops_admin_action action=fail_interrupted redis_error=%s", type(exc).__name__)
        return _redirect_with_flash(
            "/pipeline",
            "error",
            "Redis is unavailable; cannot verify worker lock before failing processing items.",
        )
    if worker_active:
        return _redirect_with_flash(
            "/pipeline",
            "error",
            "Cannot mark interrupted items as failed while a resume worker is actively running.",
        )

    try:
        interrupted = fail_interrupted_resume_items()
    except (SQLAlchemyError, OSError) as exc:
        logger.error("ops_admin_action action=fail_interrupted failed error=%s", type(exc).__name__)
        return _redirect_with_flash(
            "/pipeline", "error", "Could not mark interrupted items as failed."
        )
    logger.info(
        "ops_admin_action actor=%s action=fail_interrupted count=%s",
        session["username"],
        interrupted,
    )
    return _redirect_with_flash(
        "/pipeline", "success", f"Marked {interrupted} interrupted item(s) as failed."
    )


@router.post("/pipeline/run-retention")
def run_retention_action(
    request: Request,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
):
    session = _require_ops_post_session(request)
    _require_csrf(session, csrf_token)
    try:
        deleted_resumes = delete_expired_resumes(db)
        deleted_batches = delete_expired_batches(db)
        deleted_tokens, deleted_challenges = delete_expired_auth_artifacts(db)
        db.commit()
        deleted_files = delete_expired_upload_files(UPLOAD_DIR)
    except (SQLAlchemyError, OSError) as exc:
        db.rollback()
        logger.error("ops_admin_action action=run_retention failed error=%s", type(exc).__name__)
        return _redirect_with_flash(
            "/pipeline", "error", "Retention cleanup could not be completed."
        )
    logger.info(
        "ops_admin_action actor=%s action=run_retention resumes=%s batches=%s tokens=%s otp=%s files=%s",
        session["username"],
        deleted_resumes,
        deleted_batches,
        deleted_tokens,
        deleted_challenges,
        deleted_files,
    )
    return _redirect_with_flash(
        "/pipeline",
        "success",
        f"Deleted {deleted_resumes} expired resume(s), {deleted_batches} batch(es), {deleted_tokens} token(s), {deleted_challenges} OTP challenge(s), and {deleted_files} upload file(s).",
    )


@router.get("/scoring")
def scoring_page(request: Request, db: Session = Depends(get_db)):
    session = read_ops_session(request)
    if session is None:
        resp = RedirectResponse(url=_ops_url("/login"), status_code=status.HTTP_303_SEE_OTHER)
        return apply_ops_security_headers(resp)
    return _render_template(
        request,
        "scoring.html",
        {
            "title": "Scoring Runs",
            "active_nav": "scoring",
            "session": session,
            "runs": list_scoring_runs_overview(db),
        },
    )
