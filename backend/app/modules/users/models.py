import enum
import secrets
import uuid

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class Role(enum.StrEnum):
    participant = "participant"
    advertiser = "advertiser"
    admin = "admin"


class KycStatus(enum.StrEnum):
    none = "none"
    pending = "pending"
    verified = "verified"
    rejected = "rejected"


def new_referral_code() -> str:
    return secrets.token_hex(5).upper()  # 10 chars, e.g. 9F3A1C07BE


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_phone", "phone", unique=True, postgresql_where=text("sandbox_owner_id IS NULL")),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(Enum(Role, name="user_role"), default=Role.participant)
    kyc_status: Mapped[KycStatus] = mapped_column(
        Enum(KycStatus, name="kyc_status"), default=KycStatus.none
    )
    # Mandatory contact number (254XXXXXXXXX). Used to pre-fill M-Pesa deposits and as the only
    # number M-Pesa withdrawals are paid to.
    phone: Mapped[str | None] = mapped_column(String(16))
    # Shared with friends; the account that signed up with it is their referrer.
    referral_code: Mapped[str] = mapped_column(String(16), unique=True, index=True, default=new_referral_code)
    referred_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # Test-account sandbox: a hidden wallet account per package slot (trial/starter/growth/pro), owned by the
    # real test account, which remembers the one currently in use.
    sandbox_owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    sandbox_slot: Mapped[str | None] = mapped_column(String(32))
    sandbox_current_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    two_factor_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Set when the owner clicks the confirmation link emailed at sign-up. Unverified accounts cannot sign in.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when an admin bans the account (is_active is also False). Cleared on unban.
    banned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ban_reason: Mapped[str | None] = mapped_column(String(300))

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None
