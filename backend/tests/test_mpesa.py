import uuid

import pytest
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SyncSessionLocal
from app.modules.payments import fx
from app.modules.payments.service import scan_pending
from app.modules.rewards.models import EntryType, LedgerAccount
from app.modules.rewards.service import post
from app.modules.users.models import User


@pytest.fixture(autouse=True)
def _fixed_rate(monkeypatch):
    """Tests must not depend on the live FX feed."""
    monkeypatch.setattr(fx, "_cached", fx.Rate(settings.kes_per_usd, "fallback", None))
    monkeypatch.setattr(fx, "_next_fetch", float("inf"))


async def test_admin_sets_deposit_number(client, admin):
    r = await client.put("/payments/admin/mpesa-settings", json={"phone": "0722 111 222", "account_name": "Rewardly Test"}, headers=admin)
    assert r.status_code == 200 and r.json()["phone"] == "0722 111 222"
    bad = await client.put("/payments/admin/mpesa-settings", json={"phone": "12345", "account_name": "X Y"}, headers=admin)
    assert bad.status_code == 422
    u = await client.post("/auth/register", json={"email": "num@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {u.json()['access_token']}"}
    info = (await client.get("/payments/mpesa-info", headers=h)).json()
    assert info["phone"] == "0722 111 222" and info["account_name"] == "Rewardly Test"
    # a non-admin can't change it
    assert (await client.put("/payments/admin/mpesa-settings", json={"phone": "0700 000 000", "account_name": "Hax Hax"}, headers=h)).status_code == 403
    await client.put("/payments/admin/mpesa-settings", json={"phone": settings.mpesa_phone, "account_name": settings.mpesa_account_name}, headers=admin)


async def test_mpesa_deposit_needs_admin_confirmation(client, admin):
    r = await client.post("/auth/register", json={"email": "mp@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    info = (await client.get("/payments/mpesa-info", headers=h)).json()
    assert info["phone"] == settings.mpesa_phone and Decimal(info["kes_per_usd"]) == settings.kes_per_usd

    starter = next(p for p in (await client.get("/packages")).json() if p["code"] == "starter")
    d = (await client.post("/payments/deposits", json={"package_id": starter["id"], "network": "MPESA"}, headers=h)).json()
    assert d["address"].startswith("RWD-") and d["explorer_url"] is None

    # bad / valid code
    assert (await client.post(f"/payments/deposits/{d['id']}/mpesa-code", json={"code": "bad-code!!", "phone": "0712345678"}, headers=h)).status_code == 400
    r = await client.post(f"/payments/deposits/{d['id']}/mpesa-code", json={"code": "sgh7k2l9qx", "phone": "bad"}, headers=h)
    assert r.status_code == 400
    r = await client.post(f"/payments/deposits/{d['id']}/mpesa-code", json={"code": "sgh7k2l9qx", "phone": "0712 345 678"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["tx_hash"] == "SGH7K2L9QX"
    assert r.json()["payer_phone"] == "254712345678"

    # the background scanner must never credit a manual deposit
    with SyncSessionLocal() as s:
        scan_pending(s)
        s.commit()
    assert (await client.get(f"/payments/deposits/{d['id']}", headers=h)).json()["status"] == "pending"
    assert (await client.get("/packages/subscription", headers=h)).json() is None

    # participants cannot confirm; admins can
    body = {"amount_kes": str(Decimal(starter["price"]) * settings.kes_per_usd)}
    assert (await client.post(f"/payments/admin/deposits/{d['id']}/mpesa-confirm", json=body, headers=h)).status_code == 403
    r = await client.post(f"/payments/admin/deposits/{d['id']}/mpesa-confirm", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert (await client.get("/packages/subscription", headers=h)).json() is not None


async def test_mpesa_withdrawal_goes_to_admin(client, admin, demo):
    with SyncSessionLocal() as s:
        uid = s.scalar(select(User.id).where(User.username == "demo"))
        post(s, user_id=uid, entry_type=EntryType.adjustment, reference_type="test", reference_id=uuid.uuid4(),
             legs=[(LedgerAccount.rewards, Decimal("100"))])
        s.commit()
    from conftest import make_withdrawable
    make_withdrawable("demo")

    bad = await client.post("/payments/withdrawals", json={"amount": "40", "network": "MPESA", "address": "12345"}, headers=demo)
    assert bad.status_code == 400 and "Safaricom" in bad.json()["detail"]

    r = await client.post("/payments/withdrawals", json={"amount": "40", "network": "MPESA", "address": "0712 345 678"}, headers=demo)
    assert r.status_code == 201, r.text
    w = r.json()
    assert w["status"] == "requested" and w["address"] == "254712345678"

    pending = (await client.get("/payments/admin/withdrawals?status_=requested", headers=admin)).json()
    assert any(x["id"] == w["id"] for x in pending)
    r = await client.post(f"/payments/admin/withdrawals/{w['id']}/approve", json={"tx_hash": "SGH7K2L9QX"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "completed"
