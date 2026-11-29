"""TARGET write enablement, mount and eject (SDD FR-006A, FR-006C, FR-006D, 13).

Only the TARGET disk and its one authorized partition are made writable
(SR-004). The file system is mounted ``rw,nosuid,nodev,noexec,noatime`` at
``/run/fieldimager/target``. Every external command takes a list of
arguments, never a shell (SR-014).
"""

from __future__ import annotations

import contextlib
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from fieldimager.protection import blockdev

MOUNT = "/usr/bin/mount"
UMOUNT = "/usr/bin/umount"
MOUNT_OPTIONS = "rw,nosuid,nodev,noexec,noatime"
PROBE_OPTIONS = "ro,nosuid,nodev,noexec"


class TargetError(Exception):
    pass


def _run(argv: list[str], timeout: float = 60) -> None:
    try:
        out = subprocess.run(  # noqa: S603 - fixed binaries, list arguments
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TargetError(f"{argv[0]} failed: {exc}") from None
    if out.returncode != 0:
        message = (out.stderr or out.stdout).strip().splitlines()
        raise TargetError(message[-1] if message else f"{argv[0]} exited {out.returncode}")


def is_mount_point(path: Path) -> bool:
    try:
        return path.is_mount()
    except OSError:
        return False


def probe_free_bytes(node: str, fs: str, where: Path) -> int:
    """Free space of a still read-only file system, through a short read-only mount."""
    where.mkdir(parents=True, exist_ok=True)
    options = PROBE_OPTIONS + (",noload" if fs == "ext4" else "")
    _run([MOUNT, "-t", fs, "-o", options, node, str(where)])
    try:
        st = os.statvfs(where)
        return st.f_bavail * st.f_frsize
    finally:
        _run([UMOUNT, str(where)])


def grant_and_mount(
    disk_node: str,
    part_node: str,
    fs: str,
    where: Path,
    set_ro: Callable[[str, bool], None] = blockdev.set_ro,
) -> Path:
    """``setrw`` on the disk and the partition, then mount. Undone on any failure."""
    where.mkdir(parents=True, exist_ok=True)
    if is_mount_point(where):
        raise TargetError(f"{where} is already in use")
    try:
        set_ro(disk_node, False)
        if part_node != disk_node:
            set_ro(part_node, False)
        _run([MOUNT, "-t", fs, "-o", MOUNT_OPTIONS, part_node, str(where)])
        probe = where / ".fieldimager-write-test"
        probe.write_bytes(b"FieldImager write test\n")
        with open(probe, "rb") as handle:
            os.fsync(handle.fileno())
        probe.unlink()
    except (OSError, TargetError) as exc:
        release(disk_node, part_node, where, set_ro)
        raise TargetError(str(exc)) from None
    return where


def release(
    disk_node: str,
    part_node: str,
    where: Path,
    set_ro: Callable[[str, bool], None] = blockdev.set_ro,
) -> None:
    """``sync``, ``umount`` and back to read-only. Tolerates a device that is already gone."""
    os.sync()
    if is_mount_point(where):
        try:
            _run([UMOUNT, str(where)])
        except TargetError:
            _run([UMOUNT, "-l", str(where)])  # the media was pulled out: detach lazily
    for node in dict.fromkeys((part_node, disk_node)):
        with contextlib.suppress(OSError):
            set_ro(node, True)
