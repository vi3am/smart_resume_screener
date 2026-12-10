from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user, is_ops_actor_email
from app.core.rate_limit import (
    clear_rate_limit_key,
    clear_rate_limit_namespace,
    consume_rate_limit,
    is_rate_limited,
    record_rate_limit_event,
)
from app.core.security import (
    create_access_token,
    create_challenge_token,
    decode_challenge_token,
    hash_password,
    mask_email,
    normalize_email,
    verify_password,
    verify_password_constant_time,
)
from app.database import get_db
from app.models.models import (
    AuthOtpChallenge,
    CandidateDecision,
    Organization,
    OrganizationMembership,
    OrganizationRequest,
    RefreshToken,
    User,
    UserOAuthAccount,
)
from app.schemas.auth import (
    AuthConfigOut,
    AuthMeOut,
    AuthOrganizationOut,
    AuthSecurityOut,
    ChallengeIssuedResponse,
    ChallengeResendRequest,
    ChallengeVerifyRequest,
    DeleteAccountOut,
    DeleteAccountRequest,
    DisableTwoFactorRequest,
    ForgotPasswordRequest,
    ForgotPasswordVerifyOut,
    ForgotPasswordVerifyRequest,
    GoogleAuthRequest,
    LogoutResponse,
    OtpRequest,
    OtpRequestResponse,
    OtpVerifyRequest,
    PasswordChangeRequest,
    PasswordResetOut,
    ResetPasswordRequest,
    Token,
    UserCreate,
    UserLogin,
    UserProfileUpdate,
)
from app.services.google_oauth import exchange_google_code, verify_google_id_token
from app.services.otp import (
    PURPOSE_DELETE_ACCOUNT,
    PURPOSE_DISABLE_2FA,
    PURPOSE_ENABLE_2FA,
    PURPOSE_LOGIN_2FA,
    PURPOSE_PASSWORD_RESET,
    PURPOSE_PASSWORD_RESET_VERIFIED,
    PURPOSE_PASSWORDLESS_LOGIN,
    PURPOSE_PASSWORDLESS_REGISTER,
    PURPOSE_REGISTER_VERIFY,
    clear_pre_registration_login_challenges,
    consume_google_id_token_once,
    consume_password_reset_session,
    enforce_otp_ip_rate_limit,
    get_active_challenge,
    issue_otp_challenge,
    issue_password_reset_session,
    verify_latest_otp_for_email,
    verify_otp_by_challenge_id,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_LOGIN_PAIR_NAMESPACE = "auth-login-pair"
_LOGIN_IP_NAMESPACE = "auth-login-ip"
_GOOGLE_AUTH_IP_NAMESPACE = "auth-google-ip"


def _check_login_rate_limit(client_ip: str | None, email: str) -> None:
    ip_key = client_ip or "unknown"
    pair_key = f"{ip_key}:{email}"
    if is_rate_limited(
        _LOGIN_PAIR_NAMESPACE,
        pair_key,
        window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
        max_attempts=settings.AUTH_LOGIN_MAX_ATTEMPTS,
    ):
        raise HTTPException(
            429,
            "Too many failed login attempts. Please try again later.",
        )
    if is_rate_limited(
        _LOGIN_IP_NAMESPACE,
        ip_key,
        window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
        max_attempts=settings.AUTH_LOGIN_IP_MAX_ATTEMPTS,
    ):
        raise HTTPException(
            429,
            "Too many failed login attempts. Please try again later.",
        )


def _record_login_failure(client_ip: str | None, email: str) -> None:
    ip_key = client_ip or "unknown"
    pair_key = f"{ip_key}:{email}"
    record_rate_limit_event(
        _LOGIN_PAIR_NAMESPACE,
        pair_key,
        window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
    )
    record_rate_limit_event(
        _LOGIN_IP_NAMESPACE,
        ip_key,
        window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
    )


def _clear_login_failures_for_pair(client_ip: str | None, email: str) -> None:
    ip_key = client_ip or "unknown"
    clear_rate_limit_key(_LOGIN_PAIR_NAMESPACE, f"{ip_key}:{email}")


def clear_login_rate_limits() -> None:
    clear_rate_limit_namespace(_LOGIN_PAIR_NAMESPACE)
    clear_rate_limit_namespace(_LOGIN_IP_NAMESPACE)
    clear_rate_limit_namespace(_GOOGLE_AUTH_IP_NAMESPACE)


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _invalid_refresh() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid or expired refresh token")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _issue_token_pair(db: Session, user: User, family_id: str | None = None) -> dict[str, str]:
    raw_refresh_token = secrets.token_urlsafe(48)
    db.add(RefreshToken(
        user_id=user.id,
        token_hash=_token_hash(raw_refresh_token),
        family_id=family_id or str(uuid.uuid4()),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    ))
    return {
        "access_token": create_access_token(
            {"sub": user.email, "tv": int(user.token_version or 0)}
        ),
        "refresh_token": raw_refresh_token,
    }


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key="refresh_token",
        value=raw_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/auth",
    )


def _public_token_response(pair: dict[str, str], response: Response) -> dict[str, str]:
    _set_refresh_cookie(response, pair["refresh_token"])
    return {"access_token": pair["access_token"], "token_type": "bearer"}


def _revoke_family(db: Session, family_id: str, now: datetime) -> None:
    db.query(RefreshToken).filter(
        RefreshToken.family_id == family_id,
        RefreshToken.revoked_at.is_(None),
    ).update({RefreshToken.revoked_at: now}, synchronize_session=False)


def _build_challenge_response(challenge_id: str, purpose: str, email: str) -> ChallengeIssuedResponse:
    challenge_token = create_challenge_token(
        challenge_id=challenge_id,
        purpose=purpose,
        email=email,
        expires_seconds=settings.OTP_EXPIRE_SECONDS,
    )
    return ChallengeIssuedResponse(
        requires_otp=True,
        challenge_token=challenge_token,
        expires_in=settings.OTP_EXPIRE_SECONDS,
        cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
        masked_email=mask_email(email),
    )


def _build_security_out(db: Session, user: User) -> AuthSecurityOut:
    providers = [
        row[0]
        for row in (
            db.query(UserOAuthAccount.provider)
            .filter(UserOAuthAccount.user_id == user.id)
            .order_by(UserOAuthAccount.provider)
            .all()
        )
    ]
    return AuthSecurityOut(
        email=user.email,
        email_verified=user.email_verified_at is not None,
        email_verified_at=user.email_verified_at,
        has_password=bool(user.hashed_password),
        two_factor_enabled=bool(user.two_factor_enabled),
        oauth_providers=providers,
    )


@router.get("/config", response_model=AuthConfigOut)
def get_auth_config():
    google_enabled = settings.google_oauth_enabled
    client_id = (
        settings.GOOGLE_CLIENT_ID.strip()
        if google_enabled and settings.GOOGLE_CLIENT_ID
        else None
    )
    return AuthConfigOut(
        google_enabled=google_enabled,
        google_client_id=client_id,
        otp_enabled=True,
        require_email_verification_on_register=True,
    )


@router.post("/register", response_model=Token)
def register(user: UserCreate, response: Response, db: Session = Depends(get_db)):
    if not settings.allow_unverified_register:
        raise HTTPException(
            status_code=403,
            detail="Email verification is required for registration. Use /auth/register/start and /auth/register/verify.",
        )
    email = normalize_email(user.email)
    if is_ops_actor_email(email) or db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(400, "Email already registered")
    new_user = User(
        email=email,
        hashed_password=hash_password(user.password),
        full_name=user.full_name,
    )
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "Email already registered") from exc
    db.refresh(new_user)
    clear_pre_registration_login_challenges(db, email)
    pair = _issue_token_pair(db, new_user)
    db.commit()
    return _public_token_response(pair, response)


@router.post("/register/start", response_model=ChallengeIssuedResponse)
def register_start(user: UserCreate, request: Request, db: Session = Depends(get_db)):
    enforce_otp_ip_rate_limit(_client_ip(request))
    email = normalize_email(user.email)
    if is_ops_actor_email(email) or db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(400, "Email already registered")

    full_name = (
        user.full_name.strip()
        if isinstance(user.full_name, str) and user.full_name.strip()
        else None
    )
    challenge, _ = issue_otp_challenge(
        db,
        email=email,
        purpose=PURPOSE_REGISTER_VERIFY,
        payload_json={
            "hashed_password": hash_password(user.password),
            "full_name": full_name,
        },
    )
    return _build_challenge_response(challenge.id, PURPOSE_REGISTER_VERIFY, email)


@router.post("/register/resend", response_model=ChallengeIssuedResponse)
def register_resend(
    payload: ChallengeResendRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_otp_ip_rate_limit(_client_ip(request))
    try:
        parsed = decode_challenge_token(payload.challenge_token, PURPOSE_REGISTER_VERIFY)
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from exc

    existing_challenge = get_active_challenge(
        db,
        challenge_id=parsed["challenge_id"],
        email=parsed["email"],
        purpose=PURPOSE_REGISTER_VERIFY,
    )
    if db.query(User).filter(func.lower(User.email) == parsed["email"]).first():
        raise HTTPException(400, "Email already registered")

    challenge, _ = issue_otp_challenge(
        db,
        email=parsed["email"],
        purpose=PURPOSE_REGISTER_VERIFY,
        payload_json=existing_challenge.payload_json,
    )
    return _build_challenge_response(challenge.id, PURPOSE_REGISTER_VERIFY, parsed["email"])


@router.post("/register/verify", response_model=Token)
def register_verify(
    payload: ChallengeVerifyRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    try:
        parsed = decode_challenge_token(payload.challenge_token, PURPOSE_REGISTER_VERIFY)
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from exc

    challenge = verify_otp_by_challenge_id(
        db,
        challenge_id=parsed["challenge_id"],
        email=parsed["email"],
        purpose=PURPOSE_REGISTER_VERIFY,
        code=payload.code,
    )
    pending = dict(challenge.payload_json) if isinstance(challenge.payload_json, dict) else {}
    challenge.payload_json = None
    hashed_pw = pending.get("hashed_password")
    if not isinstance(hashed_pw, str) or not hashed_pw:
        db.commit()
        raise HTTPException(400, "Registration challenge payload is invalid")

    if is_ops_actor_email(parsed["email"]) or db.query(User).filter(func.lower(User.email) == parsed["email"]).first():
        db.commit()
        raise HTTPException(400, "Email already registered")

    new_user = User(
        email=parsed["email"],
        hashed_password=hashed_pw,
        full_name=pending.get("full_name"),
        email_verified_at=datetime.now(timezone.utc),
    )
    db.add(new_user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "Email already registered") from exc

    clear_pre_registration_login_challenges(db, parsed["email"])
    pair = _issue_token_pair(db, new_user)
    db.commit()
    return _public_token_response(pair, response)


@router.post("/login", response_model=Token | ChallengeIssuedResponse)
def login(
    credentials: UserLogin,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = _client_ip(request)
    email = normalize_email(credentials.email)
    _check_login_rate_limit(client_ip, email)
    if is_ops_actor_email(email):
        _record_login_failure(client_ip, email)
        raise HTTPException(401, "Invalid credentials")

    user = db.query(User).filter(func.lower(User.email) == email).first()
    password_ok = verify_password_constant_time(
        credentials.password,
        user.hashed_password if user else None,
    )
    if (
        not user
        or not user.hashed_password
        or not password_ok
        or not user.is_active
    ):
        _record_login_failure(client_ip, email)
        raise HTTPException(401, "Invalid credentials")

    _clear_login_failures_for_pair(client_ip, email)

    if user.two_factor_enabled or settings.AUTH_REQUIRE_2FA_DEFAULT:
        enforce_otp_ip_rate_limit(client_ip)
        challenge, _ = issue_otp_challenge(
            db,
            email=user.email,
            purpose=PURPOSE_LOGIN_2FA,
            user_id=user.id,
        )
        return _build_challenge_response(challenge.id, PURPOSE_LOGIN_2FA, user.email)

    pair = _issue_token_pair(db, user)
    db.commit()
    return _public_token_response(pair, response)


@router.post("/login/verify-otp", response_model=Token)
def login_verify_otp(
    payload: ChallengeVerifyRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    try:
        parsed = decode_challenge_token(payload.challenge_token, PURPOSE_LOGIN_2FA)
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from exc

    challenge = verify_otp_by_challenge_id(
        db,
        challenge_id=parsed["challenge_id"],
        email=parsed["email"],
        purpose=PURPOSE_LOGIN_2FA,
        code=payload.code,
    )
    user = db.query(User).filter(User.id == challenge.user_id).first() if challenge.user_id else None
    if user is None or not user.is_active or is_ops_actor_email(user.email):
        db.commit()
        raise HTTPException(401, "Invalid credentials")

    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(timezone.utc)

    pair = _issue_token_pair(db, user)
    db.commit()
    return _public_token_response(pair, response)


@router.post("/login/resend-otp", response_model=ChallengeIssuedResponse)
def login_resend_otp(
    payload: ChallengeResendRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_otp_ip_rate_limit(_client_ip(request))
    try:
        parsed = decode_challenge_token(payload.challenge_token, PURPOSE_LOGIN_2FA)
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from exc

    existing = get_active_challenge(
        db,
        challenge_id=parsed["challenge_id"],
        email=parsed["email"],
        purpose=PURPOSE_LOGIN_2FA,
    )
    user = db.query(User).filter(User.id == existing.user_id).first() if existing.user_id else None
    if user is None or not user.is_active:
        raise HTTPException(401, "Invalid credentials")

    challenge, _ = issue_otp_challenge(
        db,
        email=user.email,
        purpose=PURPOSE_LOGIN_2FA,
        user_id=user.id,
    )
    return _build_challenge_response(challenge.id, PURPOSE_LOGIN_2FA, user.email)


def _user_has_primary_factor(db: Session, user: User) -> bool:
    """Return True if the account has a password or a linked OAuth provider."""
    if user.hashed_password:
        return True
    return (
        db.query(UserOAuthAccount.id)
        .filter(UserOAuthAccount.user_id == user.id)
        .first()
        is not None
    )


@router.post("/otp/request", response_model=OtpRequestResponse)
def request_passwordless_otp(
    payload: OtpRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_otp_ip_rate_limit(_client_ip(request))
    email = payload.email
    if payload.purpose == "login":
        if is_ops_actor_email(email):
            issue_otp_challenge(
                db,
                email=email,
                purpose=PURPOSE_PASSWORDLESS_LOGIN,
                user_id=None,
                suppress_delivery=True,
            )
            return OtpRequestResponse(
                message="If an eligible account exists, a verification code has been sent.",
                expires_in=settings.OTP_EXPIRE_SECONDS,
                cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
            )
        user = db.query(User).filter(func.lower(User.email) == email).first()
        requires_primary_2fa = bool(
            user is not None
            and _user_has_primary_factor(db, user)
            and (user.two_factor_enabled or settings.AUTH_REQUIRE_2FA_DEFAULT)
        )
        eligible = bool(user is not None and user.is_active and not requires_primary_2fa)
        issue_otp_challenge(
            db,
            email=email,
            purpose=PURPOSE_PASSWORDLESS_LOGIN,
            user_id=user.id if eligible else None,
            suppress_delivery=not eligible,
        )
        return OtpRequestResponse(
            message="If an eligible account exists, a verification code has been sent.",
            expires_in=settings.OTP_EXPIRE_SECONDS,
            cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
        )

    if is_ops_actor_email(email) or db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(400, "Email already registered")

    issue_otp_challenge(
        db,
        email=email,
        purpose=PURPOSE_PASSWORDLESS_REGISTER,
    )
    return OtpRequestResponse(
        message="Verification code sent to your email address.",
        expires_in=settings.OTP_EXPIRE_SECONDS,
        cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
    )


@router.post("/otp/verify", response_model=Token)
def verify_passwordless_otp(
    payload: OtpVerifyRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    email = payload.email
    now = datetime.now(timezone.utc)

    if payload.purpose == "login":
        verify_latest_otp_for_email(
            db,
            email=email,
            purpose=PURPOSE_PASSWORDLESS_LOGIN,
            code=payload.code,
        )
        if is_ops_actor_email(email):
            db.commit()
            raise HTTPException(401, "Invalid credentials")
        user = db.query(User).filter(func.lower(User.email) == email).first()
        if user is None or not user.is_active:
            db.commit()
            raise HTTPException(401, "Invalid credentials")
        if _user_has_primary_factor(db, user) and (
            user.two_factor_enabled or settings.AUTH_REQUIRE_2FA_DEFAULT
        ):
            db.commit()
            raise HTTPException(
                403,
                "Two-factor verification with your primary sign-in method is required for this account",
            )
        if user.email_verified_at is None:
            user.email_verified_at = now
        pair = _issue_token_pair(db, user)
        db.commit()
        return _public_token_response(pair, response)

    verify_latest_otp_for_email(
        db,
        email=email,
        purpose=PURPOSE_PASSWORDLESS_REGISTER,
        code=payload.code,
    )
    if is_ops_actor_email(email) or db.query(User).filter(func.lower(User.email) == email).first():
        db.commit()
        raise HTTPException(400, "Email already registered")

    new_user = User(
        email=email,
        hashed_password=None,
        full_name=payload.full_name,
        email_verified_at=now,
    )
    db.add(new_user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "Email already registered") from exc

    clear_pre_registration_login_challenges(db, email)
    pair = _issue_token_pair(db, new_user)
    db.commit()
    return _public_token_response(pair, response)


@router.post("/google", response_model=Token | ChallengeIssuedResponse)
def google_auth(
    payload: GoogleAuthRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    ip_key = _client_ip(request) or "unknown"
    if not consume_rate_limit(
        _GOOGLE_AUTH_IP_NAMESPACE,
        ip_key,
        window_seconds=settings.AUTH_LOGIN_WINDOW_SECONDS,
        max_requests=settings.AUTH_LOGIN_IP_MAX_ATTEMPTS,
    ):
        raise HTTPException(
            status_code=429,
            detail="Too many sign-in attempts. Try again later.",
            headers={"Retry-After": str(max(1, int(settings.AUTH_LOGIN_WINDOW_SECONDS)))},
        )
    if payload.code:
        if not settings.google_oauth_enabled:
            raise HTTPException(503, "Google sign-in is not configured")
        id_token = exchange_google_code(payload.code, payload.redirect_uri)
    else:
        if not (settings.GOOGLE_CLIENT_ID or "").strip():
            raise HTTPException(503, "Google sign-in is not configured")
        id_token = payload.id_token or ""

    claims = verify_google_id_token(id_token)
    provider_sub = claims["sub"] or ""
    email = claims["email"] or ""
    full_name = claims["full_name"]
    now = datetime.now(timezone.utc)

    if is_ops_actor_email(email):
        raise HTTPException(401, "Invalid credentials")

    if not payload.code and payload.id_token:
        exp_dt = datetime.fromtimestamp(int(claims["exp"]), tz=timezone.utc)
        consume_google_id_token_once(db, id_token=id_token, email=email, expires_at=exp_dt)

    oauth_account = (
        db.query(UserOAuthAccount)
        .filter(
            UserOAuthAccount.provider == "google",
            UserOAuthAccount.provider_user_id == provider_sub,
        )
        .first()
    )
    if oauth_account is not None:
        user = db.query(User).filter(User.id == oauth_account.user_id).first()
        if user is None or not user.is_active:
            raise HTTPException(401, "Invalid credentials")
        if user.email_verified_at is None:
            user.email_verified_at = now
        if oauth_account.provider_email != email:
            oauth_account.provider_email = email
    else:
        user = db.query(User).filter(func.lower(User.email) == email).first()
        if user is not None:
            if not user.is_active:
                raise HTTPException(401, "Invalid credentials")
            existing_google = (
                db.query(UserOAuthAccount)
                .filter(
                    UserOAuthAccount.user_id == user.id,
                    UserOAuthAccount.provider == "google",
                )
                .first()
            )
            if existing_google is not None and existing_google.provider_user_id != provider_sub:
                raise HTTPException(409, "Account is already linked to a different Google profile")
            # Evict any unverified pre-claim (password + active sessions) before linking Google.
            if user.email_verified_at is None:
                user.hashed_password = None
                user.two_factor_enabled = False
                user.token_version = int(user.token_version or 0) + 1
                if full_name:
                    user.full_name = full_name
                db.query(RefreshToken).filter(
                    RefreshToken.user_id == user.id,
                    RefreshToken.revoked_at.is_(None),
                ).update({RefreshToken.revoked_at: now}, synchronize_session=False)
            elif not user.full_name and full_name:
                user.full_name = full_name
            db.add(
                UserOAuthAccount(
                    user_id=user.id,
                    provider="google",
                    provider_user_id=provider_sub,
                    provider_email=email,
                )
            )
            if user.email_verified_at is None:
                user.email_verified_at = now
        else:
            user = User(
                email=email,
                hashed_password=None,
                full_name=full_name,
                email_verified_at=now,
            )
            db.add(user)
            try:
                db.flush()
            except IntegrityError as exc:
                db.rollback()
                raise HTTPException(409, "Unable to create Google account; please try signing in again") from exc
            db.add(
                UserOAuthAccount(
                    user_id=user.id,
                    provider="google",
                    provider_user_id=provider_sub,
                    provider_email=email,
                )
            )
            clear_pre_registration_login_challenges(db, email)

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Google account link conflict") from exc

    if user.two_factor_enabled or settings.AUTH_REQUIRE_2FA_DEFAULT:
        enforce_otp_ip_rate_limit(_client_ip(request))
        db.commit()
        db.refresh(user)
        challenge, _ = issue_otp_challenge(
            db,
            email=user.email,
            purpose=PURPOSE_LOGIN_2FA,
            user_id=user.id,
        )
        return _build_challenge_response(challenge.id, PURPOSE_LOGIN_2FA, user.email)

    pair = _issue_token_pair(db, user)
    db.commit()
    return _public_token_response(pair, response)


@router.get("/security", response_model=AuthSecurityOut)
def get_auth_security(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _build_security_out(db, current_user)


@router.post("/2fa/enable/request", response_model=ChallengeIssuedResponse)
def request_enable_two_factor(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.two_factor_enabled:
        raise HTTPException(400, "Two-factor authentication is already enabled")

    enforce_otp_ip_rate_limit(_client_ip(request))
    challenge, _ = issue_otp_challenge(
        db,
        email=current_user.email,
        purpose=PURPOSE_ENABLE_2FA,
        user_id=current_user.id,
    )
    return _build_challenge_response(challenge.id, PURPOSE_ENABLE_2FA, current_user.email)


@router.post("/2fa/enable/verify", response_model=AuthSecurityOut)
def verify_enable_two_factor(
    payload: ChallengeVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        parsed = decode_challenge_token(payload.challenge_token, PURPOSE_ENABLE_2FA)
    except ValueError as exc:
        raise HTTPException(401, str(exc)) from exc

    if parsed["email"] != normalize_email(current_user.email):
        raise HTTPException(401, "Invalid or expired verification code")

    challenge = verify_otp_by_challenge_id(
        db,
        challenge_id=parsed["challenge_id"],
        email=parsed["email"],
        purpose=PURPOSE_ENABLE_2FA,
        code=payload.code,
    )
    if challenge.user_id != current_user.id:
        db.commit()
        raise HTTPException(401, "Invalid or expired verification code")

    current_user.two_factor_enabled = True
    if current_user.email_verified_at is None:
        current_user.email_verified_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(current_user)
    return _build_security_out(db, current_user)


@router.post("/2fa/disable/request", response_model=ChallengeIssuedResponse)
def request_disable_two_factor(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.two_factor_enabled:
        raise HTTPException(400, "Two-factor authentication is not enabled")

    enforce_otp_ip_rate_limit(_client_ip(request))
    challenge, _ = issue_otp_challenge(
        db,
        email=current_user.email,
        purpose=PURPOSE_DISABLE_2FA,
        user_id=current_user.id,
    )
    return _build_challenge_response(challenge.id, PURPOSE_DISABLE_2FA, current_user.email)


@router.post("/2fa/disable", response_model=AuthSecurityOut)
def disable_two_factor(
    payload: DisableTwoFactorRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.two_factor_enabled:
        raise HTTPException(400, "Two-factor authentication is not enabled")

    if current_user.hashed_password:
        if not payload.password:
            raise HTTPException(400, "Password is required to disable two-factor authentication")
        client_ip = _client_ip(request)
        normalized_email = normalize_email(current_user.email)
        _check_login_rate_limit(client_ip, normalized_email)
        if not verify_password(payload.password, current_user.hashed_password):
            _record_login_failure(client_ip, normalized_email)
            raise HTTPException(401, "Invalid password")
        _clear_login_failures_for_pair(client_ip, normalized_email)
    else:
        if not payload.challenge_token or not payload.code:
            raise HTTPException(400, "Verification code is required to disable two-factor authentication")
        try:
            parsed = decode_challenge_token(payload.challenge_token, PURPOSE_DISABLE_2FA)
        except ValueError as exc:
            raise HTTPException(401, str(exc)) from exc

        if parsed["email"] != normalize_email(current_user.email):
            raise HTTPException(401, "Invalid or expired verification code")

        challenge = verify_otp_by_challenge_id(
            db,
            challenge_id=parsed["challenge_id"],
            email=parsed["email"],
            purpose=PURPOSE_DISABLE_2FA,
            code=payload.code,
        )
        if challenge.user_id != current_user.id:
            db.commit()
            raise HTTPException(401, "Invalid or expired verification code")

    current_user.two_factor_enabled = False
    db.commit()
    db.refresh(current_user)
    return _build_security_out(db, current_user)


@router.post("/refresh", response_model=Token)
def refresh_tokens(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_refresh_token = request.cookies.get("refresh_token")
    if not raw_refresh_token:
        raise _invalid_refresh()

    now = datetime.now(timezone.utc)
    token_row = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == _token_hash(raw_refresh_token))
        .with_for_update()
        .first()
    )
    if token_row is None:
        raise _invalid_refresh()
    if token_row.revoked_at is not None:
        # Reuse of a rotated token signals possible theft; invalidate its session family.
        _revoke_family(db, token_row.family_id, now)
        db.commit()
        raise _invalid_refresh()
    if token_row.expires_at <= now:
        token_row.revoked_at = now
        db.commit()
        raise _invalid_refresh()

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if user is None or not user.is_active or is_ops_actor_email(user.email):
        _revoke_family(db, token_row.family_id, now)
        db.commit()
        raise _invalid_refresh()

    pair = _issue_token_pair(db, user, family_id=token_row.family_id)
    token_row.revoked_at = now
    token_row.replaced_by_hash = _token_hash(pair["refresh_token"])
    db.commit()
    return _public_token_response(pair, response)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    raw_refresh_token = request.cookies.get("refresh_token")
    if raw_refresh_token:
        token_row = db.query(RefreshToken).filter(
            RefreshToken.token_hash == _token_hash(raw_refresh_token),
        ).first()
        if token_row is not None:
            _revoke_family(db, token_row.family_id, now)
            db.commit()
    response.delete_cookie(
        key="refresh_token",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/auth",
    )
    return {"revoked": True}


def _build_auth_me(db: Session, user: User) -> AuthMeOut:
    rows = (
        db.query(
            Organization.id,
            Organization.name,
            OrganizationMembership.role,
            Organization.status,
        )
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .filter(OrganizationMembership.user_id == user.id)
        .order_by(OrganizationMembership.id)
        .all()
    )
    return AuthMeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_platform_admin=user.is_platform_admin,
        organizations=[
            AuthOrganizationOut(id=org_id, name=org_name, role=role, status=org_status)
            for org_id, org_name, role, org_status in rows
        ],
    )


@router.get("/me", response_model=AuthMeOut)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _build_auth_me(db, current_user)


@router.patch("/me", response_model=AuthMeOut)
def update_me(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == current_user.id)
        .with_for_update()
        .first()
    )
    if user is None or not user.is_active or user.deleted_at is not None:
        raise HTTPException(401, "Could not validate credentials")

    user.full_name = payload.full_name
    db.commit()
    db.refresh(user)
    return _build_auth_me(db, user)


@router.post("/password/change", response_model=AuthSecurityOut)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == current_user.id)
        .with_for_update()
        .first()
    )
    if user is None or not user.is_active or user.deleted_at is not None:
        raise HTTPException(401, "Could not validate credentials")
    if is_ops_actor_email(user.email):
        raise HTTPException(403, "Cannot modify password for the system ops actor account")
    if not user.hashed_password:
        raise HTTPException(
            400,
            "This account does not have a password set. Use Forgot Password to set one.",
        )
    client_ip = _client_ip(request)
    normalized_email = normalize_email(user.email)
    _check_login_rate_limit(client_ip, normalized_email)
    if not verify_password(payload.current_password, user.hashed_password):
        _record_login_failure(client_ip, normalized_email)
        raise HTTPException(401, "Invalid current password")
    _clear_login_failures_for_pair(client_ip, normalized_email)
    if payload.new_password == payload.current_password:
        raise HTTPException(400, "New password must be different from your current password")

    now = datetime.now(timezone.utc)
    user.hashed_password = hash_password(payload.new_password)
    user.token_version = int(user.token_version or 0) + 1

    current_family_id: str | None = None
    raw_refresh_token = request.cookies.get("refresh_token")
    if raw_refresh_token:
        current_token_row = (
            db.query(RefreshToken)
            .filter(
                RefreshToken.token_hash == _token_hash(raw_refresh_token),
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
            )
            .first()
        )
        if current_token_row is not None:
            current_family_id = current_token_row.family_id

    revoke_query = db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        RefreshToken.revoked_at.is_(None),
    )
    if current_family_id is not None:
        revoke_query = revoke_query.filter(RefreshToken.family_id != current_family_id)
    revoke_query.update({RefreshToken.revoked_at: now}, synchronize_session=False)

    db.commit()
    _clear_login_failures_for_pair(_client_ip(request), user.email)
    db.refresh(user)
    return _build_security_out(db, user)


@router.post("/password/forgot", response_model=OtpRequestResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_otp_ip_rate_limit(_client_ip(request))
    email = payload.email
    user = db.query(User).filter(func.lower(User.email) == email).first()
    eligible = bool(
        user is not None
        and user.is_active
        and user.deleted_at is None
        and not is_ops_actor_email(email)
    )
    issue_otp_challenge(
        db,
        email=email,
        purpose=PURPOSE_PASSWORD_RESET,
        user_id=user.id if eligible else None,
        suppress_delivery=not eligible,
    )
    return OtpRequestResponse(
        message="If an account exists for this email, a password reset code has been sent.",
        expires_in=settings.OTP_EXPIRE_SECONDS,
        cooldown_seconds=settings.OTP_RESEND_COOLDOWN_SECONDS,
    )


@router.post("/password/verify-otp", response_model=ForgotPasswordVerifyOut)
def verify_forgot_password_otp(
    payload: ForgotPasswordVerifyRequest,
    db: Session = Depends(get_db),
):
    email = payload.email
    verify_latest_otp_for_email(
        db,
        email=email,
        purpose=PURPOSE_PASSWORD_RESET,
        code=payload.code,
    )
    user = (
        db.query(User)
        .filter(func.lower(User.email) == email)
        .with_for_update()
        .first()
    )
    if (
        user is None
        or not user.is_active
        or user.deleted_at is not None
        or is_ops_actor_email(email)
    ):
        db.commit()
        raise HTTPException(401, "Invalid or expired verification code")

    reset_session = issue_password_reset_session(
        db,
        email=email,
        user_id=user.id,
    )
    db.commit()
    return ForgotPasswordVerifyOut(
        verified=True,
        reset_token=create_challenge_token(
            challenge_id=reset_session.id,
            purpose=PURPOSE_PASSWORD_RESET_VERIFIED,
            email=email,
            expires_seconds=settings.OTP_EXPIRE_SECONDS,
        ),
        expires_in=settings.OTP_EXPIRE_SECONDS,
    )


@router.post("/password/reset", response_model=PasswordResetOut)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    if payload.reset_token:
        try:
            parsed = decode_challenge_token(
                payload.reset_token,
                PURPOSE_PASSWORD_RESET_VERIFIED,
            )
        except ValueError as exc:
            raise HTTPException(401, "Invalid or expired reset session. Please request a new code.") from exc
        email = parsed["email"]
        consume_password_reset_session(
            db,
            challenge_id=parsed["challenge_id"],
            email=email,
        )
    else:
        email = payload.email or ""
        verify_latest_otp_for_email(
            db,
            email=email,
            purpose=PURPOSE_PASSWORD_RESET,
            code=payload.code or "",
        )
    user = (
        db.query(User)
        .filter(func.lower(User.email) == email)
        .with_for_update()
        .first()
    )
    if (
        user is None
        or not user.is_active
        or user.deleted_at is not None
        or is_ops_actor_email(email)
    ):
        db.commit()
        raise HTTPException(401, "Invalid or expired verification code")

    now = datetime.now(timezone.utc)
    user.hashed_password = hash_password(payload.new_password)
    user.token_version = int(user.token_version or 0) + 1
    if user.email_verified_at is None:
        user.email_verified_at = now
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        RefreshToken.revoked_at.is_(None),
    ).update({RefreshToken.revoked_at: now}, synchronize_session=False)

    db.commit()
    _clear_login_failures_for_pair(_client_ip(request), email)
    return PasswordResetOut(reset=True)


@router.post("/account/delete/request", response_model=ChallengeIssuedResponse)
def request_delete_account_otp(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_ops_actor_email(current_user.email):
        raise HTTPException(403, "Cannot delete the system ops actor account")
    if current_user.hashed_password:
        raise HTTPException(400, "Enter your password to confirm account deletion")

    enforce_otp_ip_rate_limit(_client_ip(request))
    challenge, _ = issue_otp_challenge(
        db,
        email=current_user.email,
        purpose=PURPOSE_DELETE_ACCOUNT,
        user_id=current_user.id,
    )
    return _build_challenge_response(challenge.id, PURPOSE_DELETE_ACCOUNT, current_user.email)


@router.delete("/me", response_model=DeleteAccountOut)
def delete_my_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == current_user.id)
        .with_for_update()
        .first()
    )
    if user is None or not user.is_active or user.deleted_at is not None:
        raise HTTPException(401, "Could not validate credentials")
    if is_ops_actor_email(user.email):
        raise HTTPException(403, "Cannot delete the system ops actor account")

    owned_org_names = [
        org_name
        for (org_name,) in db.query(Organization.name)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .filter(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.role == "owner",
        )
        .order_by(Organization.id)
        .all()
    ]
    if owned_org_names:
        raise HTTPException(
            409,
            "Transfer ownership or delete the organizations you own before deleting your account: "
            + ", ".join(owned_org_names),
        )

    original_email = normalize_email(user.email)
    if user.hashed_password:
        if not payload.password:
            raise HTTPException(400, "Password is required to delete your account")
        client_ip = _client_ip(request)
        _check_login_rate_limit(client_ip, original_email)
        if not verify_password(payload.password, user.hashed_password):
            _record_login_failure(client_ip, original_email)
            raise HTTPException(401, "Invalid password")
        _clear_login_failures_for_pair(client_ip, original_email)
    else:
        if not payload.challenge_token or not payload.code:
            raise HTTPException(400, "Verification code is required to delete your account")
        try:
            parsed = decode_challenge_token(payload.challenge_token, PURPOSE_DELETE_ACCOUNT)
        except ValueError as exc:
            raise HTTPException(401, str(exc)) from exc

        if parsed["email"] != original_email:
            raise HTTPException(401, "Invalid or expired verification code")

        challenge = verify_otp_by_challenge_id(
            db,
            challenge_id=parsed["challenge_id"],
            email=parsed["email"],
            purpose=PURPOSE_DELETE_ACCOUNT,
            code=payload.code,
        )
        if challenge.user_id != user.id:
            db.commit()
            raise HTTPException(401, "Invalid or expired verification code")

    now = datetime.now(timezone.utc)
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id).delete(synchronize_session=False)
    db.query(UserOAuthAccount).filter(UserOAuthAccount.user_id == user.id).delete(synchronize_session=False)
    db.query(AuthOtpChallenge).filter(
        or_(
            AuthOtpChallenge.user_id == user.id,
            AuthOtpChallenge.email == original_email,
        )
    ).delete(synchronize_session=False)
    db.query(OrganizationMembership).filter(
        OrganizationMembership.user_id == user.id
    ).delete(synchronize_session=False)
    db.query(CandidateDecision).filter(
        CandidateDecision.updated_by == user.id
    ).update({CandidateDecision.updated_by: None}, synchronize_session=False)
    db.query(OrganizationRequest).filter(
        OrganizationRequest.requested_by == user.id,
        OrganizationRequest.status == "pending",
    ).update(
        {
            OrganizationRequest.status: "cancelled",
            OrganizationRequest.cancelled_at: now,
        },
        synchronize_session=False,
    )

    user.email = f"deleted-user-{user.id}-{uuid.uuid4().hex[:12]}@deleted.invalid"
    user.full_name = None
    user.hashed_password = None
    user.email_verified_at = None
    user.two_factor_enabled = False
    user.is_active = False
    user.is_platform_admin = False
    user.token_version = int(user.token_version or 0) + 1
    user.deleted_at = now
    db.commit()

    response.delete_cookie(
        key="refresh_token",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/auth",
    )
    return DeleteAccountOut(deleted=True)
