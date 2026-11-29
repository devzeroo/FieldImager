"""Well-known paths shared by the daemon and the UI (SDD 7, 10.1)."""

from __future__ import annotations

import os
from pathlib import Path

DEVICE_SOCKET = Path("/run/fieldimager/control.sock")


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/fieldimager-{os.getuid()}"  # noqa: S108
    return Path(base) / "fieldimager"


def default_socket(sim: bool) -> Path:
    """Socket path: ``FIELDIMAGER_SOCKET``, else the device path, else a per-user path in SIM."""
    override = os.environ.get("FIELDIMAGER_SOCKET")
    if override:
        return Path(override)
    return runtime_dir() / "control.sock" if sim else DEVICE_SOCKET
