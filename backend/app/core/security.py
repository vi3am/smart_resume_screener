from datetime import datetime, timedelta, timezone
import uuid
from jose import JWTError, jwt
from passlib.context import CryptContext
from app.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def normalize_email(email: str) -> str:
    return email.strip().lower()

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except (ValueError, TypeError):
        return False


_DUMMY_PASSWORD_HASH = hash_password("dummy-anti-enumeration-password-v1")


def verify_password_constant_time(plain: str, hashed: str | None) -> bool:
    if hashed:
        return verify_password(plain, hashed)
    verify_password(plain, _DUMMY_PASSWORD_HASH)
    return False

def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire, "iat": now, "jti": str(uuid.uuid4()), "typ": "access"})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_challenge_token(
    challenge_id: str,
    purpose: str,
    email: str,
    expires_seconds: int,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(seconds=expires_seconds)
    payload = {
        "sub": normalize_email(email),
        "cid": challenge_id,
        "purpose": purpose,
        "typ": "otp_challenge",
        "iat": now,
        "exp": expire,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_challenge_token(token: str, expected_purpose: str) -> dict[str, str]:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError as exc:
        raise ValueError("Invalid or expired verification challenge") from exc

    challenge_id = payload.get("cid")
    email = payload.get("sub")
    purpose = payload.get("purpose")
    token_type = payload.get("typ")

    if (
        token_type != "otp_challenge"
        or purpose != expected_purpose
        or not isinstance(challenge_id, str)
        or not challenge_id.strip()
        or not isinstance(email, str)
        or not email.strip()
    ):
        raise ValueError("Invalid or expired verification challenge")

    return {
        "challenge_id": challenge_id.strip(),
        "email": normalize_email(email),
        "purpose": purpose,
    }


def mask_email(email: str) -> str:
    normalized = normalize_email(email)
    local, sep, domain = normalized.partition("@")
    if not sep or not domain:
        return "***"
    if len(local) <= 1:
        masked_local = f"{local}***"
    elif len(local) == 2:
        masked_local = f"{local[0]}***"
    else:
        masked_local = f"{local[0]}***{local[-1]}"
    return f"{masked_local}@{domain}"
