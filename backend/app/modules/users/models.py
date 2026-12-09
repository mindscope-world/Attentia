import enum

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, String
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


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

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
    phone: Mapped[str | None] = mapped_column(String(16), unique=True, index=True)
    two_factor_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Set when an admin bans the account (is_active is also False). Cleared on unban.
    banned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ban_reason: Mapped[str | None] = mapped_column(String(300))
