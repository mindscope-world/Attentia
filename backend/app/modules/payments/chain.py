"""Blockchain integration seams.

`AddressProvider` hands out a unique deposit address per deposit. `ChainMonitor` reports what
the chain has seen for an address. Production implementations (HD-wallet xpub derivation /
custody provider API, and RPC-provider monitors per network) plug in here; private keys are
never stored by this service. The development implementations below are deterministic and
driven by the `/payments/deposits/{id}/simulate` endpoint.
"""

import base64
import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.core.config import settings
from app.modules.payments.models import Deposit, Network


class AddressProvider(Protocol):
    def address_for(self, network: Network, index: int) -> str: ...


class ChainMonitor(Protocol):
    def observe(self, deposit: Deposit) -> "Observation | None": ...


@dataclass
class Observation:
    tx_hash: str
    amount: Decimal
    confirmations: int


class DevAddressProvider:
    """Deterministic, format-valid addresses derived from an HMAC of (network, index)."""

    def address_for(self, network: Network, index: int) -> str:
        digest = hmac.new(
            settings.address_derivation_secret.encode(), f"{network.value}:{index}".encode(), hashlib.sha256
        ).digest()
        if network in (Network.mpesa, Network.crypto):
            # Short payment reference (M-Pesa account/note; for the crypto rail just a unique deposit reference).
            ref = base64.b32encode(digest)[:6].decode()
            return f"RWD-{ref}"
        return "0x" + digest[:20].hex()


class DevChainMonitor:
    """Simulated chain: once a payment is simulated, each scan adds a few confirmations."""

    step = 4

    def observe(self, deposit: Deposit) -> Observation | None:
        if not deposit.tx_hash or deposit.received_amount is None:
            return None
        return Observation(
            tx_hash=deposit.tx_hash,
            amount=Decimal(deposit.received_amount),
            confirmations=min(deposit.confirmations + self.step, deposit.required_confirmations),
        )


address_provider: AddressProvider = DevAddressProvider()
chain_monitor: ChainMonitor = DevChainMonitor()

def normalise_mpesa_phone(raw: str) -> str:
    """0712 345 678 / +254712345678 -> 254712345678 (the form M-Pesa payouts use)."""
    digits = "".join(c for c in raw if c.isdigit())
    if digits.startswith("254"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    return "254" + digits


ADDRESS_PATTERNS = {
    Network.erc20: r"^0x[0-9a-fA-F]{40}$",
    Network.mpesa: r"^(?:\+?254|0)[71]\d{8}$",
    Network.crypto: r"^$",  # deposit-only rail: never a withdrawal destination
}

EXPLORERS = {
    Network.erc20: "https://etherscan.io/tx/{}",
    Network.mpesa: None,
    Network.crypto: None,
}
