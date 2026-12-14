from email_validator import EmailNotValidError

from app.core import email_check
from app.core.config import settings

def _body(email):
    return {"email": email, "password": "Passw0rd!x"}  # conftest supplies a unique phone


async def test_disposable_domain_rejected(client):
    for addr in ("bob@mailinator.com", "bob@sub.yopmail.com"):
        r = await client.post("/auth/register", json=_body(addr))
        assert r.status_code == 422, r.text
        assert "isposable" in r.json()["detail"]


async def test_domain_without_mail_server_rejected(client, monkeypatch):
    """The DNS lookup itself is email_validator's; stub it so the test needs no network."""
    seen = {}

    def fake_validate(addr, check_deliverability):
        seen["dns"] = check_deliverability
        raise EmailNotValidError("The domain name nowhere.invalid does not accept email.")

    monkeypatch.setattr(settings, "email_check_deliverability", True)
    monkeypatch.setattr(email_check, "validate_email", fake_validate)
    r = await client.post("/auth/register", json=_body("someone@nowhere.example"))
    assert r.status_code == 422, r.text
    assert seen["dns"] is True


async def test_extra_blocked_domain_from_config(client, monkeypatch):
    monkeypatch.setattr(settings, "disposable_email_domains", "badmail.example")
    r = await client.post("/auth/register", json=_body("a@badmail.example"))
    assert r.status_code == 422


def test_real_domain_passes_domain_logic():
    assert not email_check._is_disposable("gmail.com")
    assert email_check._is_disposable("x.mailinator.com")
