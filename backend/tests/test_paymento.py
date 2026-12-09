import hashlib
import hmac
import json
from decimal import Decimal

import pytest

from app.core.config import settings
from app.modules.payments import paymento


@pytest.fixture(autouse=True)
def _paymento(monkeypatch):
    monkeypatch.setattr(settings, "paymento_api_key", "key")
    monkeypatch.setattr(settings, "paymento_secret_key", "s3cret")
    calls = {"verify": 0, "settlement": {}}

    async def fake_post(path, payload):
        if path == "/v1/payment/request":
            assert payload["fiatCurrency"] == "USD" and payload["orderId"]
            return {"success": True, "message": "", "body": "tok" + payload["orderId"][:8]}
        calls["verify"] += 1
        return {"success": True, "body": {"orderStatus": 8, "orderId": calls["order_id"], "settlement": calls["settlement"]}}

    monkeypatch.setattr(paymento, "_post", fake_post)
    return calls


def _sign(raw: bytes) -> dict:
    return {"X-HMAC-SHA256-Signature": hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest().upper(), "Content-Type": "application/json"}


async def _start(client, email):
    r = await client.post("/auth/register", json={"email": email, "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    starter = next(p for p in (await client.get("/packages")).json() if p["code"] == "starter")
    d = (await client.post("/payments/deposits", json={"package_id": starter["id"], "network": "CRYPTO"}, headers=h)).json()
    return h, d


async def _hook(client, d, status, token=None):
    raw = json.dumps({"Token": token or d["payment_url"].split("token=")[1], "PaymentId": "1", "OrderId": d["id"], "OrderStatus": status}).encode()
    return await client.post("/payments/paymento/webhook", content=raw, headers=_sign(raw))


async def test_crypto_deposit_credited_by_signed_webhook(client, _paymento):
    h, d = await _start(client, "cr@example.com")
    assert d["network"] == "CRYPTO" and d["asset"] == "USDT" and d["status"] == "awaiting_payment"
    assert d["payment_url"].startswith(settings.paymento_gateway_url + "?token=")
    _paymento["order_id"] = d["id"]
    _paymento["settlement"] = {"expectedCryptoAmount": "20", "receivedCryptoAmount": "20", "transactions": [{"txHash": "0xabc123abc123"}]}

    # bad signature is refused, nothing changes
    bad = await client.post("/payments/paymento/webhook", content=b"{}", headers={"X-HMAC-SHA256-Signature": "00"})
    assert bad.status_code == 401

    assert (await _hook(client, d, 3)).status_code == 200
    assert (await client.get(f"/payments/deposits/{d['id']}", headers=h)).json()["status"] == "pending"

    assert (await _hook(client, d, 7)).status_code == 200
    got = (await client.get(f"/payments/deposits/{d['id']}", headers=h)).json()
    assert got["status"] == "confirmed" and got["tx_hash"] == "0xabc123abc123" and got["payment_url"] is None

    # a retry must not double-credit or call verify again
    assert (await _hook(client, d, 7)).status_code == 200
    assert _paymento["verify"] == 1
    sub = (await client.get("/packages/subscription", headers=h)).json()
    assert sub["status"] == "active"


async def test_short_payment_is_underpaid(client, _paymento):
    h, d = await _start(client, "short@example.com")
    _paymento["order_id"] = d["id"]
    _paymento["settlement"] = {"expectedCryptoAmount": "20", "receivedCryptoAmount": "10"}
    assert (await _hook(client, d, 7)).status_code == 200
    got = (await client.get(f"/payments/deposits/{d['id']}", headers=h)).json()
    assert got["status"] == "underpaid" and Decimal(got["received_amount"]) < Decimal(got["expected_amount"])


async def test_crypto_disabled_without_keys(client, monkeypatch):
    monkeypatch.setattr(settings, "paymento_api_key", "")
    r = await client.post("/auth/register", json={"email": "off@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    starter = next(p for p in (await client.get("/packages")).json() if p["code"] == "starter")
    assert (await client.post("/payments/deposits", json={"package_id": starter["id"], "network": "CRYPTO"}, headers=h)).status_code == 503


async def test_unpaid_deposit_can_be_cancelled_to_switch_method(client):
    h, d = await _start(client, "sw@example.com")
    r = await client.post(f"/payments/deposits/{d['id']}/cancel", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert (await client.post(f"/payments/deposits/{d['id']}/cancel", headers=h)).status_code == 409
    starter = next(p for p in (await client.get("/packages")).json() if p["code"] == "starter")
    again = await client.post("/payments/deposits", json={"package_id": starter["id"], "network": "MPESA"}, headers=h)
    assert again.status_code == 201


async def test_platform_fees_set_by_admin(client, admin, _paymento):
    r = await client.put("/payments/admin/fees", json={"deposit_fee_pct": "2", "withdrawal_fee_pct": "3"}, headers=admin)
    assert r.status_code == 200 and Decimal(r.json()["deposit_fee_pct"]) == 2 and Decimal(r.json()["withdrawal_fee_pct"]) == 3
    assert (await client.put("/payments/admin/fees", json={"deposit_fee_pct": "99"}, headers=admin)).status_code == 422

    u = await client.post("/auth/register", json={"email": "fee@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {u.json()['access_token']}"}
    assert (await client.put("/payments/admin/fees", json={"deposit_fee_pct": "0"}, headers=h)).status_code == 403
    assert Decimal((await client.get("/payments/fees", headers=h)).json()["deposit_fee_pct"]) == 2

    starter = next(p for p in (await client.get("/packages")).json() if p["code"] == "starter")
    d = (await client.post("/payments/deposits", json={"package_id": starter["id"], "network": "MPESA"}, headers=h)).json()
    price = Decimal(starter["price"])
    assert Decimal(d["fee_amount"]) == (price * Decimal("0.02")).quantize(Decimal("0.01"))
    assert Decimal(d["expected_amount"]) == price + Decimal(d["fee_amount"])

    # Clearing the withdrawal fee falls back to the package fee
    r = await client.put("/payments/admin/fees", json={"deposit_fee_pct": "0"}, headers=admin)
    assert r.json()["withdrawal_fee_pct"] is None
