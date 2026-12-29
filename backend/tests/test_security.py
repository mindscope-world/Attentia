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

    # a package alone is not enough: ads must be watched with it (referrals already met here)
    make_withdrawable("demo", ads=0)
    r = await w(network="ERC-20", address=GOOD)
    assert r.status_code == 403 and "more ad" in r.json()["detail"]
    make_withdrawable("demo", invites=0, depositors=0)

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


async def _only(client, admin, keep):
    """Pause every other campaign (the seeded demo ads have their own answers) so the daily list is predictable."""
    for c in (await client.get("/campaigns", headers=admin)).json():
        if c["id"] not in keep and c["status"] == "active":
            await client.post(f"/campaigns/{c['id']}/status", json={"status": "paused"}, headers=admin)


async def test_free_trial_three_ads_then_subscribe(client, admin):
    r = await client.post("/auth/register", json={"email": "trial@example.com", "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    cids = [await _quick_campaign(client, admin, name=f"Trial {i}") for i in range(4)]
    await _only(client, admin, cids)

    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is True and feed["remaining_quota"] == 3 and feed["package"] is None
    shown = [i["id"] for i in feed["items"]]
    assert len(shown) == 3
    fourth = next(c for c in cids if c not in shown)

    for cid in shown:
        it = await client.post("/interactions", json={"campaign_id": cid}, headers=h)
        assert it.status_code in (200, 201), it.text
        await asyncio.sleep(1.1)
        done = await client.post(f"/interactions/{it.json()['id']}/submit", json={"rating": 5, "answer": "A phone"}, headers=h)
        assert done.json()["status"] == "verified", done.json()

    bal = (await client.get("/rewards/balances", headers=h)).json()
    assert Decimal(bal["available"]) == Decimal("1.20")  # earned onto the balance
    # the 4th is refused, and the balance cannot be withdrawn without a package
    assert (await client.post("/interactions", json={"campaign_id": fourth}, headers=h)).status_code == 403
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is False and feed["remaining_quota"] == 0
    w = await client.post("/payments/withdrawals", json={"amount": "1", "network": "ERC-20", "address": GOOD}, headers=h)
    assert w.status_code == 403


async def test_referral_gate_and_admin_rules(client, admin, demo):
    from conftest import add_referrals
    from app.core.db import SyncSessionLocal
    from app.modules.users.models import User
    from sqlalchemy import select

    await _fund("demo")
    make_withdrawable("demo", invites=0, depositors=0)  # ads only
    body = {"amount": "40", "network": "MPESA", "address": "0712 345 678"}

    r = await client.post("/payments/withdrawals", json=body, headers=demo)
    assert r.status_code == 403 and "Invite 3 friends" in r.json()["detail"]
    e = (await client.get("/payments/withdrawal-eligibility", headers=demo)).json()
    assert e["invites_required"] == 3 and e["depositors_required"] == 2

    with SyncSessionLocal() as s:
        uid = s.scalar(select(User.id).where(User.username == "demo"))
        add_referrals(s, uid, invites=3, depositors=1)  # 3 invited but only 1 deposited
        s.commit()
    r = await client.post("/payments/withdrawals", json=body, headers=demo)
    assert r.status_code == 403 and "must make a deposit" in r.json()["detail"]
    prog = (await client.get("/users/me/referrals", headers=demo)).json()
    assert prog["invited"] == 3 and prog["depositors"] == 1 and all(i["name"].endswith("***") for i in prog["members"])

    with SyncSessionLocal() as s:
        add_referrals(s, uid, invites=0, depositors=0)
        from app.modules.users.models import User as U
        # one more depositing friend
        add_referrals(s, uid, invites=1, depositors=1)
        s.commit()
    assert (await client.post("/payments/withdrawals", json=body, headers=demo)).status_code == 201

    # only admins edit the rules; they are validated and take effect immediately
    assert (await client.put("/payments/admin/withdrawal-rules", json={"min_invites": 5, "min_depositors": 3, "min_ads": 3}, headers=demo)).status_code == 403
    assert (await client.put("/payments/admin/withdrawal-rules", json={"min_invites": 1, "min_depositors": 2, "min_ads": 3}, headers=admin)).status_code == 422
    ok = await client.put("/payments/admin/withdrawal-rules", json={"min_invites": 10, "min_depositors": 4, "min_ads": 3}, headers=admin)
    assert ok.status_code == 200 and (await client.get("/payments/admin/withdrawal-rules", headers=admin)).json()["min_invites"] == 10
    e = (await client.get("/payments/withdrawal-eligibility", headers=demo)).json()
    assert e["allowed"] is False and any("Invite 10" in x for x in e["reasons"])


async def test_signup_with_referral_code(client):
    a = await client.post("/auth/register", json={"email": "ref-a@example.com", "password": "longpassword"})
    code = a.json()["user"]["referral_code"]
    assert code and len(code) == 10
    assert (await client.post("/auth/register", json={"email": "ref-b@example.com", "password": "longpassword", "referral_code": "NOPE123456"})).status_code == 422
    b = await client.post("/auth/register", json={"email": "ref-b@example.com", "password": "longpassword", "referral_code": code.lower()})
    assert b.status_code == 201
    h = {"Authorization": f"Bearer {a.json()['access_token']}"}
    prog = (await client.get("/users/me/referrals", headers=h)).json()
    assert prog["invited"] == 1 and prog["depositors"] == 0 and prog["code"] == code


async def test_demo_account_is_limited_to_three_ads(client, admin, demo_trial):
    cids = [await _quick_campaign(client, admin, name=f"Demo {i}") for i in range(5)]
    await _only(client, admin, cids)
    feed = (await client.get("/campaigns/feed", headers=demo_trial)).json()
    assert feed["trial"] is True and feed["daily_quota"] == 3 and feed["package"] is None

    # the list itself holds exactly three ads, the same ones on every refresh
    shown = [i["id"] for i in feed["items"]]
    assert len(shown) == 3 and shown == [i["id"] for i in (await client.get("/campaigns/feed", headers=demo_trial)).json()["items"]]
    others = [c for c in cids if c not in shown]

    # opening several at once cannot be used to watch more than three, and ads outside the list are refused
    assert [(await client.post("/interactions", json={"campaign_id": c}, headers=demo_trial)).status_code for c in shown] == [201, 201, 201]
    assert (await client.post("/interactions", json={"campaign_id": others[0]}, headers=demo_trial)).status_code == 403

    # and after three are completed nothing more can be started
    ids = [i["id"] for i in (await client.get("/interactions", headers=demo_trial)).json() if i["status"] == "started"]
    await asyncio.sleep(1.1)
    for iid in ids:
        assert (await client.post(f"/interactions/{iid}/submit", json={"rating": 5, "answer": "A phone"}, headers=demo_trial)).json()["status"] == "verified"
    assert (await client.post("/interactions", json={"campaign_id": others[0]}, headers=demo_trial)).status_code == 403


async def test_free_videos_appear_without_tier(client, admin):
    """Non-subscribed users get free_ads (max across tiers) once the trial is exhausted,
    regardless of whether they have picked a package tier."""
    # register a brand-new user with no package
    r = await client.post("/auth/register", json={"email": "freetier@example.com", "password": "longpassword123"})
    assert r.status_code == 201
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # admin sets free_ads=3 on starter and free_ads=5 on pro
    pkgs = (await client.get("/packages", headers=admin)).json()
    by_code = {p["code"]: p for p in pkgs}
    await client.patch(f"/packages/{by_code['starter']['id']}", json={"free_ads": 3}, headers=admin)
    await client.patch(f"/packages/{by_code['pro']['id']}", json={"free_ads": 5}, headers=admin)

    # six live campaigns
    cids = [await _quick_campaign(client, admin, name=f"Free {i}") for i in range(6)]
    await _only(client, admin, cids)

    # trial: 3 free ads (settings.trial_ads), regardless of free_ads
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is True and feed["daily_quota"] == 3 and feed["package"] is None

    # exhaust the trial: start + submit all three
    shown = [i["id"] for i in feed["items"]]
    assert len(shown) == 3
    for cid in shown:
        it = (await client.post("/interactions", json={"campaign_id": cid}, headers=h)).json()
        assert it["status"] == "started", it
        await asyncio.sleep(1.1)
        assert (await client.post(f"/interactions/{it['id']}/submit", json={"rating": 5, "answer": "A phone"}, headers=h)).json()["status"] == "verified"

    # trial exhausted: free_ads (max across tiers = 5) applies, no package needed
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is False and feed["daily_quota"] == 5 and feed["package"] is None

    # the free ads that can still be started appear in today's list; start them all
    pending = [i["id"] for i in feed["items"] if not i["completed_today"]]
    assert 1 <= len(pending) <= 5
    for cid in pending:
        assert (await client.post("/interactions", json={"campaign_id": cid}, headers=h)).status_code == 201


async def test_admin_can_change_free_video_quota(client, admin):
    """The admin-set daily_quota overrides per-tier free_ads for non-subscribed users."""
    # register a brand-new user with no package
    r = await client.post("/auth/register", json={"email": "quota@example.com", "password": "longpassword123"})
    assert r.status_code == 201
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # starter=3, pro=5 → default post-trial quota is the max tier free_ads = 5
    pkgs = (await client.get("/packages", headers=admin)).json()
    by_code = {p["code"]: p for p in pkgs}
    await client.patch(f"/packages/{by_code['starter']['id']}", json={"free_ads": 3}, headers=admin)
    await client.patch(f"/packages/{by_code['pro']['id']}", json={"free_ads": 5}, headers=admin)

    cids = [await _quick_campaign(client, admin, name=f"Quota {i}") for i in range(3)]
    await _only(client, admin, cids)

    # exhaust the 3-ad trial
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is True and feed["daily_quota"] == 3
    shown = [i["id"] for i in feed["items"]]
    for cid in shown:
        it = (await client.post("/interactions", json={"campaign_id": cid}, headers=h)).json()
        assert it["status"] == "started", it
        await asyncio.sleep(1.1)
        assert (await client.post(f"/interactions/{it['id']}/submit", json={"rating": 5, "answer": "A phone"}, headers=h)).json()["status"] == "verified"

    # post-trial default: max tier free_ads = 5
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["trial"] is False and feed["daily_quota"] == 5 and feed["package"] is None

    # admin raises the free-video quota to 4 → takes effect immediately
    ok = await client.put("/payments/admin/daily-quota", json={"daily_quota": 4}, headers=admin)
    assert ok.status_code == 200 and ok.json()["daily_quota"] == 4
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["daily_quota"] == 4

    # admin can lower it back to 0 (switches free videos off)
    ok = await client.put("/payments/admin/daily-quota", json={"daily_quota": 0}, headers=admin)
    assert ok.status_code == 200 and ok.json()["daily_quota"] == 0
    feed = (await client.get("/campaigns/feed", headers=h)).json()
    assert feed["daily_quota"] == 0


async def test_sandbox_wallets_switch_and_reset_for_test_account_only(client, demo_trial):
    from app.core.config import settings

    # an ordinary account has no sandbox
    assert (await client.get("/users/me/sandbox", headers=demo_trial)).json()["enabled"] is False
    assert (await client.post("/users/me/sandbox/switch", json={"slot": "growth"}, headers=demo_trial)).status_code == 403
    assert (await client.post("/users/me/sandbox/reset", headers=demo_trial)).status_code == 403

    original_env = settings.env
    settings.instant_package_usernames = "demo"
    try:
        r = await client.post("/auth/login", json={"identifier": "demo", "password": "demo-password"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        assert r.json()["user"]["sandbox_slot"] == "trial"

        # switching gives a different wallet with its own package, no payment needed
        g = (await client.post("/users/me/sandbox/switch", json={"slot": "growth"}, headers=h)).json()
        hg = {"Authorization": f"Bearer {g['access_token']}"}
        assert g["user"]["sandbox_slot"] == "growth"
        assert (await client.get("/packages/subscription", headers=hg)).json()["package"]["code"] == "growth"
        p = (await client.post("/users/me/sandbox/switch", json={"slot": "pro"}, headers=h)).json()
        hp = {"Authorization": f"Bearer {p['access_token']}"}
        assert (await client.get("/packages/subscription", headers=hp)).json()["package"]["code"] == "pro"
        assert (await client.get("/packages/subscription", headers=h)).json() is None  # trial wallet untouched

        # a wallet comes back as it was left
        again = (await client.post("/users/me/sandbox/switch", json={"slot": "growth"}, headers=hp)).json()
        assert again["user"]["id"] == g["user"]["id"]
        sb = (await client.get("/users/me/sandbox", headers=hp)).json()
        assert [x["slot"] for x in sb["slots"]][0] == "trial" and sum(x["active"] for x in sb["slots"]) == 1

        # reset retires every wallet and starts on a fresh free trial
        fresh = (await client.post("/users/me/sandbox/reset", headers=hp)).json()
        assert fresh["user"]["sandbox_slot"] == "trial" and fresh["user"]["id"] != r.json()["user"]["id"]
        assert (await client.get("/users/me", headers={"Authorization": f"Bearer {g['access_token']}"})).status_code in (401, 403)
        regrown = (await client.post("/users/me/sandbox/switch", json={"slot": "growth"}, headers={"Authorization": f"Bearer {fresh['access_token']}"})).json()
        assert regrown["user"]["id"] != g["user"]["id"]

        settings.env = "production"
        assert (await client.get("/users/me/sandbox", headers={"Authorization": f"Bearer {regrown['access_token']}"})).json()["enabled"] is False
    finally:
        settings.instant_package_usernames = "test"
        settings.env = original_env


async def test_earnings_settings_referral_commission_and_payout(client, admin, demo):
    from decimal import Decimal

    # admin sets the amount per ad and the referral commission
    r = await client.put("/payments/admin/earnings", json={"reward_per_ad": "0.37", "referral_commission_pct": "10"}, headers=admin)
    assert r.status_code == 200 and Decimal(r.json()["referral_commission_pct"]) == 10
    assert (await client.put("/payments/admin/earnings", json={"reward_per_ad": "0.37", "referral_commission_pct": "10"}, headers=demo)).status_code in (401, 403)

    # the ad reward follows the admin amount
    cid = await _quick_campaign(client, admin, name="Earn")
    feed = (await client.get("/campaigns/feed", headers=demo)).json()
    assert any(Decimal(c["reward"]) == Decimal("0.37") for c in feed["items"])

    # an invitee activating a package credits the referrer's separate referral balance
    ref = (await client.get("/users/me/referrals", headers=demo)).json()["code"]
    reg = await client.post("/auth/register", json={"email": "friend@example.com", "password": "longpassword", "referral_code": ref})
    assert reg.status_code == 201
    friend = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    from app.modules.payments.fx import get_rate

    starter = next(p for p in (await client.get("/packages")).json() if p["code"] == "starter")
    dep = await client.post("/payments/deposits", json={"package_id": starter["id"], "network": "MPESA"}, headers=friend)
    assert dep.status_code == 201
    kes = Decimal(dep.json()["expected_amount"]) * get_rate().kes_per_usd * Decimal("1.02")
    ok = await client.post(f"/payments/admin/deposits/{dep.json()['id']}/mpesa-confirm", json={"amount_kes": str(kes)}, headers=admin)
    assert ok.status_code == 200, ok.text
    bal = (await client.get("/rewards/balances", headers=demo)).json()
    assert Decimal(bal["referral"]) == Decimal("2.50") and Decimal(bal["available"]) == Decimal(bal["accounts"]["rewards"])

    # admin sees it with the medium used on deposit, and pays it out
    rows = (await client.get("/payments/admin/referral-balances", headers=admin)).json()
    row = next(x for x in rows if x["username"] == "demo")
    assert row["medium"] == "MPESA" or row["medium"] is None
    paid = await client.post("/payments/admin/referral-payouts", json={"user_id": row["user_id"], "amount": "1.00", "reference": "QWE123"}, headers=admin)
    assert paid.status_code == 200
    assert Decimal((await client.get("/rewards/balances", headers=demo)).json()["referral"]) == Decimal("1.50")
    over = await client.post("/payments/admin/referral-payouts", json={"user_id": row["user_id"], "amount": "99"}, headers=admin)
    assert over.status_code == 409


async def test_daily_ads_are_limited_random_and_do_not_repeat_within_a_week(client, admin, demo):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.modules.users.models import User
    from app.modules.verification.models import Interaction, InteractionStatus
    from tests.conftest import SyncSessionLocal

    for i in range(6):
        await _quick_campaign(client, admin, name=f"Pool {i}")
    first = (await client.get("/campaigns/feed", headers=demo)).json()
    ids = [i["id"] for i in first["items"]]
    assert first["daily_quota"] == 30 and len(ids) == len(set(ids)) >= 6  # never more than the limit, never twice

    # pretend the user watched one of them 3 days ago: it must not come back today
    seen = ids[0]
    with SyncSessionLocal() as s:
        uid = s.scalar(select(User.id).where(User.username == "demo"))
        today = datetime.now(UTC).date()
        s.add(Interaction(user_id=uid, campaign_id=seen, day=today - timedelta(days=3), started_at=datetime.now(UTC),
                          last_event_at=datetime.now(UTC), required_seconds=1, status=InteractionStatus.verified))
        s.commit()
    after = [i["id"] for i in (await client.get("/campaigns/feed", headers=demo)).json()["items"]]
    assert seen not in after and set(after) == set(ids) - {seen}
    assert (await client.post("/interactions", json={"campaign_id": seen}, headers=demo)).status_code == 403
