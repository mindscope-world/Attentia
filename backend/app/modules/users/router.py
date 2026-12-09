import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app.core.phone import normalise_phone
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.users.deps import AdminUser, CurrentUser, DbSession
from app.modules.users import sandbox
from app.modules.users.models import User
from app.modules.users.schemas import (
    AdminUserUpdateIn,
    ChangePasswordIn,
    LoginIn,
    RegisterIn,
    TokenOut,
    UserOut,
    UserUpdateIn,
)
from app.modules.users.service import UserExistsError, authenticate, create_user

auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])


def _token_for(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(str(user.id), user.role.value),
        user=UserOut.model_validate(user),
    )


@auth_router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, session: DbSession) -> TokenOut:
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
        )
    except UserExistsError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
    await session.commit()
    return _token_for(user)


@auth_router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: DbSession) -> TokenOut:
    user = await authenticate(session, body.identifier, body.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username/email or password.")
    if not user.is_active:
        # Only revealed once the password is correct, so this can't be used to probe for accounts.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Your account has been suspended. Please contact support to have it reviewed."
        )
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

    rules, members = await session.run_sync(lambda s: (pay.get_rules(s), pay.referral_network(s, user.id)))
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
