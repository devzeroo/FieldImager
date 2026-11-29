"""Audit Engine: hash-chained JSONL session log (SDD 15).

- ``events``: the event catalog, single source of truth for SDD 15.4.
- ``chain``: canonical JSON and the SHA-256 chain.
- ``log``: ``AuditLog``, the append-only writer used by the daemon.
- ``verify``: chain verification, used by ``fieldimager-verify-log``.
"""
