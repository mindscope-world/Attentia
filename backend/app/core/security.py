from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.core.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_access_token(subject: str, role: str, extra: dict[str, Any] | None = None) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        **(extra or {}),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


_VERIFY_TYP = "verify_email"


def create_email_verification_token(user_id: str, email: str) -> str:
    """Signed, expiring link token. Bound to the email so it dies if the address ever changes."""
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "email": email,
        "typ": _VERIFY_TYP,
        "iat": now,
        "exp": now + timedelta(hours=settings.email_verification_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_email_verification_token(token: str) -> dict[str, Any]:
    """Raises jwt.PyJWTError when invalid/expired, or when it is not a verification token (e.g. a login token)."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("typ") != _VERIFY_TYP:
        raise jwt.InvalidTokenError("wrong token type")
    return payload
