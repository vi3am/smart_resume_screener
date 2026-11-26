import base64
import json
import threading
import time

from fastapi import HTTPException
import httpx
from joserfc import jwt as jose_jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from joserfc.jwt import JWTClaimsRegistry

from app.config import settings
from app.core.security import normalize_email

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_JWKS_CACHE_TTL_SECONDS = 3600.0
_JWKS_MIN_REFRESH_COOLDOWN_SECONDS = 60.0

_jwks_lock = threading.Lock()
_jwks_cache: dict | None = None
_jwks_expires_at: float = 0.0
_jwks_last_fetched_at: float = 0.0


def clear_google_jwks_cache() -> None:
    """Clear the cached Google JWKS set (primarily for tests)."""
    global _jwks_cache, _jwks_expires_at, _jwks_last_fetched_at
    with _jwks_lock:
        _jwks_cache = None
        _jwks_expires_at = 0.0
        _jwks_last_fetched_at = 0.0


def get_google_jwks(*, force_refresh: bool = False) -> dict:
    """Fetch and cache Google's OpenID Connect JWKS keys."""
    global _jwks_cache, _jwks_expires_at, _jwks_last_fetched_at
    now = time.monotonic()
    with _jwks_lock:
        if not force_refresh and _jwks_cache is not None and now < _jwks_expires_at:
            return _jwks_cache

    try:
        response = httpx.get(GOOGLE_JWKS_URL, timeout=10.0)
        response.raise_for_status()
        jwks = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Unable to reach Google identity keys") from exc

    if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
        raise HTTPException(status_code=502, detail="Invalid Google identity key response")

    fetched_at = time.monotonic()
    with _jwks_lock:
        _jwks_cache = jwks
        _jwks_expires_at = fetched_at + _JWKS_CACHE_TTL_SECONDS
        _jwks_last_fetched_at = fetched_at
    return jwks


def _extract_unverified_rs256_kid(id_token: str) -> str:
    if not isinstance(id_token, str) or id_token.count(".") != 2:
        raise HTTPException(status_code=401, detail="Invalid Google ID token")
    header_b64, payload_b64, signature_b64 = id_token.split(".")
    if not header_b64 or not payload_b64 or not signature_b64:
        raise HTTPException(status_code=401, detail="Invalid Google ID token")
    try:
        padded = header_b64 + "=" * (-len(header_b64) % 4)
        header = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=401, detail="Invalid Google ID token") from exc

    if not isinstance(header, dict) or header.get("alg") != "RS256":
        raise HTTPException(status_code=401, detail="Invalid Google ID token")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid.strip():
        raise HTTPException(status_code=401, detail="Invalid Google ID token")
    return kid


def exchange_google_code(code: str, redirect_uri: str = "postmessage") -> str:
    """Exchange a Google OAuth authorization code for an ID token."""
    client_id = (settings.GOOGLE_CLIENT_ID or "").strip()
    client_secret = (settings.GOOGLE_CLIENT_SECRET or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    if redirect_uri not in settings.google_allowed_redirect_uris:
        raise HTTPException(status_code=400, detail="Disallowed Google OAuth redirect_uri")

    try:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to complete Google authentication") from exc

    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Google authentication failed")

    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Google authentication failed") from exc

    id_token = payload.get("id_token")
    if not isinstance(id_token, str) or not id_token.strip():
        raise HTTPException(status_code=401, detail="Google authentication did not return an ID token")
    return id_token


def verify_google_id_token(id_token: str) -> dict[str, str | int | None]:
    """Verify a Google ID token against Google's JWKS and return normalized profile claims."""
    client_id = (settings.GOOGLE_CLIENT_ID or "").strip()
    if not client_id:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")

    kid = _extract_unverified_rs256_kid(id_token)
    jwks = get_google_jwks(force_refresh=False)
    known_kids = {k.get("kid") for k in jwks.get("keys", []) if isinstance(k, dict)}
    if kid not in known_kids:
        with _jwks_lock:
            can_refresh = (
                time.monotonic() - _jwks_last_fetched_at >= _JWKS_MIN_REFRESH_COOLDOWN_SECONDS
            )
        if can_refresh:
            jwks = get_google_jwks(force_refresh=True)

    try:
        key_set = KeySet.import_key_set(jwks)
        decoded = jose_jwt.decode(id_token, key_set, algorithms=["RS256"])
    except (JoseError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid Google ID token") from exc

    claims_registry = JWTClaimsRegistry(
        iss={
            "essential": True,
            "values": ["https://accounts.google.com", "accounts.google.com"],
        },
        aud={"essential": True, "value": client_id},
        sub={"essential": True},
        exp={"essential": True},
    )
    try:
        claims_registry.validate(decoded.claims)
    except (JoseError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired Google ID token") from exc

    iat = decoded.claims.get("iat")
    if iat is not None and (not isinstance(iat, (int, float)) or iat > time.time() + 60):
        raise HTTPException(status_code=401, detail="Invalid or expired Google ID token")

    email = decoded.claims.get("email")
    email_verified = decoded.claims.get("email_verified")
    if not isinstance(email, str) or not email.strip():
        raise HTTPException(status_code=400, detail="Google account email is unavailable")
    if email_verified is not True:
        raise HTTPException(status_code=400, detail="Google account email is not verified")

    raw_name = decoded.claims.get("name")
    full_name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None

    return {
        "sub": str(decoded.claims["sub"]),
        "email": normalize_email(email),
        "full_name": full_name,
        "exp": int(decoded.claims["exp"]),
    }
