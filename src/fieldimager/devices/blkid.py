"""File systems and labels read without mounting (SDD 13 steps 4 to 6).

``blkid -p`` probes the device directly (it opens it read-only) instead of
trusting the cache. Its ``udev`` output gives the label hex-escaped
(``ID_FS_LABEL_ENC``), so it can be compared byte for byte (FR-006).
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
from collections.abc import Callable

BLKID = "/usr/sbin/blkid"
_HEX = re.compile(rb"\\x([0-9a-fA-F]{2})")

Prober = Callable[[str], dict[str, str]]


def probe(node: str) -> dict[str, str]:
    """``ID_FS_*`` and ``ID_PART_TABLE_*`` properties of ``node``; empty when nothing is found."""
    try:
        out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
            [BLKID, "-p", "-o", "udev", node],
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return parse_udev(out.stdout)


def parse_udev(output: bytes) -> dict[str, str]:
    props: dict[str, str] = {}
    for raw in output.splitlines():
        if b"=" not in raw:
            continue
        key, value = raw.split(b"=", 1)
        props[key.decode("ascii", "replace")] = value.decode("utf-8", "replace")
    enc = next((raw for raw in output.splitlines() if raw.startswith(b"ID_FS_LABEL_ENC=")), None)
    if enc is not None:
        props["LABEL"] = decode_label(enc.split(b"=", 1)[1])
    elif "ID_FS_LABEL" in props:
        props["LABEL"] = props["ID_FS_LABEL"]
    return props


def decode_label(encoded: bytes) -> str:
    """Undo blkid's ``\\xNN`` escaping; invalid UTF-8 stays visible as U+FFFD."""
    raw = _HEX.sub(lambda m: bytes([int(m.group(1), 16)]), encoded)
    return raw.decode("utf-8", "replace")


# -- dirty flags (TARGET_FS_DIRTY) ---------------------------------------------------------

EXT4_SUPER = 1024
EXT4_MAGIC = 0xEF53
EXT4_VALID_FS = 0x0001
EXT4_ERROR_FS = 0x0002
EXT4_INCOMPAT_RECOVER = 0x0004
EXFAT_VOLUME_DIRTY = 0x0002


def is_dirty(node: str, fs: str) -> bool:
    """Whether the file system says it was not cleanly unmounted. Unknown types are not dirty."""
    try:
        fd = os.open(node, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        if fs == "ext4":
            return ext4_dirty(os.pread(fd, 1024, EXT4_SUPER))
        if fs == "exfat":
            return exfat_dirty(os.pread(fd, 512, 0))
    except OSError:
        return False
    finally:
        os.close(fd)
    return False


def ext4_dirty(super_block: bytes) -> bool:
    if len(super_block) < 0x64:
        return False
    magic, state = struct.unpack_from("<HH", super_block, 0x38)
    if magic != EXT4_MAGIC:
        return False
    (incompat,) = struct.unpack_from("<I", super_block, 0x60)
    return (
        not state & EXT4_VALID_FS
        or bool(state & EXT4_ERROR_FS)
        or bool(incompat & EXT4_INCOMPAT_RECOVER)
    )


def exfat_dirty(boot_sector: bytes) -> bool:
    if len(boot_sector) < 108 or boot_sector[3:11] != b"EXFAT   ":
        return False
    (flags,) = struct.unpack_from("<H", boot_sector, 106)
    return bool(flags & EXFAT_VOLUME_DIRTY)
