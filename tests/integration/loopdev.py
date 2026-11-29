"""Loop devices standing in for USB media (SDD 21.1 Linux integration level).

Needs root and ``/dev/loop-control``. Loop devices are not USB, so tests give
the Device Manager a classifier that maps each loop device to a port.
"""

from __future__ import annotations

import os
import struct
import subprocess
import time
from pathlib import Path

import pytest

MIB = 1 << 20


def available() -> bool:
    return os.geteuid() == 0 and Path("/dev/loop-control").exists()


needs_loop = pytest.mark.skipif(not available(), reason="needs root and loop devices")


def write_mbr(path: Path, size: int, start: int = MIB) -> None:
    """One primary Linux partition from ``start`` to the end (no partitioning tool needed)."""
    sectors = (size - start) // 512
    entry = struct.pack(
        "<B3sB3sII", 0, b"\x00\x02\x00", 0x83, b"\xfe\xff\xff", start // 512, sectors
    )
    with open(path, "r+b") as handle:
        handle.seek(446)
        handle.write(entry + bytes(48) + b"\x55\xaa")


class Loops:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.devices: list[str] = []

    def make(
        self,
        size_mib: int,
        *,
        partition: bool = False,
        fs: str | None = None,
        label: str = "",
        random: bool = False,
    ) -> str:
        image = self.tmp / f"media{len(self.devices)}.img"
        size = size_mib * MIB
        with open(image, "wb") as handle:
            if random:
                handle.write(os.urandom(size))
            else:
                handle.truncate(size)
        if partition:
            write_mbr(image, size)
        if fs == "ext4":
            # Format the backing file before it becomes a block device: a running Device
            # Manager sets every new disk read-only (FR-002), which can race a later mkfs.
            start = MIB if partition else 0
            subprocess.run(
                [
                    "mkfs.ext4",
                    "-q",
                    "-F",
                    *(["-L", label] if label else []),
                    *("-E", f"offset={start}", str(image), f"{(size - start) // 1024}k"),
                ],
                check=True,
                capture_output=True,
            )
            fs = None
        node = subprocess.check_output(
            ["losetup", "--find", "--show", "--partscan", str(image)], text=True
        ).strip()
        self.devices.append(node)
        volume = f"{node}p1" if partition else node
        for attempt in range(60):
            if Path(volume).exists():
                break
            if attempt % 10 == 5:  # some containers do not scan partitions on their own
                subprocess.run(["partx", "-u", node], check=False, capture_output=True)
                subprocess.run(["partx", "-a", node], check=False, capture_output=True)
            time.sleep(0.1)
        else:
            raise RuntimeError(f"{volume} did not appear")
        # A reused loop device can keep the read-only flags of its previous life.
        for writable in dict.fromkeys((node, volume)):
            subprocess.run(["blockdev", "--setrw", writable], check=False)
        if fs:
            args = [f"mkfs.{fs}", volume]
        else:
            return node
        for _attempt in range(10):  # the partition node can flicker while the kernel rescans
            done = subprocess.run(args, check=False, capture_output=True, text=True)
            if done.returncode == 0:
                break
            time.sleep(0.3)
            if not Path(volume).exists():
                subprocess.run(["partx", "-a", node], check=False, capture_output=True)
        else:
            raise RuntimeError(f"{' '.join(args)} failed: {done.stderr}")
        return node

    def cleanup(self) -> None:
        for node in reversed(self.devices):
            name = Path(node).name
            for mount in Path("/proc/self/mounts").read_text().splitlines():
                source, target = mount.split()[:2]
                if source.startswith(node):
                    subprocess.run(["umount", "-l", target], check=False)
            for part in Path(f"/sys/block/{name}").glob(f"{name}p*"):
                subprocess.run(["blockdev", "--setrw", f"/dev/{part.name}"], check=False)
            subprocess.run(["blockdev", "--setrw", node], check=False)
            subprocess.run(["losetup", "-d", node], check=False)


def image_of(node: str) -> Path:
    """The backing file of a loop device."""
    name = Path(node).name
    return Path(Path(f"/sys/block/{name}/loop/backing_file").read_text().strip())
