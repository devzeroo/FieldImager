"""Session identifiers (SDD 15.1, 17.1).

Sessions are identified by a ULID: 48 bits of milliseconds since the Unix
epoch followed by 80 random bits, written as 26 Crockford base32 characters.
ULIDs sort by creation time, which keeps session folders in order.
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime

from fieldimager.core.clock import Clock

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ULID_RE = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")


def new_ulid(clock: Clock) -> str:
    """Return a new ULID based on the clock's wall time."""
    millis = int(clock.now().timestamp() * 1000)
    if not 0 <= millis < 1 << 48:
        raise ValueError("wall clock out of ULID range")
    value = (millis << 80) | secrets.randbits(80)
    chars = []
    for _ in range(26):
        chars.append(_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def is_ulid(text: str) -> bool:
    return bool(_ULID_RE.match(text))


def session_dir_name(session_id: str, started: datetime) -> str:
    """Name of the session folder on the TARGET (SDD 17.1).

    Example: ``FI_20261202-134013_01JE5K`` (local start time and the first six
    characters of the session ULID).
    """
    if not is_ulid(session_id):
        raise ValueError(f"not a ULID: {session_id!r}")
    return f"FI_{started:%Y%m%d-%H%M%S}_{session_id[:6]}"
