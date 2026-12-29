import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.packages.models import Package, Subscription, SubscriptionStatus
from app.modules.packages.service import activate_subscription
from app.modules.payments.fx import get_rate
from app.modules.payments.addresses import validate_payout
from app.modules.payments.chain import ADDRESS_PATTERNS, address_provider, chain_monitor, normalise_mpesa_phone
from app.modules.payments.models import (
    NETWORK_ASSET,
    AppSetting,
    Deposit,
    DepositStatus,
    Network,
    Withdrawal,
    WithdrawalStatus,
)
from app.modules.rewards.models import EntryType, LedgerAccount
from app.modules.rewards.service import lock_user, post, q2, sync_balances
from app.modules.users.models import KycStatus, User
from app.modules.verification.models import Interaction, InteractionStatus


class PaymentError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- platform fees

from dataclasses import dataclass

DEPOSIT_FEE_KEY = "deposit_fee_pct"
WITHDRAWAL_FEE_KEY = "withdrawal_fee_pct"


def get_fee(session: Session, key: str, package: Package | None = None) -> Decimal | None:
    """Admin-set platform fee as a fraction (0.02 = 2%). Per-tier value takes
    precedence; falls back to the AppSetting override, then None."""
    if package is not None:
        if key == DEPOSIT_FEE_KEY:
            return package.deposit_fee_pct
        if key == WITHDRAWAL_FEE_KEY:
            return package.withdrawal_fee_pct
    row = session.get(AppSetting, key)
    return Decimal(row.value) if row is not None and row.value != "" else None


# ---------------------------------------------------------------- earnings (admin-set)

REWARD_PER_AD_KEY = "reward_per_ad"  # USD a participant earns per verified ad; unset = the campaign's own rate
REFERRAL_COMMISSION_KEY = "referral_commission_pct"  # fraction of an invitee's package price paid to their referrer


def get_reward_per_ad(session: Session, package: Package | None = None) -> Decimal | None:
    """USD a participant earns per verified ad. Per-tier value takes precedence;
    unset = the campaign's own rate."""
    if package is not None:
        return package.reward_per_ad
    row = session.get(AppSetting, REWARD_PER_AD_KEY)
    return Decimal(row.value) if row is not None and row.value != "" else None


def get_commission(session: Session) -> Decimal:
    row = session.get(AppSetting, REFERRAL_COMMISSION_KEY)
    return Decimal(row.value) if row is not None and row.value != "" else Decimal(0)


# ---------------------------------------------------------------- withdrawal requirements

RULE_KEYS = {
    "min_invites": ("rule_min_invites", "referral_min_invites"),
    "min_depositors": ("rule_min_depositors", "referral_min_depositors"),
    "min_ads": ("rule_min_ads", "withdraw_min_ads"),
}


@dataclass
class Rules:
    min_invites: int
    min_depositors: int
    min_ads: int


def get_rules(session: Session, package: Package | None = None) -> Rules:
    """What a user must have done before withdrawing.

    min_invites, min_depositors and min_ads come from the active package
    (per tier), falling back to the config defaults. The admin-editable
    AppSetting overrides remain as a global fallback.
    """
    min_ads = settings.withdraw_min_ads
    row = session.get(AppSetting, RULE_KEYS["min_ads"][0])
    if row is not None and row.value.isdigit():
        min_ads = int(row.value)
    if package is not None:
        min_ads = package.min_ads

    if package is not None:
        min_invites = package.referral_min_invites
        min_depositors = package.referral_min_depositors
    else:
        min_invites = settings.referral_min_invites
        min_depositors = settings.referral_min_depositors

    return Rules(min_invites=min_invites, min_depositors=min_depositors, min_ads=min_ads)


def referral_invitees(session: Session, user_id: uuid.UUID) -> list[tuple[str, datetime, bool]]:
    """(username, joined, has a confirmed deposit) for each active account that signed up with this user's code."""
    deposited = (
        select(Deposit.id)
        .where(Deposit.user_id == User.id, Deposit.status == DepositStatus.confirmed)
        .exists()
    )
    rows = session.execute(
        select(User.username, User.created_at, deposited)
        .where(User.referred_by_id == user_id, User.is_active.is_(True))
        .order_by(User.created_at)
    ).all()
    return [(r[0], r[1], bool(r[2])) for r in rows]


def referral_network(session: Session, user_id: uuid.UUID) -> list[dict]:
    """Everyone in this user's referral tree (up to 3 levels): level, package, tasks verified today, deposited."""
    from app.modules.campaigns.service import utc_today

    members: list[dict] = []
    parents = [user_id]
    for level in (1, 2, 3):
        rows = session.scalars(
            select(User).where(User.referred_by_id.in_(parents), User.is_active.is_(True)).order_by(User.created_at)
        ).all()
        if not rows:
            break
        for u in rows:
            sub = session.scalar(
                select(Subscription)
                .where(Subscription.user_id == u.id, Subscription.status == SubscriptionStatus.active, Subscription.expires_at > datetime.now(UTC))
                .order_by(Subscription.activated_at.desc())
                .limit(1)
            )
            tasks_today = int(
                session.scalar(
                    select(func.count(Interaction.id)).where(
                        Interaction.user_id == u.id,
                        Interaction.day == utc_today(),
                        Interaction.status == InteractionStatus.verified,
                    )
                )
                or 0
            )
            deposited = session.scalar(select(Deposit.id).where(Deposit.user_id == u.id, Deposit.status == DepositStatus.confirmed).limit(1)) is not None
            members.append(
                dict(name=u.username[:2] + "***", level=level, joined=u.created_at, tier=sub.package.name if sub else None,
                     tasks_today=tasks_today, deposited=deposited)
            )
        parents = [u.id for u in rows]
    return members


# ---------------------------------------------------------------- deposits


def create_deposit(session: Session, *, user_id: uuid.UUID, package_id: uuid.UUID, network: Network) -> Deposit:
    user = session.get(User, user_id)
    if user is None or not user.phone:
        raise PaymentError("Add your phone number in Settings before making a deposit", 403)
    package = session.get(Package, package_id)
    if package is None or not package.is_active:
        raise PaymentError("Package not available", 404)

    fee = q2(Decimal(package.price) * (get_fee(session, DEPOSIT_FEE_KEY, package) or Decimal(0)))
    sub = Subscription(user_id=user_id, package_id=package.id, status=SubscriptionStatus.pending_payment)
    session.add(sub)
    session.flush()

    # Serialise index allocation so every deposit gets a unique address.
    session.execute(select(func.pg_advisory_xact_lock(4201)))
    index = (session.scalar(select(func.max(Deposit.derivation_index))) or 0) + 1
    deposit = Deposit(
        user_id=user_id,
        subscription_id=sub.id,
        network=network,
        asset=NETWORK_ASSET[network],
        address=address_provider.address_for(network, index),
        derivation_index=index,
        expected_amount=package.price + fee,
        fee_amount=fee,
        required_confirmations=1 if network in (Network.mpesa, Network.crypto) else settings.deposit_required_confirmations,
        expires_at=datetime.now(UTC) + timedelta(minutes=settings.deposit_expiry_minutes),
    )
    session.add(deposit)
    session.flush()
    return deposit


def simulate_payment(session: Session, deposit: Deposit, amount: Decimal, tx_hash: str | None) -> Deposit:
    if deposit.status != DepositStatus.awaiting_payment:
        raise PaymentError(f"Deposit is {deposit.status}", 409)
    deposit.tx_hash = tx_hash or uuid.uuid4().hex + uuid.uuid4().hex
    deposit.received_amount = amount
    deposit.status = DepositStatus.pending
    session.flush()
    return deposit


def submit_mpesa_code(session: Session, deposit: Deposit, code: str | None, phone: str | None) -> Deposit:
    """Participant says they have paid (optionally with the M-Pesa code / sender number).
    This only flags the deposit for admin review: nothing is credited until an admin confirms."""
    if deposit.network != Network.mpesa:
        raise PaymentError("Not an M-Pesa deposit")
    if deposit.status not in (DepositStatus.awaiting_payment, DepositStatus.pending):
        raise PaymentError(f"Deposit is {deposit.status}", 409)
    code = (code or "").strip().upper()
    phone = (phone or "").strip()
    if code:
        if not re.fullmatch(r"[A-Z0-9]{10}", code):
            raise PaymentError("The M-Pesa transaction code is 10 characters, e.g. SGH7K2L9QX")
        taken = session.scalar(select(Deposit.id).where(Deposit.tx_hash == code, Deposit.id != deposit.id))
        if taken is not None:
            raise PaymentError("That M-Pesa code has already been used", 409)
        deposit.tx_hash = code
    if phone:
        if not re.match(ADDRESS_PATTERNS[Network.mpesa], phone.replace(" ", "")):
            raise PaymentError("Enter the Safaricom number you paid from, e.g. 0712 345 678")
        deposit.payer_phone = normalise_mpesa_phone(phone)
    elif deposit.payer_phone is None:
        owner = session.get(User, deposit.user_id)
        deposit.payer_phone = owner.phone if owner else None  # the registered number, so the admin can match it
    deposit.status = DepositStatus.pending
    session.flush()
    return deposit


def confirm_mpesa_deposit(session: Session, deposit: Deposit, *, amount_kes: Decimal) -> Deposit:
    """Admin verified the KES really arrived: convert to USD and credit/activate the package."""
    if deposit.network != Network.mpesa:
        raise PaymentError("Not an M-Pesa deposit")
    if deposit.status not in (DepositStatus.awaiting_payment, DepositStatus.pending):
        raise PaymentError(f"Deposit is {deposit.status}", 409)
    deposit.received_amount = q2(amount_kes / get_rate().kes_per_usd)
    deposit.confirmations = deposit.required_confirmations
    _finalise(session, deposit)
    session.flush()
    return deposit


def reject_mpesa_deposit(session: Session, deposit: Deposit) -> Deposit:
    if deposit.network != Network.mpesa:
        raise PaymentError("Not an M-Pesa deposit")
    if deposit.status not in (DepositStatus.awaiting_payment, DepositStatus.pending):
        raise PaymentError(f"Deposit is {deposit.status}", 409)
    return fail_deposit(session, deposit)


def cancel_unpaid_deposit(session: Session, deposit: Deposit) -> Deposit:
    if deposit.status != DepositStatus.awaiting_payment:
        raise PaymentError("This deposit can no longer be cancelled", 409)
    return fail_deposit(session, deposit)


def fail_deposit(session: Session, deposit: Deposit) -> Deposit:
    deposit.status = DepositStatus.failed
    if deposit.subscription_id:
        sub = session.get(Subscription, deposit.subscription_id)
        if sub and sub.status == SubscriptionStatus.pending_payment:
            sub.status = SubscriptionStatus.cancelled
    session.flush()
    return deposit


def mark_paymento_seen(session: Session, deposit: Deposit) -> Deposit:
    """Webhook: funds are on-chain but not final yet."""
    if deposit.status == DepositStatus.awaiting_payment:
        deposit.status = DepositStatus.pending
        session.flush()
    return deposit


def confirm_paymento_deposit(
    session: Session, deposit: Deposit, *, received_ratio: Decimal, tx_hash: str
) -> Deposit:
    """Webhook, after a successful Paymento verify. `received_ratio` is crypto received / crypto
    expected, capped at 1: a full payment credits exactly the package price, a short one is booked
    as underpaid for support (existing `_finalise` rules)."""
    if deposit.network != Network.crypto:
        raise PaymentError("Not a crypto deposit")
    if deposit.status not in (DepositStatus.awaiting_payment, DepositStatus.pending):
        raise PaymentError(f"Deposit is {deposit.status}", 409)
    ratio = min(max(received_ratio, Decimal(0)), Decimal(1))
    deposit.received_amount = Decimal(deposit.expected_amount) if ratio >= 1 else q2(Decimal(deposit.expected_amount) * ratio)
    deposit.tx_hash = tx_hash
    deposit.confirmations = deposit.required_confirmations
    _finalise(session, deposit)
    session.flush()
    return deposit


def apply_observation(session: Session, deposit: Deposit) -> Deposit:
    """Advance one pending deposit using the chain monitor; confirm when final."""
    obs = chain_monitor.observe(deposit)
    if obs is None:
        return deposit
    deposit.tx_hash = obs.tx_hash
    deposit.received_amount = obs.amount
    deposit.confirmations = obs.confirmations
    if deposit.status == DepositStatus.awaiting_payment:
        deposit.status = DepositStatus.pending
    if deposit.confirmations >= deposit.required_confirmations:
        _finalise(session, deposit)
    session.flush()
    return deposit


def _finalise(session: Session, deposit: Deposit) -> None:
    lock_user(session, deposit.user_id)
    received = Decimal(deposit.received_amount)
    expected = Decimal(deposit.expected_amount)
    fee = Decimal(deposit.fee_amount or 0)
    post(
        session,
        user_id=deposit.user_id,
        entry_type=EntryType.deposit,
        reference_type="deposit",
        reference_id=deposit.id,
        legs=[(LedgerAccount.deposits, received)],
        description=f"{deposit.asset} {deposit.network.value} deposit {deposit.tx_hash}",
    )
    deposit.confirmed_at = datetime.now(UTC)
    if received + Decimal("0.000001") < expected:
        # Funds stay in the deposits account for support to resolve.
        deposit.status = DepositStatus.underpaid
        return

    deposit.status = DepositStatus.confirmed
    sub = session.get(Subscription, deposit.subscription_id) if deposit.subscription_id else None
    if sub is not None:
        post(
            session,
            user_id=deposit.user_id,
            entry_type=EntryType.package_purchase,
            reference_type="subscription",
            reference_id=sub.id,
            legs=[
                (LedgerAccount.deposits, -expected),
                (LedgerAccount.packages, expected - fee),
                *([(LedgerAccount.fees, fee)] if fee else []),
            ],
            description="Participation package activation",
        )
        activate_subscription(session, sub)
        _pay_referral_commission(session, deposit, expected - fee)


def _pay_referral_commission(session: Session, deposit: Deposit, base: Decimal) -> None:
    """Credit the referrer's separate referral balance with the percentage set on
    the depositor's package tier (falling back to the global app setting, then 0)."""
    user = session.get(User, deposit.user_id)
    if user is None or user.referred_by_id is None:
        return
    sub = session.get(Subscription, deposit.subscription_id) if deposit.subscription_id else None
    pkg = sub.package if sub else None
    pct = pkg.referral_commission_pct if pkg is not None else get_commission(session)
    if pct <= 0:
        return
    amount = q2(base * pct)
    if amount <= 0:
        return
    post(
        session,
        user_id=user.referred_by_id,
        entry_type=EntryType.referral_commission,
        reference_type="deposit",
        reference_id=deposit.id,
        legs=[(LedgerAccount.referral, amount)],
        description=f"Referral commission: {user.username[:2]}*** activated a package",
    )


def scan_pending(session: Session) -> int:
    rows = session.scalars(
        select(Deposit)
        .where(
            Deposit.status.in_([DepositStatus.awaiting_payment, DepositStatus.pending]),
            Deposit.network.notin_([Network.mpesa, Network.crypto]),  # confirmed by an admin / the Paymento webhook
        )
        .with_for_update(skip_locked=True)
    ).all()
    for d in rows:
        apply_observation(session, d)
    return len(rows)


def expire_stale(session: Session) -> int:
    now = datetime.now(UTC)
    rows = session.scalars(
        select(Deposit).where(Deposit.status == DepositStatus.awaiting_payment, Deposit.expires_at <= now)
    ).all()
    for d in rows:
        d.status = DepositStatus.expired
        if d.subscription_id:
            sub = session.get(Subscription, d.subscription_id)
            if sub and sub.status == SubscriptionStatus.pending_payment:
                sub.status = SubscriptionStatus.cancelled
    session.flush()
    return len(rows)


# ---------------------------------------------------------------- withdrawals


def withdrawal_blockers(session: Session, user: User) -> list[str]:
    """Everything currently stopping this user from withdrawing, in plain words (empty = allowed)."""
    from app.modules.verification.service import daily_quota

    rules = get_rules(session, sub.package if sub else None)
    out: list[str] = []
    invitees = referral_invitees(session, user.id)
    invited, depositors = len(invitees), sum(1 for i in invitees if i[2])
    if invited < rules.min_invites:
        out.append(f"Invite {rules.min_invites} friends with your referral code ({invited}/{rules.min_invites} have joined).")
    if depositors < rules.min_depositors:
        out.append(f"At least {rules.min_depositors} of your invited friends must make a deposit ({depositors}/{rules.min_depositors} have).")
    if not user.phone:
        out.append("Add your phone number in Settings.")
    if user.kyc_status != KycStatus.verified:
        out.append("Identity verification is required before withdrawing.")
    sub, _, _ = daily_quota(session, user.id)
    if sub is None:
        out.append("An active participation package is required. Subscribe to a package first.")
    else:
        done = int(
            session.scalar(
                select(func.count(Interaction.id)).where(
                    Interaction.user_id == user.id,
                    Interaction.status == InteractionStatus.verified,
                    Interaction.trial.is_(False),
                    Interaction.verified_at >= sub.activated_at,
                )
            )
            or 0
        )
        if done < rules.min_ads:
            out.append(f"Watch {rules.min_ads - done} more ad(s) with your package to unlock withdrawals ({done}/{rules.min_ads} done).")
    if not user.is_active:
        out.append("Your account is suspended.")
    return out


def request_withdrawal(
    session: Session, *, user: User, amount: Decimal, network: Network, address: str
) -> Withdrawal:
    if network == Network.crypto:
        raise PaymentError("Choose a payout network")
    lock_user(session, user.id)
    blockers = withdrawal_blockers(session, user)
    if blockers:
        raise PaymentError(blockers[0], 403)

    # The destination must be real and must belong to this user.
    address = address.strip()
    if network == Network.mpesa:
        if not re.match(ADDRESS_PATTERNS[network], address.replace(" ", "")):
            raise PaymentError("Enter a valid Safaricom number, e.g. 0712 345 678")
        address = normalise_mpesa_phone(address)
        if address != user.phone:
            raise PaymentError("M-Pesa withdrawals are only paid to the phone number registered on your account", 403)
    else:
        try:
            address = validate_payout(network, address)
        except ValueError as e:
            raise PaymentError(str(e))

    from app.modules.verification.service import daily_quota

    sub, _, _ = daily_quota(session, user.id)
    pkg = sub.package
    amount = q2(amount)
    available = sync_balances(session, user.id)[LedgerAccount.rewards]
    if available <= 0:
        raise PaymentError("Your available balance is $0.00, there is nothing to withdraw", 400)
    if amount < pkg.min_withdrawal:
        raise PaymentError(f"Minimum withdrawal for {pkg.name} is ${pkg.min_withdrawal}")
    if amount > available:
        raise PaymentError(f"Insufficient available balance (${available})")
    if session.scalar(select(Withdrawal.id).where(Withdrawal.user_id == user.id, Withdrawal.status == WithdrawalStatus.requested)):
        raise PaymentError("You already have a withdrawal waiting for review. Wait until it is processed.", 409)

    fee = q2(amount * (get_fee(session, WITHDRAWAL_FEE_KEY, pkg) or Decimal(pkg.withdrawal_fee_pct)))
    w = Withdrawal(
        user_id=user.id,
        network=network,
        asset=NETWORK_ASSET[network],
        address=address,
        amount=amount,
        fee=fee,
        net_amount=amount - fee,
    )
    session.add(w)
    session.flush()
    post(
        session,
        user_id=user.id,
        entry_type=EntryType.withdrawal_request,
        reference_type="withdrawal",
        reference_id=w.id,
        legs=[(LedgerAccount.rewards, -amount), (LedgerAccount.pending_withdrawal, amount)],
        description=f"Withdrawal request to {network.value} {address}",
    )
    return w


def complete_withdrawal(session: Session, w: Withdrawal, *, reviewer_id: uuid.UUID, tx_hash: str) -> Withdrawal:
    if w.status != WithdrawalStatus.requested:
        raise PaymentError(f"Withdrawal is {w.status}", 409)
    lock_user(session, w.user_id)
    post(
        session,
        user_id=w.user_id,
        entry_type=EntryType.withdrawal_complete,
        reference_type="withdrawal",
        reference_id=w.id,
        legs=[
            (LedgerAccount.pending_withdrawal, -Decimal(w.amount)),
            (LedgerAccount.withdrawn, Decimal(w.net_amount)),
            (LedgerAccount.fees, Decimal(w.fee)),
        ],
        description=f"Payout {tx_hash}",
    )
    w.status = WithdrawalStatus.completed
    w.tx_hash = tx_hash
    w.reviewed_by = reviewer_id
    w.reviewed_at = datetime.now(UTC)
    session.flush()
    return w


def reject_withdrawal(session: Session, w: Withdrawal, *, reviewer_id: uuid.UUID, reason: str) -> Withdrawal:
    if w.status != WithdrawalStatus.requested:
        raise PaymentError(f"Withdrawal is {w.status}", 409)
    lock_user(session, w.user_id)
    post(
        session,
        user_id=w.user_id,
        entry_type=EntryType.withdrawal_reversal,
        reference_type="withdrawal",
        reference_id=w.id,
        legs=[(LedgerAccount.pending_withdrawal, -Decimal(w.amount)), (LedgerAccount.rewards, Decimal(w.amount))],
        description=f"Withdrawal rejected: {reason}",
    )
    w.status = WithdrawalStatus.rejected
    w.rejection_reason = reason
    w.reviewed_by = reviewer_id
    w.reviewed_at = datetime.now(UTC)
    session.flush()
    return w
