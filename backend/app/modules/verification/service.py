"""Attention verification. Rewards are only credited here, after server-side checks.

Playback accounting trusts the server clock, not the client: a progress event may advance
the watched time by at most the wall-clock time elapsed since the previous event (plus a
small tolerance). Seeking forward or replaying an old position earns nothing.
"""

import random
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.assets.models import AssetKind, AssetStatus
from app.modules.campaigns.models import Campaign
from app.modules.campaigns.defaults import AD_MAX_SECONDS, AD_UNLOCK_SECONDS
from app.modules.campaigns.service import budget_remaining, is_live_clause, utc_today
from app.modules.packages.models import Package, Subscription, SubscriptionStatus
from app.modules.payments.models import AppSetting
from app.modules.rewards.service import credit_reward, lock_user, participant_reward
from app.modules.verification.models import Interaction, InteractionStatus

CLOCK_TOLERANCE_S = 1.5
MAX_EVENTS = 2000

# Admin-editable number of free videos a non-subscribed user can watch after the
# trial is exhausted (set on the admin Packages / rules page). Unset falls back to
# the highest free_ads set across any package tier.
DAILY_QUOTA_KEY = "daily_quota"


def _admin_daily_quota(session: Session) -> int | None:
    """The admin-set daily free-video quota, or None when not configured."""
    row = session.get(AppSetting, DAILY_QUOTA_KEY)
    if row is not None and row.value.isdigit():
        return int(row.value)
    return None

EventType = Literal["play", "pause", "progress", "seek", "ended", "hidden", "visible"]


class VerificationError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


@dataclass
class PlaybackEvent:
    type: str
    position: float


def required_seconds(campaign: Campaign) -> float:
    asset = campaign.asset
    if asset is not None and asset.status == AssetStatus.ready and asset.duration_seconds:
        base = asset.duration_seconds
    else:
        base = float(campaign.display_seconds)
    # Platform rule: ads are cut at 30 s and unlock the review at 29 s. Anything that runs for 30 s or
    # more needs exactly 29 s of viewing, whatever the campaign's percentage says; shorter ads need
    # their configured share of the length.
    if base >= AD_MAX_SECONDS:
        return AD_UNLOCK_SECONDS
    return round(base * campaign.min_watch_pct, 2)


def daily_quota(session: Session, user_id: uuid.UUID) -> tuple[Subscription | None, int, int]:
    now = datetime.now(UTC)
    sub = session.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.status == SubscriptionStatus.active,
            Subscription.expires_at > now,
        )
        .order_by(Subscription.activated_at.desc())
        .limit(1)
    )
    used = session.scalar(
        select(func.count(Interaction.id)).where(
            Interaction.user_id == user_id,
            Interaction.day == utc_today(),
            Interaction.status == InteractionStatus.verified,
            Interaction.trial.is_(False),
        )
    )
    if sub is not None:
        # Subscribed user: paid daily quota plus this tier's free ads.
        quota = sub.package.daily_quota + sub.package.free_ads
    else:
        # Free user (no active package): the admin-set daily_quota takes
        # precedence; otherwise the highest free_ads set across any tier, so
        # free videos appear regardless of whether a tier is picked.
        quota = _admin_daily_quota(session)
        if quota is None:
            quota = session.scalar(select(func.max(Package.free_ads))) or 0
    return sub, quota, int(used or 0)


def trial_status(session: Session, user_id: uuid.UUID) -> tuple[bool, int]:
    """(trial still available, trial ads already completed). The trial is a one-off: it ends after
    `settings.trial_ads` verified ads, and never reopens for someone who has had a package."""
    ever_subscribed = session.scalar(
        select(func.count(Subscription.id)).where(Subscription.user_id == user_id, Subscription.activated_at.is_not(None))
    )
    used = int(
        session.scalar(
            select(func.count(Interaction.id)).where(
                Interaction.user_id == user_id,
                Interaction.trial.is_(True),
                Interaction.status == InteractionStatus.verified,
            )
        )
        or 0
    )
    return (not ever_subscribed) and used < settings.trial_ads, used


def daily_selection(session: Session, user_id: uuid.UUID, size: int) -> list[uuid.UUID]:
    """The ads this user may see today: `size` (their daily limit) of them, in a random order that changes every
    day but stays the same across refreshes, and never an ad they already had in the last 7 days."""
    today = utc_today()
    live = set(session.scalars(select(Campaign.id).where(is_live_clause())))
    todays = list(
        session.scalars(
            select(Interaction.campaign_id).where(Interaction.user_id == user_id, Interaction.day == today).order_by(Interaction.created_at)
        )
    )
    recent = set(
        session.scalars(
            select(Interaction.campaign_id).where(
                Interaction.user_id == user_id, Interaction.day >= today - timedelta(days=6), Interaction.day < today
            )
        )
    )
    pool = sorted(c for c in live if c not in recent)
    random.Random(f"{user_id}:{today.isoformat()}").shuffle(pool)
    if size <= 0:
        return []
    chosen = pool[:size]
    # Ads already opened today stay in the list even if the pool changed under them (a new ad went live).
    for c in (c for c in todays if c in live and c not in chosen):
        victim = next((x for x in reversed(chosen) if x not in todays), None)
        if victim is not None:
            chosen.remove(victim)
        chosen.append(c)
    return chosen


def start(
    session: Session, *, user_id: uuid.UUID, campaign_id: uuid.UUID, ip: str | None, ua: str | None
) -> Interaction:
    campaign = session.scalar(select(Campaign).where(Campaign.id == campaign_id, is_live_clause()))
    if campaign is None:
        raise VerificationError("Campaign is not available", 404)

    sub, quota, used = daily_quota(session, user_id)
    trial = False
    if sub is None:
        trial, trial_used = trial_status(session, user_id)
        if trial:
            # One-off free trial: `trial_ads` ads regardless of free_ads.
            quota, used = settings.trial_ads, trial_used
        elif used >= quota:
            # Trial exhausted. With no free_ads on any tier the trial is simply over;
            # otherwise free ads are metered by the same `used` counter.
            if quota == 0:
                # No free ads on any tier: the trial is simply over (403, preserves
                # the existing test expectation).
                raise VerificationError("Your free trial is over. Subscribe to a participation package to keep earning", 403)
            # Free ads are available but the free-ads quota is hit: metered by `used`.
            raise VerificationError("Daily task quota reached", 429)
    elif used >= quota:
        raise VerificationError("Daily task quota reached", 429)

    if campaign_id not in daily_selection(session, user_id, quota):
        raise VerificationError("This ad is not in today's list. Ads change every day and do not repeat within a week", 403)

    today = utc_today()
    existing = session.scalar(
        select(Interaction).where(
            Interaction.user_id == user_id, Interaction.campaign_id == campaign_id, Interaction.day == today
        )
    )
    if existing is not None:
        if existing.status == InteractionStatus.started:
            return existing  # resume the same attempt
        raise VerificationError("You have already completed this task today", 409)

    if trial:
        # Trial ads in progress count too, so several ads cannot be opened at once to watch more than the allowance.
        recent = datetime.now(UTC) - timedelta(minutes=30)
        open_or_done = session.scalar(
            select(func.count(Interaction.id)).where(
                Interaction.user_id == user_id,
                Interaction.trial.is_(True),
                (Interaction.status == InteractionStatus.verified)
                | ((Interaction.status == InteractionStatus.started) & (Interaction.started_at >= recent)),
            )
        )
        if int(open_or_done or 0) >= settings.trial_ads:
            raise VerificationError(f"Free trial: you can watch {settings.trial_ads} ads in total. Finish the ones you opened or subscribe to continue", 403)

    campaign_today = session.scalar(
        select(func.count(Interaction.id)).where(
            Interaction.campaign_id == campaign_id,
            Interaction.day == today,
            Interaction.status == InteractionStatus.verified,
        )
    )
    if campaign_today >= campaign.daily_interaction_limit:
        raise VerificationError("This campaign has reached its daily limit", 429)

    now = datetime.now(UTC)
    interaction = Interaction(
        user_id=user_id,
        campaign_id=campaign_id,
        day=today,
        started_at=now,
        last_event_at=now,
        required_seconds=required_seconds(campaign),
        trial=trial,
        client_ip=ip,
        user_agent=(ua or "")[:400] or None,
        events=[],
    )
    session.add(interaction)
    session.flush()
    return interaction


def _owned_started(session: Session, interaction_id: uuid.UUID, user_id: uuid.UUID) -> Interaction:
    it = session.scalar(
        select(Interaction).where(Interaction.id == interaction_id).with_for_update()
    )
    if it is None or it.user_id != user_id:
        raise VerificationError("Interaction not found", 404)
    if it.status != InteractionStatus.started:
        raise VerificationError(f"Interaction is already {it.status}", 409)
    return it


def record_events(
    session: Session, *, interaction_id: uuid.UUID, user_id: uuid.UUID, events: list[PlaybackEvent]
) -> Interaction:
    it = _owned_started(session, interaction_id, user_id)
    if it.event_count + len(events) > MAX_EVENTS:
        raise VerificationError("Too many playback events", 429)

    now = datetime.now(UTC)
    elapsed = (now - (it.last_event_at or it.started_at)).total_seconds()
    budget = max(0.0, elapsed) + CLOCK_TOLERANCE_S  # seconds of credit this batch may earn
    log = list(it.events or [])

    for ev in events:
        pos = max(0.0, float(ev.position))
        if ev.type in ("progress", "ended", "pause"):
            advance = pos - it.last_position
            if advance < 0 or advance > budget:
                # Rewind or forward jump: no credit, flag forward jumps.
                if advance > budget:
                    it.suspicious_events += 1
            else:
                it.watched_seconds += advance
                budget -= advance
        elif ev.type == "seek" and pos > it.last_position + CLOCK_TOLERANCE_S:
            it.suspicious_events += 1
        it.last_position = pos
        log.append({"t": ev.type, "p": round(pos, 2), "at": now.isoformat()})

    it.events = log[-MAX_EVENTS:]
    it.event_count += len(events)
    it.last_event_at = now
    session.flush()
    return it


def submit(
    session: Session,
    *,
    interaction_id: uuid.UUID,
    user_id: uuid.UUID,
    rating: int,
    answer: str,
    feedback: str | None,
) -> Interaction:
    lock_user(session, user_id)
    it = _owned_started(session, interaction_id, user_id)
    campaign = session.scalar(select(Campaign).where(Campaign.id == it.campaign_id).with_for_update(of=Campaign))
    now = datetime.now(UTC)

    it.rating, it.answer, it.feedback, it.submitted_at = rating, answer, (feedback or None), now

    reason = _rejection_reason(session, it, campaign, now, rating, answer, feedback, user_id)
    if reason:
        it.status = InteractionStatus.rejected
        it.rejection_reason = reason
        session.flush()
        return it

    reward = participant_reward(session, Decimal(campaign.reward_rate))
    campaign.budget_spent = Decimal(campaign.budget_spent) + Decimal(campaign.reward_rate)
    it.status = InteractionStatus.verified
    it.verified_at = now
    it.reward_amount = reward
    credit_reward(
        session,
        user_id=user_id,
        interaction_id=it.id,
        amount=reward,
        description=f"Verified engagement: {campaign.brand} — {campaign.name}",
    )
    session.flush()
    return it


def _rejection_reason(session, it, campaign, now, rating, answer, feedback, user_id) -> str | None:
    if campaign is None:
        return "Campaign no longer exists"
    if not session.scalar(select(Campaign.id).where(Campaign.id == campaign.id, is_live_clause(now))):
        return "Campaign is no longer active"
    if budget_remaining(campaign) < Decimal(campaign.reward_rate):
        return "Campaign budget exhausted"

    elapsed = (now - it.started_at).total_seconds()
    if elapsed + CLOCK_TOLERANCE_S < it.required_seconds:
        return f"Submitted after {elapsed:.0f}s; at least {it.required_seconds:.0f}s of viewing is required"
    asset = campaign.asset
    has_video = asset is not None and (
        (asset.kind == AssetKind.video and asset.media_key) or (asset.kind == AssetKind.youtube and asset.youtube_id)
    )
    if has_video and it.watched_seconds + CLOCK_TOLERANCE_S < it.required_seconds:
        return f"Watched {it.watched_seconds:.0f}s of the required {it.required_seconds:.0f}s"
    if it.suspicious_events > 3:
        return "Suspicious playback activity detected"

    if not 1 <= rating <= 5:
        return "Rating must be between 1 and 5"
    if answer not in (campaign.options or []):
        return "Answer is not one of the available options"
    if campaign.correct_option and answer != campaign.correct_option:
        return "Comprehension check failed"
    if campaign.requires_feedback and len((feedback or "").strip()) < 10:
        return "Written feedback of at least 10 characters is required"

    sub, quota, used = daily_quota(session, user_id)
    if sub is None:
        if not it.trial or not trial_status(session, user_id)[0]:
            return "Free trial limit reached"
    elif used >= quota:
        return "Daily task quota reached"
    return None
