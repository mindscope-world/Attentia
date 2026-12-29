import logging
import uuid
from datetime import UTC, datetime

import jwt
import redis.asyncio as aioredis
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app.core.cache import get_redis
from app.core.config import settings
from app.core.email_check import InvalidEmailError, ensure_real_email
from app.core.phone import normalise_phone
from app.core.security import (
    create_access_token,
    decode_email_verification_token,
    decode_password_reset_token,
    hash_password,
    verify_password,
)
from app.modules.users.deps import AdminUser, CurrentUser, DbSession
from app.modules.users import sandbox
from app.modules.users.models import User
from app.modules.users.schemas import (
    AdminUserUpdateIn,
    ChangePasswordIn,
    DeleteAccountIn,
    ForgotPasswordIn,
    LoginIn,
    RegisterIn,
    ResendVerificationIn,
    ResetPasswordIn,
    TokenOut,
    UserOut,
    UserUpdateIn,
    VerificationPendingOut,
    VerifyEmailIn,
)
from app.modules.users.service import UserExistsError, authenticate, create_user, send_password_reset_email, send_verification_email

log = logging.getLogger(__name__)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])


def _token_for(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(str(user.id), user.role.value),
        user=UserOut.model_validate(user),
    )


@auth_router.post("/register", response_model=TokenOut | VerificationPendingOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, session: DbSession) -> TokenOut | VerificationPendingOut:
    try:
        await ensure_real_email(body.email)
    except InvalidEmailError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    referrer_id = None
    if body.referral_code and body.referral_code.strip():
        referrer_id = await session.scalar(select(User.id).where(User.referral_code == body.referral_code.strip().upper()))
        if referrer_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "That referral code does not exist. Check it, or leave it empty.")
    try:
        user = await create_user(
            session,
            email=body.email,
            password=body.password,
            username=body.username,
            full_name=body.full_name,
            phone=body.phone,
            referred_by_id=referrer_id,
            verified=not settings.require_email_verification,
        )
    except UserExistsError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    await session.commit()
    if not settings.require_email_verification:
        return _token_for(user)
    # The confirmation link is sent by email, so without an SMTP host it can
    # never reach a real user. Auto-verify the account and issue a token so
    # sign-up works in environments that cannot send mail. Once SMTP is
    # configured, the email flow below applies and verification is required.
    if not settings.smtp_host:
        user.email_verified_at = datetime.now(UTC)
        await session.commit()
        return _token_for(user)
    await send_verification_email(user)  # failure is logged; the user can ask for another link
    return VerificationPendingOut(
        email=user.email,
        message="Check your inbox: we sent a confirmation link. Confirm your email to activate your account.",
    )


def _unverified() -> HTTPException:
    return HTTPException(
        status.HTTP_403_FORBIDDEN,
        {"code": "email_not_verified", "message": "Please confirm your email first. Check your inbox for the link."},
    )


@auth_router.post("/verify-email", response_model=TokenOut)
async def verify_email(body: VerifyEmailIn, session: DbSession) -> TokenOut:
    """Consumes the emailed link token: marks the address as owned by this user and signs them in."""
    bad = HTTPException(status.HTTP_400_BAD_REQUEST, "This confirmation link is invalid or has expired. Request a new one.")
    try:
        payload = decode_email_verification_token(body.token)
        user = await session.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise bad
    if user is None or user.email != payload.get("email"):
        raise bad
    if user.email_verified_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This email is already confirmed. Please log in.")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account has been suspended. Please contact support.")
    user.email_verified_at = datetime.now(UTC)
    await session.commit()
    return _token_for(user)


RESEND_COOLDOWN_SECONDS = 60


@auth_router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
async def resend_verification(body: ResendVerificationIn, session: DbSession) -> dict[str, str]:
    """Always answers the same way, so it cannot be used to discover which emails have accounts."""
    email = body.email.strip().lower()
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None and user.email_verified_at is None and user.is_active:
        allowed = True
        try:
            allowed = bool(await get_redis().set(f"verify_resend:{email}", "1", ex=RESEND_COOLDOWN_SECONDS, nx=True))
        except aioredis.RedisError:
            pass  # no rate limit rather than no email
        if allowed:
            await send_verification_email(user)
    return {"message": "If that account is awaiting confirmation, a new link is on its way."}


RESET_COOLDOWN_SECONDS = 60


@auth_router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(body: ForgotPasswordIn, session: DbSession) -> dict[str, str]:
    """Always answers the same way, so it cannot be used to discover which emails have accounts."""
    email = body.email.strip().lower()
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None and user.is_active:
        allowed = True
        try:
            allowed = bool(await get_redis().set(f"reset:{email}", "1", ex=RESET_COOLDOWN_SECONDS, nx=True))
        except aioredis.RedisError:
            pass  # no rate limit rather than no email
        if allowed:
            await send_password_reset_email(user)
    return {"message": "If that account exists, a password reset link is on its way."}


@auth_router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(body: ResetPasswordIn, session: DbSession) -> None:
    bad = HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has expired. Request a new one.")
    try:
        payload = decode_password_reset_token(body.token)
        user = await session.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise bad
    if user is None or user.email != payload.get("email"):
        raise bad
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account has been suspended. Please contact support.")
    user.password_hash = hash_password(body.new_password)
    await session.commit()


@auth_router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: DbSession) -> TokenOut:
    user = await authenticate(session, body.identifier, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username/email or password.")
    if not user.is_active:
        # Only revealed once the password is correct, so this can't be used to probe for accounts.
        detail = (
            f"Your account has been suspended. {user.ban_reason}"
            if user.ban_reason
            else "Your account has been suspended. Please contact support to have it reviewed."
        )
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "account_suspended", "message": detail},
        )
    if user.email_verified_at is None:
        # After the password check, like the suspension notice, so it cannot be used to probe for accounts.
        raise _unverified()
    if sandbox.is_sandbox_root(user):
        # The test account signs in to whichever package wallet it was last using.
        user = await sandbox.current(session, user)
        await session.commit()
    return _token_for(user)


@users_router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user


class MemberOut(BaseModel):
    name: str  # masked: members' privacy is kept
    level: int  # 1 = invited by you, 2/3 = invited by your invitees
    joined: datetime
    tier: str | None  # active package, if any
    tasks_today: int
    deposited: bool


class ReferralsOut(BaseModel):
    code: str
    invited: int  # level 1
    depositors: int  # level 1 with a confirmed deposit
    invites_required: int
    depositors_required: int
    extended: int  # levels 2 and 3
    active_today: int  # members who verified a task today
    members: list[MemberOut]


@users_router.get("/me/referrals", response_model=ReferralsOut)
async def my_referrals(user: CurrentUser, session: DbSession) -> ReferralsOut:
    """Who is in this user's network (real data), and progress toward the withdrawal requirement."""
    from app.modules.payments import service as pay
    from app.modules.packages.models import Subscription, SubscriptionStatus

    now = datetime.now(UTC)
    sub = await session.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user.id,
            Subscription.status == SubscriptionStatus.active,
            Subscription.expires_at > now,
        )
        .order_by(Subscription.activated_at.desc())
        .limit(1)
    )
    pkg = sub.package if sub else None

    rules, members = await session.run_sync(
        lambda s: (pay.get_rules(s, pkg), pay.referral_network(s, user.id))
    )
    direct = [m for m in members if m["level"] == 1]
    return ReferralsOut(
        code=user.referral_code,
        invited=len(direct),
        depositors=sum(1 for m in direct if m["deposited"]),
        invites_required=rules.min_invites,
        depositors_required=rules.min_depositors,
        extended=sum(1 for m in members if m["level"] > 1),
        active_today=sum(1 for m in members if m["tasks_today"] > 0),
        members=[MemberOut(**m) for m in members],
    )


@users_router.patch("/me", response_model=UserOut)
async def update_me(body: UserUpdateIn, user: CurrentUser, session: DbSession) -> User:
    data = body.model_dump(exclude_unset=True)
    if "phone" in data:
        new = normalise_phone(data["phone"] or "")
        if new is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid Kenyan mobile number, e.g. 0712 345 678")
        if new != user.phone:
            if user.phone and not (body.current_password and verify_password(body.current_password, user.password_hash)):
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Enter your current password to change your phone number.")
            if await session.scalar(select(User.id).where(User.phone == new, User.id != user.id)):
                raise HTTPException(status.HTTP_409_CONFLICT, "That phone number is already used by another account.")
            user.phone = new
    if "full_name" in data:
        user.full_name = data["full_name"]
    await session.commit()
    return user


@users_router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(body: ChangePasswordIn, user: CurrentUser, session: DbSession) -> None:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    if body.current_password == body.new_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password you have not used before.")
    user.password_hash = hash_password(body.new_password)
    await session.commit()


@users_router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(body: DeleteAccountIn, user: CurrentUser, session: DbSession) -> None:
    """Delete the authenticated user's own account. Requires current password confirmation."""
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    await session.delete(user)
    await session.commit()


@users_router.get("", response_model=list[UserOut])
async def list_users(_: AdminUser, session: DbSession, limit: int = 100, offset: int = 0) -> list[User]:
    rows = await session.scalars(
        select(User).order_by(User.created_at.desc()).limit(min(limit, 500)).offset(offset)
    )
    return list(rows)


@users_router.patch("/{user_id}", response_model=UserOut)
async def admin_update_user(
    user_id: uuid.UUID, body: AdminUserUpdateIn, _: AdminUser, session: DbSession
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    await session.commit()
    return user


class SandboxSlotOut(BaseModel):
    slot: str
    name: str
    balance: str
    ads: int
    active: bool


class SandboxOut(BaseModel):
    enabled: bool
    slots: list[SandboxSlotOut] = []


class SandboxSwitchIn(BaseModel):
    slot: str


@users_router.get("/me/sandbox", response_model=SandboxOut)
async def my_sandbox(user: CurrentUser, session: DbSession) -> SandboxOut:
    root = await sandbox.root_of(session, user)
    if root is None:
        return SandboxOut(enabled=False)
    return SandboxOut(enabled=True, slots=[SandboxSlotOut(**s) for s in await sandbox.summary(session, root, user)])


@users_router.post("/me/sandbox/switch", response_model=TokenOut)
async def sandbox_switch(body: SandboxSwitchIn, user: CurrentUser, session: DbSession) -> TokenOut:
    root = await sandbox.root_of(session, user)
    if root is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the test account can switch packages")
    try:
        target = await sandbox.switch(session, root, body.slot)
    except ValueError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    await session.commit()
    return _token_for(target)


@users_router.post("/me/sandbox/reset", response_model=TokenOut)
async def sandbox_reset(user: CurrentUser, session: DbSession) -> TokenOut:
    """Wipe the test account's balances, ads and packages and start over on the free trial."""
    root = await sandbox.root_of(session, user)
    if root is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the test account can be reset")
    target = await sandbox.reset(session, root)
    await session.commit()
    return _token_for(target)
