import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.phone import normalise_phone

from app.modules.users.models import KycStatus, Role


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    username: str | None = Field(default=None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str | None = Field(default=None, max_length=200)
    phone: str = Field(description="Kenyan mobile number, e.g. 0712 345 678")
    referral_code: str | None = Field(default=None, max_length=16, description="Code of the person who invited you")

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        n = normalise_phone(v)
        if n is None:
            raise ValueError("Enter a valid Kenyan mobile number, e.g. 0712 345 678")
        return n


class LoginIn(BaseModel):
    identifier: str = Field(description="Email address or username")
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    username: str
    full_name: str | None
    phone: str | None = None
    referral_code: str | None = None
    role: Role
    kyc_status: KycStatus
    two_factor_enabled: bool
    email_verified: bool = True
    sandbox_slot: str | None = None  # set while the test account is inside one of its package wallets
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class VerificationPendingOut(BaseModel):
    """Registration succeeded but the account is locked until the emailed link is clicked."""

    verification_required: bool = True
    email: str
    message: str


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=10, max_length=2000)


class ResendVerificationIn(BaseModel):
    email: EmailStr


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=2000)
    new_password: str = Field(min_length=8, max_length=128)


class DeleteAccountIn(BaseModel):
    current_password: str


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    # Required only to CHANGE an existing phone number (it is the payout number).
    current_password: str | None = None


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class AdminUserUpdateIn(BaseModel):
    role: Role | None = None
    kyc_status: KycStatus | None = None
    is_active: bool | None = None
