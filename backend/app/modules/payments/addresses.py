"""Payout destination checks: a wrong or fake destination means money that cannot be recovered."""

import re

from app.modules.payments.models import Network

_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B,
    0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088,
    0x0000000080008009, 0x000000008000000A, 0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _rol(x: int, n: int) -> int:
    n %= 64
    return ((x << n) | (x >> (64 - n))) & _M if n else x


def keccak256(data: bytes) -> bytes:
    """Keccak-256 (the Ethereum hash; NOT hashlib.sha3_256, which pads differently)."""
    rate = 136
    msg = bytearray(data) + b"\x01"
    msg += b"\x00" * (-len(msg) % rate)
    msg[-1] |= 0x80
    st = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        for i in range(rate // 8):
            st[i % 5][i // 5] ^= int.from_bytes(msg[off + 8 * i : off + 8 * i + 8], "little")
        for rc in _RC:
            c = [st[x][0] ^ st[x][1] ^ st[x][2] ^ st[x][3] ^ st[x][4] for x in range(5)]
            d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
            st = [[st[x][y] ^ d[x] for y in range(5)] for x in range(5)]
            b = [[0] * 5 for _ in range(5)]
            for x in range(5):
                for y in range(5):
                    b[y][(2 * x + 3 * y) % 5] = _rol(st[x][y], _ROT[x][y])
            st = [[b[x][y] ^ (~b[(x + 1) % 5][y] & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
            st[0][0] ^= rc
    out = b"".join(st[i % 5][i // 5].to_bytes(8, "little") for i in range(rate // 8))
    return out[:32]


def _checksum_ok(addr: str) -> bool:
    body = addr[2:]
    if body == body.lower() or body == body.upper():
        return True  # no checksum encoded
    h = keccak256(body.lower().encode()).hex()
    return all(c == (c.upper() if int(h[i], 16) >= 8 else c.lower()) for i, c in enumerate(body))


# Token contracts and burn addresses: funds sent here are lost for good.
_BLOCKED = {
    "0x0000000000000000000000000000000000000000",
    "0x000000000000000000000000000000000000dead",
    "0xdac17f958d2ee523a2206206994597c13d831ec7",  # USDT contract
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48",  # USDC contract
}


def validate_erc20_address(raw: str) -> str:
    addr = "".join(raw.split())
    if re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33}", addr):
        raise ValueError("That is a TRON (TRC-20) address. We only pay out on Ethereum (ERC-20): enter a 0x… Ethereum address.")
    if re.fullmatch(r"(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,60}", addr):
        raise ValueError("That is a Bitcoin address. We only pay out USDT on Ethereum (ERC-20): enter a 0x… address.")
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", addr):
        raise ValueError("Enter a valid Ethereum (ERC-20) address: 0x followed by 40 hex characters.")
    if not _checksum_ok(addr):
        raise ValueError("This address fails its checksum: a character is mistyped. Copy it again from your wallet.")
    body = addr[2:].lower()
    if addr.lower() in _BLOCKED or len(set(body)) <= 3:
        raise ValueError("This is not a wallet you can receive funds in. Use your own Ethereum address.")
    return addr


def validate_payout(network: Network, raw: str) -> str:
    if network == Network.erc20:
        return validate_erc20_address(raw)
    raise ValueError("Unsupported payout network")
