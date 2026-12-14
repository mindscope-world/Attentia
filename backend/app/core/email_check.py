"""Registration-time checks that an email address is real: not a throwaway domain, and the
domain can actually receive mail (MX/A record). Syntax is already validated by pydantic."""

import asyncio

from email_validator import EmailNotValidError, validate_email

from app.core.config import settings

# Common throwaway-inbox providers. Not exhaustive: extend via DISPOSABLE_EMAIL_DOMAINS (comma-separated).
_DISPOSABLE = {
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "guerrillamail.org", "guerrillamail.biz",
    "sharklasers.com", "grr.la", "10minutemail.com", "10minutemail.net", "tempmail.com", "temp-mail.org",
    "temp-mail.io", "tempmail.net", "tempmailo.com", "throwawaymail.com", "yopmail.com", "yopmail.net",
    "yopmail.fr", "trashmail.com", "trashmail.net", "getnada.com", "nada.email", "maildrop.cc",
    "dispostable.com", "fakeinbox.com", "mailnesia.com", "mintemail.com", "mohmal.com", "emailondeck.com",
    "spamgourmet.com", "mytemp.email", "burnermail.io", "moakt.com", "tempail.com", "tmpmail.org",
    "tmpmail.net", "discard.email", "mailcatch.com", "inboxkitten.com", "harakirimail.com", "33mail.com",
    "fakemail.net", "emailfake.com", "email-fake.com", "mail.tm", "1secmail.com", "1secmail.net",
    "1secmail.org", "mailpoof.com", "tempinbox.com", "spambox.us", "trbvm.com", "linshiyouxiang.net",
}


class InvalidEmailError(ValueError):
    pass


def _blocked_domains() -> set[str]:
    extra = {d.strip().lower() for d in settings.disposable_email_domains.split(",") if d.strip()}
    return _DISPOSABLE | extra


def _is_disposable(domain: str) -> bool:
    blocked = _blocked_domains()
    parts = domain.lower().split(".")
    # Match the domain and any parent (foo.mailinator.com).
    return any(".".join(parts[i:]) in blocked for i in range(len(parts) - 1))


def _check_sync(email: str) -> None:
    try:
        info = validate_email(email, check_deliverability=settings.email_check_deliverability)
    except EmailNotValidError as e:
        raise InvalidEmailError(f"Enter a real email address ({e}).") from e
    if _is_disposable(info.domain):
        raise InvalidEmailError("Disposable email addresses are not allowed. Use your real email.")


async def ensure_real_email(email: str) -> None:
    """Raise InvalidEmailError unless the address looks real. DNS lookups block, so run off-loop."""
    await asyncio.to_thread(_check_sync, email)
