"""Canonical JSON and the SHA-256 hash chain (SDD 15.2).

    genesis   = SHA256("FieldImager/audit/v1/" + session)
    canon(e)  = JSON of e without "hash", sorted keys, separators (",", ":"),
                UTF-8, ensure_ascii=false
    hash(e_n) = SHA256(hex(prev_n) + canon(e_n))
                with prev_1 = genesis and prev_n = hash(e_{n-1})

Hashes are lowercase hex strings. The line written to the log is the
canonical JSON of the whole event, ``hash`` included, so every line has
exactly one valid byte representation.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

GENESIS_PREFIX = "FieldImager/audit/v1/"


def genesis(session: str) -> str:
    return hashlib.sha256((GENESIS_PREFIX + session).encode("utf-8")).hexdigest()


def canonical(obj: dict[str, Any]) -> str:
    """Canonical JSON text of ``obj``. NaN and infinities are rejected."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def event_hash(prev: str, event: dict[str, Any]) -> str:
    """Hash of ``event`` chained to ``prev``. The ``hash`` key is ignored."""
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256((prev + canonical(body)).encode("utf-8")).hexdigest()


def group_hex(digest: str, size: int = 4) -> str:
    """Split a hex digest into groups for reading aloud or noting down (SDD 15.3).

    ``group_hex("c1d79f2c...")`` returns ``"c1d7 9f2c ..."``.
    """
    return " ".join(digest[i : i + size] for i in range(0, len(digest), size))
