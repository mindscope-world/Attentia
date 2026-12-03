import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, computed_field
import asyncio
import re

from sqlalchemy import select

from app.core import cache
from app.core.config import settings
from app.modules.payments import service
from app.modules.payments.chain import ADDRESS_PATTERNS, EXPLORERS
from app.modules.payments.fx import get_rate
from app.modules.payments.models import AppSetting, Deposit, DepositStatus, Network, Withdrawal, WithdrawalStatus
from app.modules.users.deps import AdminUser, CurrentUser, DbSession

router = APIRouter(prefix="/payments", tags=["payments"])

MPESA_KEYS = ("mpesa_phone", "mpesa_account_name")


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
    received_amount: Decimal | None
    tx_hash: str | None
    payer_phone: str | None
    confirmations: int
    required_confirmations: int
    status: DepositStatus
    expires_at: datetime
    confirmed_at: datetime | None
    created_at: datetime

    @computed_field
    @property
    def explorer_url(self) -> str | None:
        return (EXPLORERS[self.network] or "").format(self.tx_hash) if self.tx_hash and EXPLORERS[self.network] else None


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
    account_name: str = Field(min_length=2, max_length=80, description="Name shown to the sender, e.g. Attentia Ltd")


class MpesaCodeIn(BaseModel):
    # Both optional: "I've paid" alone is enough to flag the deposit for an admin; details just speed up checking.
    code: str | None = Field(default=None, max_length=10, description="M-Pesa transaction code, e.g. SGH7K2L9QX")
    phone: str | None = Field(default=None, max_length=20, description="Safaricom number the payment was sent from")


class MpesaConfirmIn(BaseModel):
    amount_kes: Decimal = Field(gt=0)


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
    return await _run(
        session, lambda s: service.create_deposit(s, user_id=user.id, package_id=body.package_id, network=body.network)
    )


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
