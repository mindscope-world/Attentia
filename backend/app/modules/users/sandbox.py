"""Test-account sandbox.

The test account gets one hidden wallet per slot (free trial, Starter, Growth, Pro). Each wallet is an
ordinary user row with its own ledger, ads and subscription, so all the normal rules (quotas, balances,
withdrawal minimums) apply to it unchanged. Switching slots swaps which wallet the session is signed in
as; resetting retires every wallet and starts fresh ones. Never available in production.
"""
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.modules.packages.models import Package, Subscription, SubscriptionStatus
from app.modules.rewards.models import LedgerAccount, LedgerEntry
from app.modules.users.models import User
from app.modules.verification.models import Interaction, InteractionStatus

TRIAL = "trial"


def sandbox_allowed(username: str) -> bool:
    names = {n.strip().lower() for n in settings.instant_package_usernames.split(",") if n.strip()}
    return settings.env != "production" and username.lower() in names


def is_sandbox_root(user: User) -> bool:
    return user.sandbox_owner_id is None and sandbox_allowed(user.username)


async def root_of(session: AsyncSession, user: User) -> User | None:
    root = user if user.sandbox_owner_id is None else await session.get(User, user.sandbox_owner_id)
    return root if root is not None and sandbox_allowed(root.username) else None


async def slots(session: AsyncSession) -> list[tuple[str, Package | None]]:
    pkgs = list(await session.scalars(select(Package).where(Package.is_active.is_(True)).order_by(Package.sort_order, Package.price)))
    return [(TRIAL, None)] + [(p.code, p) for p in pkgs]


async def wallet(session: AsyncSession, root: User, slot: str) -> User:
    """The current (non-retired) wallet for a slot, created on first use."""
    existing = await session.scalar(
        select(User).where(User.sandbox_owner_id == root.id, User.sandbox_slot == slot, User.is_active.is_(True))
    )
    if existing is not None:
        return existing
    package = None
    if slot != TRIAL:
        package = await session.scalar(select(Package).where(Package.code == slot, Package.is_active.is_(True)))
        if package is None:
            raise ValueError("Unknown package")
    generation = int(await session.scalar(select(func.count(User.id)).where(User.sandbox_owner_id == root.id, User.sandbox_slot == slot)) or 0) + 1
    local, _, domain = root.email.partition("@")
    w = User(
        email=f"{local}+{slot}-{generation}@{domain}",
        username=f"{root.username}~{slot}~{generation}",
        password_hash=root.password_hash,
        full_name=root.full_name,
        role=root.role,
        kyc_status=root.kyc_status,
        phone=root.phone,
        sandbox_owner_id=root.id,
        sandbox_slot=slot,
        email_verified_at=datetime.now(UTC),
    )
    session.add(w)
    await session.flush()
    if package is not None:
        now = datetime.now(UTC)
        session.add(Subscription(user_id=w.id, package_id=package.id, status=SubscriptionStatus.active,
                                 activated_at=now, expires_at=now + timedelta(days=package.duration_days)))
    return w


async def switch(session: AsyncSession, root: User, slot: str) -> User:
    w = await wallet(session, root, slot)
    root.sandbox_current_id = w.id
    return w


async def current(session: AsyncSession, root: User) -> User:
    if root.sandbox_current_id:
        w = await session.get(User, root.sandbox_current_id)
        if w is not None and w.is_active:
            return w
    return await switch(session, root, TRIAL)


async def reset(session: AsyncSession, root: User) -> User:
    """Retire every wallet (their history stays, unreachable) and start over on the free trial."""
    for w in await session.scalars(select(User).where(User.sandbox_owner_id == root.id, User.is_active.is_(True))):
        w.is_active = False
    root.sandbox_current_id = None
    await session.flush()
    return await switch(session, root, TRIAL)


async def summary(session: AsyncSession, root: User, active: User) -> list[dict]:
    out = []
    for slot, pkg in await slots(session):
        w = await session.scalar(
            select(User).where(User.sandbox_owner_id == root.id, User.sandbox_slot == slot, User.is_active.is_(True))
        )
        balance, ads = 0, 0
        if w is not None:
            balance = await session.scalar(
                select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
                    LedgerEntry.user_id == w.id, LedgerEntry.account == LedgerAccount.rewards
                )
            )
            ads = await session.scalar(
                select(func.count(Interaction.id)).where(Interaction.user_id == w.id, Interaction.status == InteractionStatus.verified)
            )
        out.append(dict(slot=slot, name="Free trial" if pkg is None else pkg.name, balance=str(balance), ads=int(ads or 0),
                        active=(w is not None and w.id == active.id) or (w is None and False)))
    return out
