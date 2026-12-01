from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import secrets
import threading
import time
import uuid

from fastapi import HTTPException
from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import normalize_email
from app.models.models import AuthOtpChallenge
from app.services.email import send_otp_email

logger = logging.getLogger(__name__)

PURPOSE_PASSWORDLESS_LOGIN = "passwordless_login"
PURPOSE_PASSWORDLESS_REGISTER = "passwordless_register"
PURPOSE_REGISTER_VERIFY = "register_verify"
PURPOSE_LOGIN_2FA = "login_2fa"
PURPOSE_ENABLE_2FA = "enable_2fa"
PURPOSE_DISABLE_2FA = "disable_2fa"
PURPOSE_PASSWORD_RESET = "password_reset"
PURPOSE_PASSWORD_RESET_VERIFIED = "password_reset_verified"
PURPOSE_DELETE_ACCOUNT = "delete_account"
PURPOSE_GOOGLE_ID_TOKEN = "google_id_token"

_SUPPRESSED_CODE_HASH = "!suppressed"
_VERIFIED_RESET_TOKEN_MARKER = "!password-reset-verified"
_ip_rate_lock = threading.Lock()
_ip_request_timestamps: dict[str, list[float]] = {}


def clear_otp_ip_rate_limits() -> None:
    """Clear in-memory OTP IP rate-limit buckets (primarily for tests)."""
    with _ip_rate_lock:
        _ip_request_timestamps.clear()


def enforce_otp_ip_rate_limit(client_ip: str | None) -> None:
    """Enforce a per-IP sliding-window limit on OTP issuance requests."""
    ip = (client_ip or "unknown").strip() or "unknown"
    window_seconds = settings.OTP_RATE_LIMIT_WINDOW_SECONDS
    max_requests = settings.OTP_IP_MAX_REQUESTS_PER_WINDOW
    now_mono = time.monotonic()
    cutoff = now_mono - window_seconds

    with _ip_rate_lock:
        recent = [ts for ts in _ip_request_timestamps.get(ip, []) if ts > cutoff]
        if len(recent) >= max_requests:
            _ip_request_timestamps[ip] = recent
            raise HTTPException(
                status_code=429,
                detail="Too many verification code requests. Please try again later.",
            )
        recent.append(now_mono)
        _ip_request_timestamps[ip] = recent


def _hash_otp(challenge_id: str, purpose: str, email: str, code: str) -> str:
    message = f"{challenge_id}:{purpose}:{normalize_email(email)}:{code}".encode("utf-8")
    subkey = hmac.new(
        settings.JWT_SECRET_KEY.encode("utf-8"),
        b"smart-resume-screener:otp-v1",
        hashlib.sha256,
    ).digest()
    return hmac.new(subkey, message, hashlib.sha256).hexdigest()


def _enforce_rate_limits(db: Session, email: str, purpose: str, now: datetime) -> None:
    if settings.OTP_RESEND_COOLDOWN_SECONDS > 0:
        latest = (
            db.query(AuthOtpChallenge)
            .filter(
                AuthOtpChallenge.email == email,
                AuthOtpChallenge.purpose == purpose,
                or_(
                    AuthOtpChallenge.consumed_at.is_(None),
                    AuthOtpChallenge.attempts >= AuthOtpChallenge.max_attempts,
                ),
            )
            .order_by(AuthOtpChallenge.created_at.desc())
            .first()
        )
        if latest is not None:
            cooldown_cutoff = now - timedelta(seconds=settings.OTP_RESEND_COOLDOWN_SECONDS)
            if latest.created_at > cooldown_cutoff:
                raise HTTPException(
                    status_code=429,
                    detail="Please wait before requesting another verification code.",
                )

    window_cutoff = now - timedelta(seconds=settings.OTP_RATE_LIMIT_WINDOW_SECONDS)
    recent_count = (
        db.query(AuthOtpChallenge)
        .filter(
            AuthOtpChallenge.email == email,
            AuthOtpChallenge.purpose == purpose,
            AuthOtpChallenge.created_at >= window_cutoff,
        )
        .count()
    )
    if recent_count >= settings.OTP_MAX_REQUESTS_PER_WINDOW:
        raise HTTPException(
            status_code=429,
            detail="Too many verification code requests. Please try again later.",
        )


def issue_otp_challenge(
    db: Session,
    *,
    email: str,
    purpose: str,
    user_id: int | None = None,
    payload_json: dict | None = None,
    suppress_delivery: bool = False,
) -> tuple[AuthOtpChallenge, str]:
    """Create a rate-limited, single-use OTP challenge and deliver its code."""
    normalized_email = normalize_email(email)
    now = datetime.now(timezone.utc)

    # Phase 1: short transaction with advisory lock for atomic rate-limit check & insert.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"otp:{normalized_email}:{purpose}"},
    )

    retention_cutoff = now - timedelta(
        seconds=max(settings.OTP_RATE_LIMIT_WINDOW_SECONDS, settings.OTP_EXPIRE_SECONDS) * 2
    )
    db.query(AuthOtpChallenge).filter(
        AuthOtpChallenge.email == normalized_email,
        AuthOtpChallenge.created_at < retention_cutoff,
        AuthOtpChallenge.expires_at <= now,
    ).delete(synchronize_session=False)

    _enforce_rate_limits(db, normalized_email, purpose, now)

    db.query(AuthOtpChallenge).filter(
        AuthOtpChallenge.email == normalized_email,
        AuthOtpChallenge.purpose == purpose,
        AuthOtpChallenge.consumed_at.is_(None),
    ).update(
        {AuthOtpChallenge.consumed_at: now, AuthOtpChallenge.payload_json: None},
        synchronize_session=False,
    )
    if purpose == PURPOSE_PASSWORD_RESET:
        db.query(AuthOtpChallenge).filter(
            AuthOtpChallenge.email == normalized_email,
            AuthOtpChallenge.purpose == PURPOSE_PASSWORD_RESET_VERIFIED,
            AuthOtpChallenge.consumed_at.is_(None),
        ).update(
            {AuthOtpChallenge.consumed_at: now, AuthOtpChallenge.payload_json: None},
            synchronize_session=False,
        )

    challenge_id = str(uuid.uuid4())
    if suppress_delivery:
        raw_code = ""
        code_hash = _SUPPRESSED_CODE_HASH
    else:
        raw_code = f"{secrets.randbelow(1_000_000):06d}"
        code_hash = _hash_otp(challenge_id, purpose, normalized_email, raw_code)

    challenge = AuthOtpChallenge(
        id=challenge_id,
        email=normalized_email,
        user_id=user_id,
        purpose=purpose,
        code_hash=code_hash,
        payload_json=payload_json,
        attempts=0,
        max_attempts=settings.OTP_MAX_ATTEMPTS,
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRE_SECONDS),
        created_at=now,
    )
    db.add(challenge)
    db.commit()
    db.refresh(challenge)

    if suppress_delivery:
        return challenge, ""

    # Phase 2: deliver email outside DB locks.
    expires_minutes = max(1, (settings.OTP_EXPIRE_SECONDS + 59) // 60)
    try:
        send_otp_email(normalized_email, raw_code, purpose, expires_minutes)
    except Exception as exc:
        db.query(AuthOtpChallenge).filter(AuthOtpChallenge.id == challenge_id).delete(
            synchronize_session=False
        )
        db.commit()
        logger.exception("Failed to send OTP email for purpose=%s", purpose)
        raise HTTPException(
            status_code=502,
            detail="Failed to deliver verification code. Please try again.",
        ) from exc

    return challenge, raw_code


def _verify_challenge_row(
    db: Session,
    challenge: AuthOtpChallenge | None,
    *,
    email: str,
    purpose: str,
    code: str,
    now: datetime,
) -> AuthOtpChallenge:
    invalid_exc = HTTPException(status_code=401, detail="Invalid or expired verification code")
    if challenge is None:
        raise invalid_exc
    if challenge.email != normalize_email(email) or challenge.purpose != purpose:
        raise invalid_exc
    if challenge.consumed_at is not None:
        raise invalid_exc
    if challenge.expires_at <= now:
        challenge.consumed_at = now
        challenge.payload_json = None
        db.commit()
        raise invalid_exc
    if challenge.attempts >= challenge.max_attempts:
        challenge.consumed_at = now
        challenge.payload_json = None
        db.commit()
        raise invalid_exc

    expected_hash = _hash_otp(challenge.id, purpose, challenge.email, code.strip())
    if not hmac.compare_digest(challenge.code_hash, expected_hash):
        challenge.attempts += 1
        if challenge.attempts >= challenge.max_attempts:
            challenge.consumed_at = now
            challenge.payload_json = None
        db.commit()
        raise invalid_exc

    challenge.consumed_at = now
    db.flush()
    return challenge


def verify_otp_by_challenge_id(
    db: Session,
    *,
    challenge_id: str,
    email: str,
    purpose: str,
    code: str,
) -> AuthOtpChallenge:
    """Atomically verify and consume an OTP challenge referenced by challenge ID."""
    now = datetime.now(timezone.utc)
    challenge = (
        db.query(AuthOtpChallenge)
        .filter(AuthOtpChallenge.id == challenge_id)
        .with_for_update()
        .first()
    )
    return _verify_challenge_row(
        db,
        challenge,
        email=email,
        purpose=purpose,
        code=code,
        now=now,
    )


def verify_latest_otp_for_email(
    db: Session,
    *,
    email: str,
    purpose: str,
    code: str,
) -> AuthOtpChallenge:
    """Atomically verify and consume the latest active OTP challenge for an email."""
    now = datetime.now(timezone.utc)
    normalized_email = normalize_email(email)
    challenge = (
        db.query(AuthOtpChallenge)
        .filter(
            AuthOtpChallenge.email == normalized_email,
            AuthOtpChallenge.purpose == purpose,
            AuthOtpChallenge.consumed_at.is_(None),
        )
        .order_by(AuthOtpChallenge.created_at.desc())
        .with_for_update()
        .first()
    )
    return _verify_challenge_row(
        db,
        challenge,
        email=normalized_email,
        purpose=purpose,
        code=code,
        now=now,
    )


def get_active_challenge(
    db: Session,
    *,
    challenge_id: str,
    email: str,
    purpose: str,
) -> AuthOtpChallenge:
    """Fetch an unconsumed, unexpired challenge or raise 401."""
    now = datetime.now(timezone.utc)
    challenge = (
        db.query(AuthOtpChallenge)
        .filter(AuthOtpChallenge.id == challenge_id)
        .first()
    )
    if (
        challenge is None
        or challenge.email != normalize_email(email)
        or challenge.purpose != purpose
        or challenge.consumed_at is not None
        or challenge.expires_at <= now
    ):
        raise HTTPException(status_code=401, detail="Invalid or expired verification challenge")
    return challenge


def clear_pre_registration_login_challenges(db: Session, email: str) -> None:
    """Clear suppressed/pre-registration passwordless login challenges upon registration."""
    db.query(AuthOtpChallenge).filter(
        AuthOtpChallenge.email == normalize_email(email),
        AuthOtpChallenge.purpose == PURPOSE_PASSWORDLESS_LOGIN,
    ).delete(synchronize_session=False)


def issue_password_reset_session(
    db: Session,
    *,
    email: str,
    user_id: int,
) -> AuthOtpChallenge:
    """Create a single-use, short-lived password reset session after OTP verification."""
    normalized_email = normalize_email(email)
    now = datetime.now(timezone.utc)
    db.query(AuthOtpChallenge).filter(
        AuthOtpChallenge.email == normalized_email,
        AuthOtpChallenge.purpose == PURPOSE_PASSWORD_RESET_VERIFIED,
        AuthOtpChallenge.consumed_at.is_(None),
    ).update(
        {AuthOtpChallenge.consumed_at: now, AuthOtpChallenge.payload_json: None},
        synchronize_session=False,
    )
    challenge = AuthOtpChallenge(
        id=str(uuid.uuid4()),
        email=normalized_email,
        user_id=user_id,
        purpose=PURPOSE_PASSWORD_RESET_VERIFIED,
        code_hash=_VERIFIED_RESET_TOKEN_MARKER,
        payload_json=None,
        attempts=0,
        max_attempts=1,
        expires_at=now + timedelta(seconds=settings.OTP_EXPIRE_SECONDS),
        created_at=now,
    )
    db.add(challenge)
    db.flush()
    return challenge


def consume_password_reset_session(
    db: Session,
    *,
    challenge_id: str,
    email: str,
) -> AuthOtpChallenge:
    """Atomically verify and consume a verified password reset session."""
    now = datetime.now(timezone.utc)
    normalized_email = normalize_email(email)
    challenge = (
        db.query(AuthOtpChallenge)
        .filter(AuthOtpChallenge.id == challenge_id)
        .with_for_update()
        .first()
    )
    invalid_exc = HTTPException(
        status_code=401,
        detail="Invalid or expired verification code",
    )
    if (
        challenge is None
        or challenge.email != normalized_email
        or challenge.purpose != PURPOSE_PASSWORD_RESET_VERIFIED
        or challenge.code_hash != _VERIFIED_RESET_TOKEN_MARKER
        or challenge.consumed_at is not None
    ):
        raise invalid_exc
    if challenge.expires_at <= now:
        challenge.consumed_at = now
        db.commit()
        raise invalid_exc
    challenge.consumed_at = now
    db.flush()
    return challenge


def consume_google_id_token_once(
    db: Session,
    *,
    id_token: str,
    email: str,
    expires_at: datetime,
) -> None:
    """Record a raw Google ID token digest so it cannot be replayed before expiry."""
    token_digest = hashlib.sha256(id_token.encode("utf-8")).hexdigest()
    marker_id = str(uuid.uuid5(uuid.NAMESPACE_OID, f"google_id_token:{token_digest}"))
    if db.query(AuthOtpChallenge.id).filter(AuthOtpChallenge.id == marker_id).first():
        raise HTTPException(status_code=401, detail="Google ID token has already been used")

    marker = AuthOtpChallenge(
        id=marker_id,
        email=normalize_email(email),
        user_id=None,
        purpose=PURPOSE_GOOGLE_ID_TOKEN,
        code_hash=token_digest,
        payload_json=None,
        attempts=1,
        max_attempts=1,
        expires_at=expires_at,
        consumed_at=datetime.now(timezone.utc),
    )
    try:
        with db.begin_nested():
            db.add(marker)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=401, detail="Google ID token has already been used") from exc
