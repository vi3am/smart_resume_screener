"""Isolated session authentication, CSRF protection, and actor resolution for /ops-admin."""
from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import secrets
import threading
import time

from fastapi import Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import normalize_email, verify_password_constant_time
from app.models.models import RefreshToken, User, UserOAuthAccount

OPS_SESSION_COOKIE_NAME = "ops_admin_session"
OPS_FLASH_COOKIE_NAME = "ops_admin_flash"
_MAX_TRACKED_OPS_IPS = 1024

_login_rate_lock = threading.Lock()
_failed_login_attempts: dict[str, deque[float]] = {}


class OpsActorConflictError(RuntimeError):
    """Raised when OPS_ADMIN_ACTOR_EMAIL collides with an external user account."""


def _signing_key() -> str:
    pw_digest = hashlib.sha256(
        (settings.OPS_ADMIN_PASSWORD_HASH or "").encode("utf-8")
    ).hexdigest()
    digest = hashlib.sha256(
        f"ops-admin-session-v2:{settings.JWT_SECRET_KEY}:{pw_digest}".encode("utf-8")
    ).hexdigest()
    return digest


def _session_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_signing_key(), salt="ops-admin-session")


def _flash_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_signing_key(), salt="ops-admin-flash")


def _configured_username() -> str:
    return (settings.OPS_ADMIN_USERNAME or "").strip()


def verify_ops_credentials(username: str, password: str) -> bool:
    """Verify ops-admin username and bcrypt password hash in constant time."""
    expected_user = _configured_username()
    user_ok = bool(expected_user) and hmac.compare_digest(
        username.strip(),
        expected_user,
    )
    pw_ok = verify_password_constant_time(password, settings.OPS_ADMIN_PASSWORD_HASH)
    return user_ok and pw_ok


def create_ops_session_token(username: str) -> tuple[str, str]:
    csrf_token = secrets.token_urlsafe(24)
    token = _session_serializer().dumps(
        {"u": username.strip(), "csrf": csrf_token}
    )
    return token, csrf_token


def read_ops_session(request: Request) -> dict[str, str] | None:
    raw_cookie = request.cookies.get(OPS_SESSION_COOKIE_NAME)
    if not raw_cookie:
        return None
    try:
        payload = _session_serializer().loads(
            raw_cookie,
            max_age=settings.OPS_ADMIN_SESSION_MAX_AGE_SECONDS,
        )
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict):
        return None
    username = payload.get("u")
    csrf = payload.get("csrf")
    expected_user = _configured_username()
    if (
        not isinstance(username, str)
        or not isinstance(csrf, str)
        or not expected_user
        or not csrf
        or not hmac.compare_digest(username, expected_user)
    ):
        return None
    return {"username": username, "csrf": csrf}


def verify_csrf_token(session: dict[str, str], submitted: str | None) -> bool:
    expected = session.get("csrf", "")
    if not expected or not isinstance(submitted, str) or not submitted:
        return False
    return hmac.compare_digest(expected, submitted)


def client_ip_from_request(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _prune_attempts(entries: deque[float], cutoff: float) -> None:
    while entries and entries[0] <= cutoff:
        entries.popleft()


def check_ops_login_rate_limit(client_ip: str) -> bool:
    now = time.monotonic()
    cutoff = now - settings.OPS_ADMIN_LOGIN_WINDOW_SECONDS
    with _login_rate_lock:
        entries = _failed_login_attempts.get(client_ip)
        if not entries:
            return True
        _prune_attempts(entries, cutoff)
        if not entries:
            _failed_login_attempts.pop(client_ip, None)
            return True
        return len(entries) < settings.OPS_ADMIN_LOGIN_MAX_ATTEMPTS


def record_ops_login_failure(client_ip: str) -> None:
    now = time.monotonic()
    cutoff = now - settings.OPS_ADMIN_LOGIN_WINDOW_SECONDS
    with _login_rate_lock:
        if len(_failed_login_attempts) > _MAX_TRACKED_OPS_IPS:
            for ip in list(_failed_login_attempts.keys()):
                ip_entries = _failed_login_attempts[ip]
                _prune_attempts(ip_entries, cutoff)
                if not ip_entries:
                    _failed_login_attempts.pop(ip, None)
        entries = _failed_login_attempts.setdefault(client_ip, deque())
        _prune_attempts(entries, cutoff)
        entries.append(now)


def clear_ops_login_rate_limits() -> None:
    with _login_rate_lock:
        _failed_login_attempts.clear()


def set_ops_session_cookie(response: Response, session_token: str) -> None:
    response.set_cookie(
        key=OPS_SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.OPS_ADMIN_SESSION_MAX_AGE_SECONDS,
        path=settings.OPS_ADMIN_PATH,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
    )


def clear_ops_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=OPS_SESSION_COOKIE_NAME,
        path=settings.OPS_ADMIN_PATH,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
    )


def set_flash_cookie(response: Response, level: str, message: str) -> None:
    token = _flash_serializer().dumps({"level": level, "message": message})
    response.set_cookie(
        key=OPS_FLASH_COOKIE_NAME,
        value=token,
        max_age=60,
        path=settings.OPS_ADMIN_PATH,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
    )


def read_flash(request: Request) -> dict[str, str] | None:
    raw = request.cookies.get(OPS_FLASH_COOKIE_NAME)
    if not raw:
        return None
    try:
        data = _flash_serializer().loads(raw, max_age=60)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    level = data.get("level")
    message = data.get("message")
    if not isinstance(level, str) or not isinstance(message, str):
        return None
    return {"level": level, "message": message}


def clear_flash_cookie(response: Response) -> None:
    response.delete_cookie(
        key=OPS_FLASH_COOKIE_NAME,
        path=settings.OPS_ADMIN_PATH,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
    )


def pop_flash(request: Request, response: Response) -> dict[str, str] | None:
    if not request.cookies.get(OPS_FLASH_COOKIE_NAME):
        return None
    flash = read_flash(request)
    clear_flash_cookie(response)
    return flash


def apply_ops_security_headers(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
    )
    return response


def get_or_create_ops_actor(db: Session) -> User:
    """Resolve or create the passwordless system actor user for FK attribution (without committing)."""
    actor_email = normalize_email(settings.OPS_ADMIN_ACTOR_EMAIL)
    actor = (
        db.query(User)
        .filter(func.lower(User.email) == actor_email)
        .first()
    )
    now = datetime.now(timezone.utc)
    if actor is None:
        candidate = User(
            email=actor_email,
            hashed_password=None,
            full_name="Backend Ops Admin",
            is_platform_admin=True,
            is_active=True,
            email_verified_at=now,
        )
        try:
            with db.begin_nested():
                db.add(candidate)
                db.flush()
            return candidate
        except IntegrityError:
            actor = (
                db.query(User)
                .filter(func.lower(User.email) == actor_email)
                .first()
            )
            if actor is None:
                raise

    has_oauth = (
        db.query(UserOAuthAccount.id)
        .filter(UserOAuthAccount.user_id == actor.id)
        .first()
        is not None
    )
    if has_oauth:
        raise OpsActorConflictError(
            f"Configured OPS_ADMIN_ACTOR_EMAIL ({actor_email}) belongs to an OAuth-linked user account"
        )

    revoked_sessions = (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == actor.id, RefreshToken.revoked_at.is_(None))
        .update({RefreshToken.revoked_at: now}, synchronize_session=False)
    )
    changed = bool(revoked_sessions)
    if actor.is_platform_admin is not True:
        actor.is_platform_admin = True
        changed = True
    if actor.is_active is not True:
        actor.is_active = True
        changed = True
    if actor.hashed_password is not None:
        actor.hashed_password = None
        changed = True
    if actor.two_factor_enabled is not False:
        actor.two_factor_enabled = False
        changed = True
    if actor.email_verified_at is None:
        actor.email_verified_at = now
        changed = True
    if changed:
        db.flush()
    return actor
