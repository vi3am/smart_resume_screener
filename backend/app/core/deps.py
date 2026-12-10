from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.core.security import normalize_email
from app.database import get_db
from app.models.models import User
from app.config import settings

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


def is_ops_actor_email(email: str | None) -> bool:
    """Return True if email matches the backend ops-admin system actor address."""
    if not email or not isinstance(email, str):
        return False
    actor_email = normalize_email(settings.OPS_ADMIN_ACTOR_EMAIL)
    if not actor_email:
        return False
    return normalize_email(email) == actor_email


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(status_code=401, detail="Could not validate credentials")
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        email = payload.get("sub")
        if not isinstance(email, str) or payload.get("typ") != "access":
            raise credentials_exception
    except JWTError as exc:
        raise credentials_exception from exc

    if is_ops_actor_email(email):
        raise credentials_exception

    user = db.query(User).filter(func.lower(User.email) == normalize_email(email)).first()
    if user is None or not user.is_active:
        raise credentials_exception

    token_tv = payload.get("tv", 0)
    if (
        not isinstance(token_tv, int)
        or isinstance(token_tv, bool)
        or token_tv != int(user.token_version or 0)
    ):
        raise credentials_exception
    return user


def require_platform_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.is_platform_admin is not True:
        raise HTTPException(
            status_code=403,
            detail="Platform administrator privileges are required",
        )
    return current_user

