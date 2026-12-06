from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.db.database import SessionDependency
from app.db.models import UserRow


password_hasher = PasswordHasher()
_dummy_hash = password_hasher.hash("netpulse-invalid-account-placeholder")
bearer = HTTPBearer(auto_error=False)


def signing_key() -> str:
    try:
        return get_settings().require_jwt_secret()
    except ValueError as error:
        raise HTTPException(status_code=503, detail="Authentication is not configured") from error


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return password_hasher.verify(password_hash or _dummy_hash, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(username: str) -> str:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    return jwt.encode({"sub": username, "iat": now, "exp": now + timedelta(minutes=settings.access_token_minutes)}, signing_key(), algorithm=settings.jwt_algorithm)


def get_current_user(
    session: SessionDependency,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> UserRow:
    invalid = HTTPException(status_code=401, detail="Invalid or expired credentials", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise invalid
    try:
        claims = jwt.decode(credentials.credentials, signing_key(), algorithms=[get_settings().jwt_algorithm], options={"require": ["sub", "iat", "exp"]})
        username = claims["sub"]
        if not isinstance(username, str) or not username:
            raise invalid
    except jwt.InvalidTokenError:
        raise invalid
    user = session.get(UserRow, username)
    if user is None or not user.is_active or user.role not in ("admin", "viewer"):
        raise invalid
    return user


CurrentUser = Annotated[UserRow, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> UserRow:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required")
    return user