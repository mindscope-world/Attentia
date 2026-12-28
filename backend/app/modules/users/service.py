from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.mailer import send_email
from app.core.security import (
    create_email_verification_token,
    create_password_reset_token,
    hash_password,
    verify_password,
)
from app.modules.users.models import Role, User


class UserExistsError(Exception):
    pass


def _derive_username(email: str) -> str:
    return email.split("@", 1)[0].lower()[:48]


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    username: str | None = None,
    full_name: str | None = None,
    role: Role = Role.participant,
    phone: str | None = None,
    referred_by_id=None,
    verified: bool = False,
) -> User:
    email = email.strip().lower()
    base = (username or _derive_username(email)).strip().lower()

    existing = await session.scalar(select(User).where(User.email == email))
    if existing:
        raise UserExistsError("An account with this email already exists")

    if phone and await session.scalar(select(User.id).where(User.phone == phone)):
        raise UserExistsError("An account with this phone number already exists")

    candidate = base
    if username is None:
        # Auto-derived usernames get a numeric suffix on collision.
        n = 1
        while await session.scalar(select(User.id).where(User.username == candidate)):
            n += 1
            candidate = f"{base}{n}"
    elif await session.scalar(select(User.id).where(User.username == candidate)):
        raise UserExistsError("This username is taken")

    user = User(
        email=email,
        username=candidate,
        password_hash=hash_password(password),
        full_name=full_name,
        role=role,
        phone=phone,
        referred_by_id=referred_by_id,
        email_verified_at=datetime.now(UTC) if verified else None,
    )
    session.add(user)
    await session.flush()
    return user


async def authenticate(session: AsyncSession, identifier: str, password: str) -> User | None:
    ident = identifier.strip().lower()
    user = await session.scalar(
        select(User).where(or_(func.lower(User.email) == ident, User.username == ident))
    )
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user  # callers must check is_active (suspended accounts authenticate but may not sign in)


async def send_verification_email(user: User) -> bool:
    token = create_email_verification_token(str(user.id), user.email)
    link = f"{settings.frontend_url.rstrip('/')}/?verify={token}"
    hours = settings.email_verification_hours
    name = user.full_name or user.username
    text = (
        f"Hi {name},\n\nConfirm your email to activate your Rewardly account:\n\n{link}\n\n"
        f"This link expires in {hours} hours. If you did not sign up, you can ignore this email."
    )
    html = (
        f"<p>Hi {name},</p><p>Confirm your email to activate your Rewardly account:</p>"
        f'<p><a href="{link}">Confirm my email</a></p>'
        f"<p>This link expires in {hours} hours. If you did not sign up, you can ignore this email.</p>"
    )
    return await send_email(user.email, "Confirm your Rewardly email", text, html)


async def send_password_reset_email(user: User) -> bool:
    """Email a one-time password reset link to the user."""
    token = create_password_reset_token(str(user.id), user.email)
    link = f"{settings.frontend_url.rstrip('/')}/?reset={token}"
    name = user.full_name or user.username
    text = (
        f"Hi {name},\n\nReset your Rewardly password:\n\n{link}\n\n"
        f"This link expires in 1 hour. If you did not request this, you can ignore this email."
    )
    html = (
        f"<p>Hi {name},</p><p>Reset your Rewardly password:</p>"
        f'<p><a href="{link}">Reset my password</a></p>'
        f"<p>This link expires in 1 hour. If you did not request this, you can ignore this email.</p>"
    )
    return await send_email(user.email, "Reset your Rewardly password", text, html)
