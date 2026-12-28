import jwt
import pytest

from app.core import security
from app.core.config import settings
from app.modules.users import service

EMAIL = "newuser@example.com"
PW = "Passw0rd!x"


@pytest.fixture(autouse=True)
def verification_on(monkeypatch):
    monkeypatch.setattr(settings, "require_email_verification", True)
    # Pretend SMTP is configured so the verification-email flow below stays
    # exercised; the no-SMTP auto-verify path is tested separately.
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    async def fake(to, subject, text, html=None):
        sent.append({"to": to, "subject": subject, "text": text})
        return True

    monkeypatch.setattr(service, "send_email", fake)
    return sent


def _token_from(outbox_item) -> str:
    link = next(w for w in outbox_item["text"].split() if "?verify=" in w)
    return link.split("?verify=", 1)[1]


async def _register(client, email=EMAIL):
    return await client.post("/auth/register", json={"email": email, "password": PW})


async def test_register_sends_link_and_issues_no_token(client, outbox):
    r = await _register(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["verification_required"] is True and "access_token" not in body
    assert len(outbox) == 1 and outbox[0]["to"] == EMAIL


async def test_unverified_cannot_login(client, outbox):
    await _register(client)
    r = await client.post("/auth/login", json={"identifier": EMAIL, "password": PW})
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "email_not_verified"
    # wrong password must not reveal the account exists/unverified
    r = await client.post("/auth/login", json={"identifier": EMAIL, "password": "wrong-password"})
    assert r.status_code == 401


async def test_link_verifies_and_signs_in_once(client, outbox):
    await _register(client)
    token = _token_from(outbox[0])
    r = await client.post("/auth/verify-email", json={"token": token})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email_verified"] is True and r.json()["access_token"]
    # now a normal login works
    r = await client.post("/auth/login", json={"identifier": EMAIL, "password": PW})
    assert r.status_code == 200
    # the link is single-use
    r = await client.post("/auth/verify-email", json={"token": token})
    assert r.status_code == 400


async def test_bad_tokens_rejected(client, outbox):
    await _register(client)
    assert (await client.post("/auth/verify-email", json={"token": "x" * 40})).status_code == 400
    # a login token is not a verification token
    login_token = security.create_access_token("00000000-0000-0000-0000-000000000000", "participant")
    assert (await client.post("/auth/verify-email", json={"token": login_token})).status_code == 400
    # expired
    expired = jwt.encode(
        {**jwt.decode(_token_from(outbox[0]), settings.jwt_secret, algorithms=[settings.jwt_algorithm]), "exp": 1},
        settings.jwt_secret, algorithm=settings.jwt_algorithm)
    assert (await client.post("/auth/verify-email", json={"token": expired})).status_code == 400


async def test_resend_is_generic_and_rate_limited(client, outbox):
    await _register(client)
    outbox.clear()
    ok = {"email": EMAIL}
    r1 = await client.post("/auth/resend-verification", json=ok)
    r2 = await client.post("/auth/resend-verification", json=ok)  # inside the cooldown
    unknown = await client.post("/auth/resend-verification", json={"email": "ghost@example.com"})
    assert r1.status_code == r2.status_code == unknown.status_code == 202
    assert r1.json() == unknown.json()
    assert len(outbox) == 1


async def test_seeded_accounts_are_verified(client):
    r = await client.post("/auth/login", json={"identifier": "demo", "password": "demo-password"})
    assert r.status_code == 200


async def test_register_auto_verifies_and_issues_token_when_smtp_unavailable(client, monkeypatch):
    """With verification on but no SMTP host, the link can't be delivered, so
    the account is auto-verified and a token is issued on signup."""
    monkeypatch.setattr(settings, "smtp_host", "")
    r = await _register(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert "access_token" in body and body["user"]["email_verified"] is True
    # The new user can log in straight away — no confirmation link needed.
    r = await client.post("/auth/login", json={"identifier": EMAIL, "password": PW})
    assert r.status_code == 200, r.text
