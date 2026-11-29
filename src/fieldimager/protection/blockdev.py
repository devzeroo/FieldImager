"""Kernel read-only flag of block devices (``BLKROSET``/``BLKROGET``, SDD 12.1, 12.3).

Devices are opened ``O_RDONLY | O_CLOEXEC`` only; the ioctls need no write
access (SR-001). Changing the flag needs ``CAP_SYS_ADMIN`` (the daemon is root).
"""

from __future__ import annotations

import array
import fcntl
import os
import struct

BLKROSET = 0x125D
BLKROGET = 0x125E
BLKFLSBUF = 0x1261
BLKGETSIZE64 = 0x80081272


def _open(node: str) -> int:
    return os.open(node, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)


def set_ro(node: str, ro: bool) -> None:
    fd = _open(node)
    try:
        fcntl.ioctl(fd, BLKROSET, struct.pack("i", 1 if ro else 0))
    finally:
        os.close(fd)


def get_ro(node: str) -> bool:
    fd = _open(node)
    try:
        buf = array.array("i", [0])
        fcntl.ioctl(fd, BLKROGET, buf, True)
        return buf[0] == 1
    finally:
        os.close(fd)


def size_bytes(node: str) -> int:
    fd = _open(node)
    try:
        buf = array.array("Q", [0])
        fcntl.ioctl(fd, BLKGETSIZE64, buf, True)
        return int(buf[0])
    finally:
        os.close(fd)
