"""Paymento crypto gateway (https://docs.paymento.io).

Flow: we create a payment request -> the participant pays on Paymento's hosted page -> Paymento
POSTs a signed webhook -> on `Paid` we call Verify once, then credit. Funds go to the wallet
configured in the Paymento merchant panel; no keys or addresses live here.
"""

import hashlib
import hmac
import logging
from datetime import UTC
from decimal import ROUND_HALF_UP, Decimal

import httpx

from app.core.config import settings
from app.modules.payments.models import Deposit
from app.modules.payments.service import PaymentError

log = logging.getLogger(__name__)

# Paymento order statuses
PENDING, PARTIAL_PAID, WAITING_TO_CONFIRM, PAID, APPROVE = 1, 2, 3, 7, 8


def _headers() -> dict[str, str]:
    return {"Api-Key": settings.paymento_api_key, "Content-Type": "application/json", "Accept": "application/json"}


async def _post(path: str, payload: dict) -> dict:
    try:
        async with httpx.AsyncClient(base_url=settings.paymento_api_url, timeout=20) as c:
            r = await c.post(path, json=payload, headers=_headers())
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise PaymentError("The crypto payment service is unreachable, please try again", 502) from e
    if r.status_code >= 400:
        raise PaymentError("The crypto payment service rejected the request", 502)
    return data


async def create_payment(deposit: Deposit) -> str:
    """Returns the payment token; the customer is sent to `gateway_url(token)`."""
    amount = Decimal(deposit.expected_amount).quantize(Decimal("0.01"), ROUND_HALF_UP)
    payload = {
        "fiatAmount": f"{amount}",
        "fiatCurrency": "USD",
        "orderId": str(deposit.id),
        "riskSpeed": 1,  # wait for confirmations before reporting paid
        "tokenExpiryDate": deposit.expires_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "additionalData": [{"key": "deposit_id", "value": str(deposit.id)}],
    }
    # Paymento only accepts HTTPS return URLs; on a local http:// setup the customer just returns manually.
    return_url = f"{settings.frontend_url.rstrip('/')}/?deposit={deposit.id}"
    if return_url.startswith("https://"):
        payload["returnUrl"] = return_url
    data = await _post("/v1/payment/request", payload)
    token = data.get("body")
    if not data.get("success") or not token or not isinstance(token, str):
        log.error("Paymento payment request refused: %s", data.get("message"))
        raise PaymentError("Could not start the crypto payment", 502)
    return token


async def verify(token: str) -> dict:
    """Verify body: {orderId, orderStatus, settlement{...}}. Call only from webhook processing:
    the first successful call moves the order Paid -> Approve and ends Paymento's retries."""
    data = await _post("/v1/payment/verify", {"token": token})
    body = data.get("body")
    if not isinstance(body, dict):
        raise PaymentError("Could not verify the crypto payment", 502)
    return body


def gateway_url(token: str) -> str:
    return f"{settings.paymento_gateway_url}?token={token}"


def valid_signature(raw_body: bytes, header: str | None) -> bool:
    if not header or not settings.paymento_secret_key:
        return False
    expected = hmac.new(settings.paymento_secret_key.encode(), raw_body, hashlib.sha256).hexdigest().upper()
    return hmac.compare_digest(expected, header.strip().upper())


def received_ratio(settlement: dict) -> Decimal:
    try:
        expected = Decimal(str(settlement.get("expectedCryptoAmount")))
        received = Decimal(str(settlement.get("receivedCryptoAmount")))
    except Exception:
        return Decimal(0)
    return received / expected if expected > 0 else Decimal(0)


def tx_hash(settlement: dict, fallback: str) -> str:
    done = [t for t in settlement.get("transactions") or [] if t.get("txHash")]
    return str(done[0]["txHash"])[:128] if done else fallback
