"""KES per USD: a live rate with a cached value, falling back to the configured one when offline."""

import json
import threading
import time
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from app.core.config import settings

RATE_URL = "https://open.er-api.com/v6/latest/USD"  # free, keyless
TTL_SECONDS = 3600
RETRY_SECONDS = 300


@dataclass(frozen=True)
class Rate:
    kes_per_usd: Decimal
    source: str  # "live" | "fallback"
    as_of: datetime | None


_lock = threading.Lock()
_cached: Rate | None = None
_next_fetch = 0.0


def _fetch() -> Decimal:
    req = urllib.request.Request(RATE_URL, headers={"User-Agent": "attentia-backend"})
    with urllib.request.urlopen(req, timeout=4) as resp:  # noqa: S310 - fixed https URL
        data = json.load(resp)
    rate = Decimal(str(data["rates"]["KES"]))
    if not (Decimal("20") < rate < Decimal("1000")):  # sanity: never trust a wildly wrong quote
        raise ValueError(f"implausible KES rate {rate}")
    return rate


def get_rate() -> Rate:
    """Current KES per USD. Cached for an hour; on failure the last good value, else the configured rate."""
    global _cached, _next_fetch
    with _lock:
        now = time.monotonic()
        if _cached is not None and now < _next_fetch:
            return _cached
        try:
            _cached = Rate(_fetch(), "live", datetime.now(UTC))
            _next_fetch = now + TTL_SECONDS
        except Exception:  # network down, bad payload...: keep serving something usable
            _next_fetch = now + RETRY_SECONDS
            if _cached is None:
                _cached = Rate(settings.kes_per_usd, "fallback", None)
        return _cached
