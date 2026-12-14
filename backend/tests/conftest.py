"""Integration tests against real Postgres, Redis and S3 (docker compose up postgres redis objectstore)."""

import os
import secrets

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://attentia:attentia@localhost:25432/attentia_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:26379/5")
os.environ.setdefault("S3_BUCKET", "attentia-test")
os.environ.setdefault("SEED_ADMIN_PASSWORD", secrets.token_urlsafe(16))
os.environ["ENV"] = "test"
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"  # flow covered in test_email_verification.py
os.environ["EMAIL_CHECK_DELIVERABILITY"] = "false"  # tests stay offline; see test_email_check.py

import psycopg  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.celery_app import celery_app  # noqa: E402
from app.core.config import settings  # noqa: E402

celery_app.conf.task_always_eager = True
celery_app.conf.task_eager_propagates = True


def _ensure_database():
    admin_url = settings.sync_database_url.replace("+psycopg", "").rsplit("/", 1)[0] + "/postgres"
    db = settings.sync_database_url.rsplit("/", 1)[1]
    with psycopg.connect(admin_url, autocommit=True) as conn:
        if not conn.execute("select 1 from pg_database where datname=%s", (db,)).fetchone():
            conn.execute(f'create database "{db}"')


_ensure_database()

import app.models  # noqa: E402,F401
from app.core import cache, storage  # noqa: E402
from app.core.db import Base, SyncSessionLocal, engine, sync_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import run as seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(sync_engine)
    Base.metadata.create_all(sync_engine)
    storage.ensure_bucket()
    yield
    sync_engine.dispose()


@pytest.fixture(autouse=True)
async def clean(schema):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with SyncSessionLocal() as s:
        s.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        s.commit()
    seed()
    await cache.get_redis().flushdb()
    yield
    await engine.dispose()


class _Client(AsyncClient):
    """Registration needs a phone number; give test registrations a unique one unless they set it."""

    _n = 0

    async def post(self, url, *args, **kwargs):
        body = kwargs.get("json")
        if url == "/auth/register" and isinstance(body, dict) and "phone" not in body:
            type(self)._n += 1
            kwargs["json"] = {**body, "phone": f"07{10000000 + type(self)._n}"}
        return await super().post(url, *args, **kwargs)


@pytest.fixture
async def client():
    async with _Client(transport=ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c


async def login(client, identifier, password) -> dict[str, str]:
    r = await client.post("/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def give_demo_package(code: str = "growth") -> None:
    """The demo account starts without a package (free trial only); most tests need one."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select as _select

    from app.modules.packages.models import Package, Subscription, SubscriptionStatus
    from app.modules.users.models import User

    with SyncSessionLocal() as s:
        uid = s.scalar(_select(User.id).where(User.username == "demo"))
        pkg = s.scalar(_select(Package).where(Package.code == code))
        now = datetime.now(UTC)
        s.add(Subscription(user_id=uid, package_id=pkg.id, status=SubscriptionStatus.active, activated_at=now,
                           expires_at=now + timedelta(days=pkg.duration_days)))
        s.commit()


@pytest.fixture
async def demo(client):
    give_demo_package()
    return await login(client, "demo", "demo-password")


@pytest.fixture
async def demo_trial(client):
    """The demo account as seeded: no package."""
    return await login(client, "demo", "demo-password")


@pytest.fixture
async def admin(client):
    return await login(client, settings.seed_admin_email, settings.seed_admin_password)


@pytest.fixture
async def advertiser(client):
    return await login(client, "advertiser", "advertiser-password")


def make_withdrawable(username: str, ads: int = 3, invites: int = 3, depositors: int = 2) -> None:
    """Give a user what a withdrawal needs: verified ads, invited friends and friends who deposited."""
    import uuid as _uuid
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select as _select

    from app.modules.campaigns.models import Campaign
    from app.modules.users.models import User
    from app.modules.verification.models import Interaction, InteractionStatus

    with SyncSessionLocal() as s:
        uid = s.scalar(_select(User.id).where(User.username == username))
        cid = s.scalar(_select(Campaign.id).limit(1))
        now = datetime.now(UTC)
        for i in range(ads):
            s.add(Interaction(user_id=uid, campaign_id=cid, day=(now - timedelta(days=i + 1)).date(), status=InteractionStatus.verified,
                              started_at=now, required_seconds=1, verified_at=now, events=[]))
        add_referrals(s, uid, invites, depositors)
        s.commit()


def add_referrals(s, referrer_id, invites: int, depositors: int) -> None:
    import secrets
    import uuid as _uuid
    from datetime import UTC, datetime, timedelta

    from app.modules.payments.models import Deposit, DepositStatus, Network
    from app.modules.users.models import User

    for i in range(invites):
        u = User(email=f"inv{secrets.token_hex(4)}@example.com", username=f"inv{secrets.token_hex(4)}", password_hash="x",
                 phone="25470" + "".join(secrets.choice("0123456789") for _ in range(7)), referred_by_id=referrer_id)
        s.add(u)
        s.flush()
        if i < depositors:
            s.add(Deposit(user_id=u.id, network=Network.mpesa, asset="USD", address=f"RWD-{_uuid.uuid4().hex[:8]}",
                          derivation_index=10_000 + secrets.randbelow(10**6), expected_amount=25, fee_amount=0,
                          required_confirmations=1, status=DepositStatus.confirmed,
                          expires_at=datetime.now(UTC) + timedelta(days=1)))
