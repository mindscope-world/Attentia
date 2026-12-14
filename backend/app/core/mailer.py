"""Minimal SMTP sender. Blocking smtplib runs in a worker thread so the event loop is never held."""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger(__name__)


def _send_sync(msg: EmailMessage) -> None:
    ctx = ssl.create_default_context()
    if settings.smtp_starttls:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
            s.starttls(context=ctx)
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)
    else:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ctx) as s:
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)


async def send_email(to: str, subject: str, text: str, html: str | None = None) -> bool:
    """Returns True if handed to the mail server. Never raises: callers must not fail a request over mail."""
    if not settings.smtp_host:
        log.warning("SMTP_HOST not set; email to %s not sent.\nSubject: %s\n%s", to, subject, text)
        return False
    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    try:
        await asyncio.to_thread(_send_sync, msg)
        return True
    except Exception:  # noqa: BLE001 - any SMTP/network failure
        log.exception("Failed to send email to %s", to)
        return False
