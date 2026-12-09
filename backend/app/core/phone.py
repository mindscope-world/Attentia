"""Kenyan (Safaricom/Airtel) mobile numbers, stored in the 2547XXXXXXXX / 2541XXXXXXXX form M-Pesa uses."""

import re

_PATTERN = re.compile(r"^(?:\+?254|0)([71]\d{8})$")


def normalise_phone(raw: str) -> str | None:
    """0712 345 678 / +254712345678 -> 254712345678; None when it is not a valid mobile number."""
    m = _PATTERN.match("".join(raw.split()).replace("-", ""))
    return "254" + m.group(1) if m else None
