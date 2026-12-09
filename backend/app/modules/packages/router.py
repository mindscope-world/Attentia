import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.modules.packages.models import Package, Subscription, SubscriptionStatus
from app.modules.packages.schemas import PackageIn, PackageOut, PackageUpdateIn, SubscriptionOut
from app.modules.packages.service import active_subscription
from app.modules.users.deps import AdminUser, CurrentUser, DbSession

router = APIRouter(prefix="/packages", tags=["packages"])


@router.get("", response_model=list[PackageOut])
async def list_packages(session: DbSession, include_inactive: bool = False) -> list[Package]:
    q = select(Package).order_by(Package.sort_order, Package.price)
    if not include_inactive:
        q = q.where(Package.is_active.is_(True))
    return list(await session.scalars(q))


def _instant_allowed(username: str) -> bool:
    names = {n.strip().lower() for n in settings.instant_package_usernames.split(",") if n.strip()}
    return settings.env != "production" and username.lower() in names


@router.get("/instant-access")
async def instant_access(user: CurrentUser) -> dict[str, bool]:
    """Whether this account may take a package without paying (test accounts, never in production)."""
    return {"enabled": _instant_allowed(user.username)}


@router.post("/{package_id}/activate", response_model=SubscriptionOut)
async def activate_without_payment(package_id: uuid.UUID, user: CurrentUser, session: DbSession) -> Subscription | None:
    if not _instant_allowed(user.username):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Packages are activated by paying for them")
    pkg = await session.get(Package, package_id)
    if pkg is None or not pkg.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Package not available")
    for other in await session.scalars(
        select(Subscription).where(Subscription.user_id == user.id, Subscription.status.in_([SubscriptionStatus.active, SubscriptionStatus.pending_payment]))
    ):
        other.status = SubscriptionStatus.cancelled
    now = datetime.now(UTC)
    sub = Subscription(user_id=user.id, package_id=pkg.id, status=SubscriptionStatus.active, activated_at=now,
                       expires_at=now + timedelta(days=pkg.duration_days))
    session.add(sub)
    await session.commit()
    return await active_subscription(session, user.id)  # reloaded with its package for the response


@router.get("/subscription", response_model=SubscriptionOut | None)
async def my_subscription(user: CurrentUser, session: DbSession):
    return await active_subscription(session, user.id)


@router.post("", response_model=PackageOut, status_code=status.HTTP_201_CREATED)
async def create_package(body: PackageIn, _: AdminUser, session: DbSession) -> Package:
    if await session.scalar(select(Package.id).where(Package.code == body.code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Package code already exists")
    pkg = Package(**body.model_dump())
    session.add(pkg)
    await session.commit()
    return pkg


@router.patch("/{package_id}", response_model=PackageOut)
async def update_package(
    package_id: uuid.UUID, body: PackageUpdateIn, _: AdminUser, session: DbSession
) -> Package:
    pkg = await session.get(Package, package_id)
    if pkg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Package not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(pkg, field, value)
    await session.commit()
    return pkg
