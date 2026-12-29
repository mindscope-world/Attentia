import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, computed_field
import asyncio
import json
import logging
import re

from sqlalchemy import func, select

from app.core import cache
from app.core.config import settings
from app.modules.payments import paymento, service
from app.modules.payments.chain import ADDRESS_PATTERNS, EXPLORERS
from app.modules.payments.fx import get_rate
from app.modules.payments.models import AppSetting, Deposit, DepositStatus, Network, Withdrawal, WithdrawalStatus
from app.modules.rewards.models import EntryType, LedgerAccount, LedgerEntry
from app.modules.rewards.service import post, q2
from app.modules.users.deps import AdminUser, CurrentUser, DbSession
from app.modules.users.models import User
from app.modules.verification.service import DAILY_QUOTA_KEY

log = logging.getLogger(__name__)
router = APIRouter(prefix="/payments", tags=["payments"])

MPESA_KEYS = ("mpesa_phone", "mpesa_account_name")
FEE_KEYS = (service.DEPOSIT_FEE_KEY, service.WITHDRAWAL_FEE_KEY)


class DepositIn(BaseModel):
    package_id: uuid.UUID
    network: Network


class SimulateIn(BaseModel):
    amount: Decimal = Field(gt=0)
    tx_hash: str | None = Field(default=None, max_length=128)


class DepositOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    network: Network
    asset: str
    address: str
    expected_amount: Decimal
    fee_amount: Decimal
    received_amount: Decimal | None
    tx_hash: str | None
    payer_phone: str | None
    confirmations: int
    required_confirmations: int
    status: DepositStatus
    expires_at: datetime
    confirmed_at: datetime | None
    created_at: datetime

    payment_token: str | None = Field(default=None, exclude=True)

    @computed_field
    @property
    def explorer_url(self) -> str | None:
        return (EXPLORERS[self.network] or "").format(self.tx_hash) if self.tx_hash and EXPLORERS[self.network] else None

    @computed_field
    @property
    def payment_url(self) -> str | None:
        """Paymento hosted checkout for crypto deposits that are still payable."""
        if self.network != Network.crypto or not self.payment_token or self.status != DepositStatus.awaiting_payment:
            return None
        return paymento.gateway_url(self.payment_token)


class WithdrawalIn(BaseModel):
    amount: Decimal = Field(gt=0)
    network: Network
    address: str = Field(max_length=128)


class WithdrawalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    network: Network
    asset: str
    address: str
    amount: Decimal
    fee: Decimal
    net_amount: Decimal
    status: WithdrawalStatus
    tx_hash: str | None
    rejection_reason: str | None
    created_at: datetime
    reviewed_at: datetime | None

    @computed_field
    @property
    def explorer_url(self) -> str | None:
        return (EXPLORERS[self.network] or "").format(self.tx_hash) if self.tx_hash and EXPLORERS[self.network] else None


class MpesaInfoOut(BaseModel):
    phone: str
    account_name: str
    kes_per_usd: Decimal
    rate_source: str = "fallback"  # "live" or "fallback" (configured rate when the live feed is unreachable)
    rate_as_of: datetime | None = None


class MpesaSettingsIn(BaseModel):
    phone: str = Field(min_length=9, max_length=20, description="Safaricom number deposits are sent to")
    account_name: str = Field(min_length=2, max_length=80, description="Name shown to the sender, e.g. Rewardly Ltd")


class MpesaCodeIn(BaseModel):
    # Both optional: "I've paid" alone is enough to flag the deposit for an admin; details just speed up checking.
    code: str | None = Field(default=None, max_length=10, description="M-Pesa transaction code, e.g. SGH7K2L9QX")
    phone: str | None = Field(default=None, max_length=20, description="Safaricom number the payment was sent from")


class MpesaConfirmIn(BaseModel):
    amount_kes: Decimal = Field(gt=0)


class FeesOut(BaseModel):
    deposit_fee_pct: Decimal  # % added to a package price when depositing
    withdrawal_fee_pct: Decimal | None  # % taken from withdrawals; null = each package's own fee applies


class FeesIn(BaseModel):
    deposit_fee_pct: Decimal = Field(ge=0, le=50)
    withdrawal_fee_pct: Decimal | None = Field(default=None, ge=0, le=50)


class DailyQuotaOut(BaseModel):
    daily_quota: int = Field(description="Free videos a non-subscribed user can watch after the trial")


class DailyQuotaIn(BaseModel):
    daily_quota: int = Field(ge=0, le=1000, description="Free videos a non-subscribed user can watch after the trial")


class ApproveIn(BaseModel):
    tx_hash: str = Field(min_length=8, max_length=128)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


def _raise(e: service.PaymentError):
    raise HTTPException(e.code, str(e))


async def _run(session, fn):
    try:
        result = await session.run_sync(fn)
    except service.PaymentError as e:
        await session.rollback()
        _raise(e)
    await session.commit()
    await cache.invalidate("analytics:*")
    return result


# ---------------------------------------------------------------- deposits


@router.post("/deposits", response_model=DepositOut, status_code=status.HTTP_201_CREATED)
async def create_deposit(body: DepositIn, user: CurrentUser, session: DbSession):
    if body.network == Network.crypto and not settings.paymento_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Crypto payments are not available right now")
    deposit = await _run(
        session, lambda s: service.create_deposit(s, user_id=user.id, package_id=body.package_id, network=body.network)
    )
    if body.network == Network.crypto:
        try:
            deposit.payment_token = await paymento.create_payment(deposit)
        except service.PaymentError as e:
            await session.run_sync(lambda s: service.fail_deposit(s, deposit))
            await session.commit()
            _raise(e)
        await session.commit()
    return deposit


@router.post("/paymento/webhook", include_in_schema=False)
async def paymento_webhook(request: Request, session: DbSession):
    """Paymento IPN. Signed with HMAC-SHA256 over the raw body; answer 2xx only once handled."""
    raw = await request.body()
    if not paymento.valid_signature(raw, request.headers.get("X-HMAC-SHA256-Signature")):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bad signature")
    try:
        payload = json.loads(raw)
        token, order_status = str(payload["Token"]), int(payload["OrderStatus"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed payload")

    d = await session.scalar(select(Deposit).where(Deposit.payment_token == token).with_for_update())
    if d is None or d.network != Network.crypto:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown payment")
    if d.status not in (DepositStatus.awaiting_payment, DepositStatus.pending):
        return {"ok": True}  # already settled / expired: nothing to do

    if order_status == paymento.PAID:
        body = await paymento.verify(token)  # the only place Verify is called
        settlement = body.get("settlement") or {}
        if body.get("orderStatus") != paymento.APPROVE or body.get("orderId") != str(d.id):
            log.error("Paymento verify mismatch for deposit %s: %s", d.id, body.get("orderStatus"))
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Verification failed")
        ratio = paymento.received_ratio(settlement)
        tx = paymento.tx_hash(settlement, f"paymento:{payload.get('PaymentId', d.id)}")
        await _run(session, lambda s: service.confirm_paymento_deposit(s, s.merge(d), received_ratio=ratio, tx_hash=tx))
    elif order_status in (paymento.PARTIAL_PAID, paymento.WAITING_TO_CONFIRM):
        await _run(session, lambda s: service.mark_paymento_seen(s, s.merge(d)))
    return {"ok": True}


async def _mpesa_info(session) -> MpesaInfoOut:
    rows = {r.key: r.value for r in await session.scalars(select(AppSetting).where(AppSetting.key.in_(MPESA_KEYS)))}
    rate = await asyncio.to_thread(get_rate)
    return MpesaInfoOut(
        phone=rows.get("mpesa_phone", settings.mpesa_phone),
        account_name=rows.get("mpesa_account_name", settings.mpesa_account_name),
        kes_per_usd=rate.kes_per_usd,
        rate_source=rate.source,
        rate_as_of=rate.as_of,
    )


@router.get("/mpesa-info", response_model=MpesaInfoOut)
async def mpesa_info(_: CurrentUser, session: DbSession):
    """Where to send M-Pesa money, and the live KES/USD rate used to convert."""
    return await _mpesa_info(session)


@router.get("/admin/mpesa-settings", response_model=MpesaInfoOut)
async def get_mpesa_settings(_: AdminUser, session: DbSession):
    return await _mpesa_info(session)


@router.put("/admin/mpesa-settings", response_model=MpesaInfoOut)
async def set_mpesa_settings(body: MpesaSettingsIn, _: AdminUser, session: DbSession):
    """The number participants send M-Pesa deposits to (applies to every deposit page from now on)."""
    phone = body.phone.strip()
    if not re.match(ADDRESS_PATTERNS[Network.mpesa], phone.replace(" ", "")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid Safaricom number, e.g. 0712 345 678")
    for key, value in (("mpesa_phone", phone), ("mpesa_account_name", body.account_name.strip())):
        row = await session.get(AppSetting, key)
        if row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    await session.commit()
    return await _mpesa_info(session)


async def _fees(session) -> FeesOut:
    rows = {r.key: r.value for r in await session.scalars(select(AppSetting).where(AppSetting.key.in_(FEE_KEYS)))}

    def pct(key):
        return (Decimal(rows[key]) * 100).normalize() if rows.get(key, "") != "" else None

    return FeesOut(deposit_fee_pct=pct(service.DEPOSIT_FEE_KEY) or Decimal(0), withdrawal_fee_pct=pct(service.WITHDRAWAL_FEE_KEY))


@router.get("/fees", response_model=FeesOut)
async def platform_fees(_: CurrentUser, session: DbSession):
    """Platform fees participants are charged (shown before they deposit or withdraw)."""
    return await _fees(session)


@router.get("/admin/fees", response_model=FeesOut)
async def get_platform_fees(_: AdminUser, session: DbSession):
    return await _fees(session)


@router.put("/admin/fees", response_model=FeesOut)
async def set_platform_fees(body: FeesIn, _: AdminUser, session: DbSession):
    """Set the platform fee on deposits and withdrawals. They apply to deposits/withdrawals created from now on."""
    values = {
        service.DEPOSIT_FEE_KEY: str(body.deposit_fee_pct / 100),
        service.WITHDRAWAL_FEE_KEY: None if body.withdrawal_fee_pct is None else str(body.withdrawal_fee_pct / 100),
    }
    for key, value in values.items():
        row = await session.get(AppSetting, key)
        if value is None:
            if row is not None:
                await session.delete(row)
        elif row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    await session.commit()
    return await _fees(session)


@router.get("/deposits", response_model=list[DepositOut])
async def my_deposits(user: CurrentUser, session: DbSession):
    return list(
        await session.scalars(select(Deposit).where(Deposit.user_id == user.id).order_by(Deposit.created_at.desc()))
    )


@router.get("/deposits/{deposit_id}", response_model=DepositOut)
async def get_deposit(deposit_id: uuid.UUID, user: CurrentUser, session: DbSession):
    d = await session.get(Deposit, deposit_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Deposit not found")
    return d


@router.post("/deposits/{deposit_id}/mpesa-code", response_model=DepositOut)
async def submit_mpesa_code(deposit_id: uuid.UUID, body: MpesaCodeIn, user: CurrentUser, session: DbSession):
    """The participant reports the M-Pesa code of the payment they made; an admin then verifies it."""
    d = await session.get(Deposit, deposit_id, with_for_update=True)
    if d is None or d.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Deposit not found")
    return await _run(session, lambda s: service.submit_mpesa_code(s, d, body.code, body.phone))


@router.post("/deposits/{deposit_id}/cancel", response_model=DepositOut)
async def cancel_deposit(deposit_id: uuid.UUID, user: CurrentUser, session: DbSession):
    """Abandon an unpaid deposit, e.g. to pick another payment method. Once a payment has been
    reported or detected it is with us / the gateway and can no longer be cancelled."""
    d = await session.get(Deposit, deposit_id, with_for_update=True)
    if d is None or d.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Deposit not found")
    return await _run(session, lambda s: service.cancel_unpaid_deposit(s, d))


@router.post("/deposits/{deposit_id}/simulate", response_model=DepositOut)
async def simulate_deposit(deposit_id: uuid.UUID, body: SimulateIn, user: CurrentUser, session: DbSession):
    """Development only: pretend a transfer to the deposit address was broadcast."""
    if not settings.is_dev:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    d = await session.get(Deposit, deposit_id, with_for_update=True)
    if d is None or d.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Deposit not found")
    return await _run(session, lambda s: service.simulate_payment(s, d, body.amount, body.tx_hash))


# ---------------------------------------------------------------- withdrawals


@router.post("/withdrawals", response_model=WithdrawalOut, status_code=status.HTTP_201_CREATED)
async def request_withdrawal(body: WithdrawalIn, user: CurrentUser, session: DbSession):
    return await _run(
        session,
        lambda s: service.request_withdrawal(
            s, user=s.merge(user), amount=body.amount, network=body.network, address=body.address
        ),
    )


class EligibilityOut(BaseModel):
    allowed: bool
    reasons: list[str]
    ads_required: int
    invites_required: int = 0
    depositors_required: int = 0


@router.get("/withdrawal-eligibility", response_model=EligibilityOut)
async def withdrawal_eligibility(user: CurrentUser, session: DbSession):
    """Why this user can or cannot withdraw right now (shown on the withdraw page)."""
    from app.modules.packages.models import Subscription, SubscriptionStatus

    now = datetime.now(UTC)
    sub = await session.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user.id,
            Subscription.status == SubscriptionStatus.active,
            Subscription.expires_at > now,
        )
        .order_by(Subscription.activated_at.desc())
        .limit(1)
    )
    pkg = sub.package if sub else None

    def _blockers_and_rules(s):
        rules = service.get_rules(s, pkg)
        return service.withdrawal_blockers(s, s.merge(user)), rules

    reasons, rules = await session.run_sync(_blockers_and_rules)
    return EligibilityOut(
        allowed=not reasons,
        reasons=reasons,
        ads_required=rules.min_ads,
        invites_required=rules.min_invites,
        depositors_required=rules.min_depositors,
    )


class RulesModel(BaseModel):
    min_invites: int = Field(ge=0, le=100, description="Friends that must have signed up with the user's referral code")
    min_depositors: int = Field(ge=0, le=100, description="Of those, how many must have made a confirmed deposit")
    min_ads: int = Field(ge=0, le=1000, description="Ads to watch with an active package before withdrawing")


@router.get("/admin/withdrawal-rules", response_model=RulesModel)
async def get_withdrawal_rules(_: AdminUser, session: DbSession):
    r = await session.run_sync(service.get_rules)
    return RulesModel(min_invites=r.min_invites, min_depositors=r.min_depositors, min_ads=r.min_ads)


@router.put("/admin/withdrawal-rules", response_model=RulesModel)
async def set_withdrawal_rules(body: RulesModel, _: AdminUser, session: DbSession):
    """Requirements every user must meet before withdrawing (0 switches a requirement off)."""
    if body.min_depositors > body.min_invites:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Depositors required cannot exceed invites required")
    for field, (key, _default) in service.RULE_KEYS.items():
        row = await session.get(AppSetting, key)
        value = str(getattr(body, field))
        if row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    await session.commit()
    return body


class EarningsModel(BaseModel):
    reward_per_ad: Decimal | None = Field(default=None, gt=0, le=1000, description="USD per verified ad; empty = each campaign's own rate")
    referral_commission_pct: Decimal = Field(ge=0, le=100, description="% of an invitee's package price credited to their referrer")


async def _earnings(session) -> EarningsModel:
    rows = {r.key: r.value for r in await session.scalars(select(AppSetting).where(AppSetting.key.in_([service.REWARD_PER_AD_KEY, service.REFERRAL_COMMISSION_KEY])))}
    per_ad = rows.get(service.REWARD_PER_AD_KEY, "")
    pct = rows.get(service.REFERRAL_COMMISSION_KEY, "")
    return EarningsModel(
        reward_per_ad=Decimal(per_ad) if per_ad != "" else None,
        referral_commission_pct=(Decimal(pct) * 100).normalize() if pct != "" else Decimal(0),
    )


@router.get("/admin/earnings", response_model=EarningsModel)
async def get_earnings(_: AdminUser, session: DbSession):
    return await _earnings(session)


@router.put("/admin/earnings", response_model=EarningsModel)
async def set_earnings(body: EarningsModel, _: AdminUser, session: DbSession):
    """What a participant earns per ad and the commission paid to referrers. Applies from now on."""
    values = {
        service.REWARD_PER_AD_KEY: None if body.reward_per_ad is None else str(body.reward_per_ad),
        service.REFERRAL_COMMISSION_KEY: str(body.referral_commission_pct / 100),
    }
    for key, value in values.items():
        row = await session.get(AppSetting, key)
        if value is None:
            if row is not None:
                await session.delete(row)
        elif row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    await session.commit()
    return await _earnings(session)


async def _daily_quota(session) -> DailyQuotaOut:
    row = await session.get(AppSetting, DAILY_QUOTA_KEY)
    value = row.value if row is not None else ""
    return DailyQuotaOut(daily_quota=int(value) if value.isdigit() else 0)


@router.get("/admin/daily-quota", response_model=DailyQuotaOut)
async def get_daily_quota(_: AdminUser, session: DbSession):
    """Free videos a non-subscribed user can watch after the trial is exhausted."""
    return await _daily_quota(session)


@router.put("/admin/daily-quota", response_model=DailyQuotaOut)
async def set_daily_quota(body: DailyQuotaIn, _: AdminUser, session: DbSession):
    """Set the free-video quota for non-subscribed users. Applies from now on."""
    value = str(body.daily_quota)
    row = await session.get(AppSetting, DAILY_QUOTA_KEY)
    if row is None:
        session.add(AppSetting(key=DAILY_QUOTA_KEY, value=value))
    else:
        row.value = value
    await session.commit()
    return await _daily_quota(session)


class ReferralBalanceOut(BaseModel):
    user_id: uuid.UUID
    username: str
    email: str
    balance: Decimal
    medium: str | None  # how the user paid when they deposited: MPESA / CRYPTO / ERC-20
    destination: str | None  # where to send it: their phone for M-Pesa, their wallet for crypto
    kes_equivalent: Decimal | None


class ReferralPayoutIn(BaseModel):
    user_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    reference: str | None = Field(default=None, max_length=100, description="M-Pesa code or transaction hash of the payment you sent")


@router.get("/admin/referral-balances", response_model=list[ReferralBalanceOut])
async def referral_balances(_: AdminUser, session: DbSession):
    """Users holding a referral balance, with the payment medium they used on deposit so it can be paid back the same way."""
    rows = (
        await session.execute(
            select(LedgerEntry.user_id, func.sum(LedgerEntry.amount))
            .where(LedgerEntry.account == LedgerAccount.referral)
            .group_by(LedgerEntry.user_id)
            .having(func.sum(LedgerEntry.amount) > 0)
        )
    ).all()
    rate = await asyncio.to_thread(get_rate) if rows else None
    out = []
    for uid, total in rows:
        user = await session.get(User, uid)
        last = await session.scalar(
            select(Deposit).where(Deposit.user_id == uid, Deposit.status == DepositStatus.confirmed).order_by(Deposit.created_at.desc()).limit(1)
        )
        medium = last.network.value if last else None
        destination = None
        if medium == "MPESA":
            destination = user.phone
        elif medium is not None:
            w = await session.scalar(
                select(Withdrawal).where(Withdrawal.user_id == uid, Withdrawal.network != Network.mpesa).order_by(Withdrawal.created_at.desc()).limit(1)
            )
            destination = w.address if w else None
        balance = q2(Decimal(total))
        out.append(
            ReferralBalanceOut(
                user_id=uid, username=user.username.split("~")[0], email=user.email, balance=balance, medium=medium,
                destination=destination,
                kes_equivalent=(q2(balance * rate.kes_per_usd) if rate and medium == "MPESA" else None),
            )
        )
    return sorted(out, key=lambda r: r.balance, reverse=True)


@router.post("/admin/referral-payouts", response_model=ReferralBalanceOut | None)
async def pay_referral_balance(body: ReferralPayoutIn, admin: AdminUser, session: DbSession):
    """Record that you paid (part of) a user's referral balance to them yourself, by the medium they deposited with."""
    def _post(s):
        from app.modules.rewards.service import lock_user, sync_balances

        lock_user(s, body.user_id)
        have = sync_balances(s, body.user_id)[LedgerAccount.referral.value]
        if body.amount > have:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Referral balance is only ${have}")
        post(
            s, user_id=body.user_id, entry_type=EntryType.referral_payout, reference_type="admin_payout",
            reference_id=uuid.uuid4(), legs=[(LedgerAccount.referral, -body.amount)],
            description=f"Referral balance paid out by admin{' · ' + body.reference if body.reference else ''}",
        )
        s.commit()

    await session.run_sync(_post)
    for r in await referral_balances(admin, session):
        if r.user_id == body.user_id:
            return r
    return None


@router.get("/withdrawals", response_model=list[WithdrawalOut])
async def my_withdrawals(user: CurrentUser, session: DbSession):
    return list(
        await session.scalars(
            select(Withdrawal).where(Withdrawal.user_id == user.id).order_by(Withdrawal.created_at.desc())
        )
    )


@router.get("/admin/withdrawals", response_model=list[WithdrawalOut])
async def all_withdrawals(_: AdminUser, session: DbSession, status_: WithdrawalStatus | None = None):
    q = select(Withdrawal).order_by(Withdrawal.created_at.desc()).limit(500)
    if status_:
        q = q.where(Withdrawal.status == status_)
    return list(await session.scalars(q))


async def _get_withdrawal(session, wid: uuid.UUID) -> Withdrawal:
    w = await session.get(Withdrawal, wid, with_for_update=True)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Withdrawal not found")
    return w


@router.post("/admin/withdrawals/{withdrawal_id}/approve", response_model=WithdrawalOut)
async def approve_withdrawal(withdrawal_id: uuid.UUID, body: ApproveIn, admin: AdminUser, session: DbSession):
    w = await _get_withdrawal(session, withdrawal_id)
    return await _run(session, lambda s: service.complete_withdrawal(s, w, reviewer_id=admin.id, tx_hash=body.tx_hash))


@router.post("/admin/withdrawals/{withdrawal_id}/reject", response_model=WithdrawalOut)
async def reject_withdrawal(withdrawal_id: uuid.UUID, body: RejectIn, admin: AdminUser, session: DbSession):
    w = await _get_withdrawal(session, withdrawal_id)
    return await _run(session, lambda s: service.reject_withdrawal(s, w, reviewer_id=admin.id, reason=body.reason))


# ---------------------------------------------------------------- admin: M-Pesa deposits


async def _get_deposit(session, did: uuid.UUID) -> Deposit:
    d = await session.get(Deposit, did, with_for_update=True)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Deposit not found")
    return d


@router.post("/admin/deposits/{deposit_id}/mpesa-confirm", response_model=DepositOut)
async def confirm_mpesa_deposit(deposit_id: uuid.UUID, body: MpesaConfirmIn, _: AdminUser, session: DbSession):
    d = await _get_deposit(session, deposit_id)
    return await _run(session, lambda s: service.confirm_mpesa_deposit(s, d, amount_kes=body.amount_kes))


@router.post("/admin/deposits/{deposit_id}/mpesa-reject", response_model=DepositOut)
async def reject_mpesa_deposit(deposit_id: uuid.UUID, _: AdminUser, session: DbSession):
    d = await _get_deposit(session, deposit_id)
    return await _run(session, lambda s: service.reject_mpesa_deposit(s, d))
