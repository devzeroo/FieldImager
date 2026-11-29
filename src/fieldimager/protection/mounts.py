"""Mount detection across every mount namespace (SDD 12.3 item 4).

``/proc/self/mountinfo`` only shows the daemon's own namespace. A mount made
inside another namespace (a container, a private ``unshare``) would hide
there, so one ``mountinfo`` per distinct namespace is read.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MountEntry:
    devnum: str  # "8:1"
    mount_point: str
    fs: str
    source: str


def parse_mountinfo(text: str) -> list[MountEntry]:
    entries = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 10 or "-" not in fields:
            continue
        sep = fields.index("-")
        if sep + 2 >= len(fields):
            continue
        entries.append(
            MountEntry(fields[2], _unescape(fields[4]), fields[sep + 1], _unescape(fields[sep + 2]))
        )
    return entries


def _unescape(text: str) -> str:
    return text.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n")


def all_mounts(proc: Path) -> list[MountEntry]:
    """Mounts of every namespace that has at least one live process."""
    seen_ns: set[str] = set()
    entries: list[MountEntry] = []
    candidates = [proc / "self"]
    with contextlib.suppress(OSError):
        candidates += [p for p in proc.iterdir() if p.name.isdigit()]
    for pid in candidates:
        try:
            ns = os.readlink(pid / "ns" / "mnt")
        except OSError:
            ns = f"unknown:{pid.name}" if pid.name == "self" else ""
            if not ns:
                continue
        if ns in seen_ns:
            continue
        try:
            text = (pid / "mountinfo").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        seen_ns.add(ns)
        entries += parse_mountinfo(text)
    return entries


def mounted_devnums(proc: Path) -> set[str]:
    return {m.devnum for m in all_mounts(proc)}
