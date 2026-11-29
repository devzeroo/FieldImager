"""Admin PIN: scrypt hash and lockout (SDD SR-016).

Five wrong PINs lock admin login for five minutes. The lockout uses the
monotonic clock, so changing the wall clock cannot shorten it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass

N, R, P = 2**14, 8, 1
MAX_FAILURES = 5
LOCKOUT_NS = 5 * 60 * 1_000_000_000
MIN_LEN, MAX_LEN = 4, 12


def hash_pin(pin: str, salt: bytes | None = None) -> str:
    """``scrypt$<N>$<r>$<p>$<salt b64>$<hash b64>``."""
    if not valid_format(pin):
        raise ValueError(f"PIN must be {MIN_LEN} to {MAX_LEN} digits")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    b64 = base64.b64encode
    return f"scrypt${N}${R}${P}${b64(salt).decode()}${b64(digest).decode()}"


def check_pin(pin: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            pin.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def valid_format(pin: str) -> bool:
    return isinstance(pin, str) and pin.isdigit() and MIN_LEN <= len(pin) <= MAX_LEN


@dataclass
class PinGuard:
    """Counts failures and enforces the lockout."""

    stored: str
    failures: int = 0
    locked_until_ns: int = 0

    def locked(self, now_ns: int) -> int:
        """Seconds left in the lockout, 0 when not locked."""
        return max(0, -(-(self.locked_until_ns - now_ns) // 1_000_000_000))

    def attempt(self, pin: str, now_ns: int) -> bool:
        if self.locked(now_ns):
            return False
        if check_pin(pin, self.stored):
            self.failures = 0
            return True
        self.failures += 1
        if self.failures >= MAX_FAILURES:
            self.failures = 0
            self.locked_until_ns = now_ns + LOCKOUT_NS
        return False
