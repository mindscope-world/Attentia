from decimal import Decimal
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "development"
    # Comma-separated usernames that may switch to any package without paying (development/testing only;
    # ignored when ENV=production).
    instant_package_usernames: str = "test"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8080"]

    # Database (async driver for the API; the sync URL is derived for Celery/Alembic)
    database_url: str = "postgresql+asyncpg://attentia:attentia@localhost:25432/attentia"

    # Redis: cache + Celery broker/result backend
    redis_url: str = "redis://localhost:26379/0"
    celery_broker_url: str = "redis://localhost:26379/1"
    celery_result_backend: str = "redis://localhost:26379/2"
    cache_ttl_seconds: int = 60

    # Auth
    jwt_secret: str = "dev-only-jwt-secret-change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12

    # S3-compatible object storage
    s3_endpoint_url: str = "http://localhost:29000"
    # Endpoint used inside presigned URLs handed to browsers (may differ from the internal one)
    s3_public_endpoint_url: str = "http://localhost:29000"
    s3_access_key: str = "attentia"
    s3_secret_key: str = "attentia-secret"
    s3_region: str = "us-east-1"
    s3_bucket: str = "attentia-media"
    s3_presign_seconds: int = 3600

    # Media pipeline
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    max_upload_mb: int = 200

    # YouTube-hosted creatives. Optional: with a Data API key we read title, duration and
    # embeddability; without one we use oEmbed and the advertiser supplies the duration.
    youtube_api_key: str = ""

    # Payments
    deposit_required_confirmations: int = 12
    deposit_expiry_minutes: int = 60 * 24
    address_derivation_secret: str = "dev-address-secret"

    # M-Pesa (manual rail). Participants send KES to this number; an admin confirms receipt.
    mpesa_phone: str = "0700 000 000"
    mpesa_account_name: str = "Rewardly Ltd"
    kes_per_usd: Decimal = Decimal("129")

    # Paymento crypto rail. Customers pay USDT through the Paymento hosted gateway; the payout wallet
    # is configured in the Paymento merchant panel (never here). Leave the API key empty to disable it.
    paymento_api_key: str = ""
    paymento_secret_key: str = ""  # webhook (IPN) HMAC secret from the Paymento dashboard
    paymento_api_url: str = "https://api.paymento.io"
    paymento_gateway_url: str = "https://app.paymento.io/gateway"
    # Where the browser returns after paying (the dashboard), e.g. https://app.example.com
    frontend_url: str = "http://localhost:3000"

    @property
    def paymento_enabled(self) -> bool:
        return bool(self.paymento_api_key and self.paymento_secret_key)

    # Free trial and withdrawal gate
    trial_ads: int = 3  # ads an unsubscribed user may watch (and earn from) in total
    withdraw_min_ads: int = 3  # ads to complete under an active package before the first withdrawal
    # Defaults of the withdrawal gate; admins override them in the admin panel (app settings).
    referral_min_invites: int = 3  # friends that must have signed up with the user's referral code
    referral_min_depositors: int = 2  # of those, how many must have made a confirmed deposit

    # Rewards
    platform_fee_pct: Decimal = Decimal("0")

    # Registration email checks: reject throwaway domains and domains with no mail server (DNS lookup).
    email_check_deliverability: bool = True
    disposable_email_domains: str = ""  # extra comma-separated domains to block

    # Email verification: new accounts must click a link emailed to them before they can sign in.
    # Mail goes out over SMTP (every provider - Resend, SES, Postmark, SendGrid, Gmail - offers it).
    # With no SMTP_HOST the link is only written to the server log (development).
    require_email_verification: bool = True
    email_verification_hours: int = 48
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True  # False for implicit-TLS port 465 (uses SMTP_SSL)
    email_from: str = "Rewardly <no-reply@localhost>"

    # Seed admin. Never hardcode the password: set SEED_ADMIN_PASSWORD. In development a random
    # one is generated and printed when the admin is first created.
    seed_admin_email: str = "admin@attentia.dev"
    seed_admin_username: str = "admin"
    seed_admin_password: str = ""

    @model_validator(mode="after")
    def _production_secrets(self):
        if self.env == "production":
            insecure = [
                name
                for name, value in (
                    ("JWT_SECRET", self.jwt_secret),
                    ("ADDRESS_DERIVATION_SECRET", self.address_derivation_secret),
                    ("S3_SECRET_KEY", self.s3_secret_key),
                )
                if "dev" in value or "change-me" in value or value == "attentia-secret" or len(value) < 32
            ]
            if insecure:
                raise ValueError(f"Set strong production values for: {', '.join(insecure)}")
        return self

    @property
    def sync_database_url(self) -> str:
        return (self.database_url
                .replace("+asyncpg", "+psycopg")
                .replace("ssl=require", "sslmode=require"))

    @property
    def is_dev(self) -> bool:
        return self.env in {"development", "test"}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
