import asyncio
from decimal import Decimal

import pytest

from conftest import make_withdrawable
from test_platform import _quick_campaign

GOOD = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"


async def _fund(username, amount="100"):
    import uuid

    from sqlalchemy import select

    from app.core.db import SyncSessionLocal
    from app.modules.rewards.models import EntryType, LedgerAccount
    from app.modules.rewards.service import post
    from app.modules.users.models import User

    with SyncSessionLocal() as s:
        uid = s.scalar(select(User.id).where(User.username == username))
        post(s, user_id=uid, entry_type=EntryType.adjustment, reference_type="test", reference_id=uuid.uuid4(),
             legs=[(LedgerAccount.rewards, Decimal(amount))])
        s.commit()


async def test_phone_is_mandatory_unique_and_protected(client):
    r = await client.post("/auth/register", json={"email": "nophone@example.com", "password": "longpassword"})
    assert r.status_code == 201  # the test client adds one; hit the API without it below
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/v1") as raw:
        assert (await raw.post("/auth/register", json={"email": "x1@example.com", "password": "longpassword"})).status_code == 422
        assert (await raw.post("/auth/register", json={"email": "x2@example.com", "password": "longpassword", "phone": "12345"})).status_code == 422
        ok = await raw.post("/auth/register", json={"email": "x3@example.com", "password": "longpassword", "phone": "+254 722 000 111"})
        assert ok.status_code == 201 and ok.json()["user"]["phone"] == "254722000111"
        assert (await raw.post("/auth/register", json={"email": "x4@example.com", "password": "longpassword", "phone": "0722000111"})).status_code == 409
        h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
        # changing the number needs the password
        assert (await raw.patch("/users/me", json={"phone": "0733000222"}, headers=h)).status_code == 403
        ch = await raw.patch("/users/me", json={"phone": "0733000222", "current_password": "longpassword"}, headers=h)
        assert ch.status_code == 200 and ch.json()["phone"] == "254733000222"


async def test_cannot_withdraw_without_package_ads_or_balance(client):
    r = await client.post("/auth/register", json={"email": "nopkg@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    e = (await client.get("/payments/withdrawal-eligibility", headers=h)).json()
    assert e["allowed"] is False and any("package" in x for x in e["reasons"])
    w = await client.post("/payments/withdrawals", json={"amount": "30", "network": "ERC-20", "address": GOOD}, headers=h)
    assert w.status_code == 403


async def test_withdrawal_rejects_fake_destinations_and_missing_ads(client, demo):
    await _fund("demo")
    w = lambda **kw: client.post("/payments/withdrawals", json={"amount": "40", **kw}, headers=demo)  # noqa: E731

    # a package alone is not enough: ads must be watched with it
    r = await w(network="ERC-20", address=GOOD)
    assert r.status_code == 403 and "more ad" in r.json()["detail"]
    make_withdrawable("demo")

    r = await w(network="ERC-20", address="TJRyWwFs9wTFGZg3JbrVriFbNfCug5tDeC")
    assert r.status_code == 400 and "TRON" in r.json()["detail"]
    assert (await w(network="ERC-20", address="0x" + "a" * 40)).status_code == 400  # not a real wallet
    assert (await w(network="ERC-20", address="0xdAC17F958D2ee523a2206206994597C13D831ec7")).status_code == 400  # token contract
    assert (await w(network="ERC-20", address=GOOD[:-1] + "D")).status_code == 400  # checksum typo
    # M-Pesa only pays the registered number
    r = await w(network="MPESA", address="0799 999 999")
    assert r.status_code == 403 and "registered" in r.json()["detail"]
    assert (await w(network="MPESA", address="0712 345 678")).status_code == 201
    # one open request at a time
    assert (await w(network="ERC-20", address=GOOD)).status_code == 409


async def test_free_trial_three_ads_then_subscribe(client, admin):
    r = await client.post("/auth/register", json={"email": "trial@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cids = [await _quick_campaign(client, admin, name=f"Trial {i}") for i in range(4)]

    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is True and feed["remaining_quota"] == 3 and feed["package"] is None

    for cid in cids[:3]:
        it = await client.post("/interactions", json={"campaign_id": cid}, headers=h)
        assert it.status_code in (200, 201), it.text
        await asyncio.sleep(1.1)
        done = await client.post(f"/interactions/{it.json()['id']}/submit", json={"rating": 5, "answer": "A phone"}, headers=h)
        assert done.json()["status"] == "verified", done.json()

    bal = (await client.get("/rewards/balances", headers=h)).json()
    assert Decimal(bal["available"]) == Decimal("1.20")  # earned onto the balance
    # the 4th is refused, and the balance cannot be withdrawn without a package
    assert (await client.post("/interactions", json={"campaign_id": cids[3]}, headers=h)).status_code == 403
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is False and feed["remaining_quota"] == 0
    w = await client.post("/payments/withdrawals", json={"amount": "1", "network": "ERC-20", "address": GOOD}, headers=h)
    assert w.status_code == 403
