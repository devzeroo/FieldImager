"""Block devices and USB topology read from sysfs and the udev database (SDD 12.4, FR-001).

Nothing here opens a device node. Paths are kept as absolute device paths
(``/sys/devices/...``) so they can be stored in ``device.json`` and compared
after a reboot; ``HostPaths`` maps them to a test tree.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from fieldimager.core.paths import HostPaths

#: A USB device directory: ``2-1`` on a root port, ``2-1.3`` behind a hub.
USB_DEVICE = re.compile(r"^(\d+)-(\d+(?:\.\d+)*)$")
CONTROLLER = re.compile(r"^xhci-hcd\.\d+$")
DISK_NAME = re.compile(r"^sd[a-z]+$")


@dataclass(frozen=True)
class UsbPlace:
    """Where a disk hangs in the USB tree."""

    device: str  # /sys/devices/.../usb2/2-1  (the USB device closest to the disk)
    root_port: bool  # plugged straight into a root port (no hub in between)
    bus: str  # usb2
    controller: str  # xhci-hcd.0, or "" when not found
    speed_mbps: int  # 5000 (USB 3), 480 (USB 2), 0 when unknown

    @property
    def link(self) -> str:
        if self.speed_mbps >= 5000:
            return f"USB 3 · {self.speed_mbps // 1000} Gbps"
        if self.speed_mbps:
            return f"USB 2 · {self.speed_mbps} Mbps"
        return "USB"

    @property
    def usb2_link(self) -> bool:
        return 0 < self.speed_mbps < 5000


@dataclass(frozen=True)
class BlockNode:
    name: str  # sda, sda1
    devnum: str  # "8:0"
    size_bytes: int
    ro: bool


@dataclass(frozen=True)
class Disk:
    name: str
    devnum: str
    sys_path: str  # resolved /sys/devices/... path of the block device
    size_bytes: int
    logical_sector: int
    physical_sector: int
    ro: bool
    removable: bool
    usb: UsbPlace | None
    partitions: tuple[BlockNode, ...] = ()
    udev: dict[str, str] = field(default_factory=dict)

    @property
    def node(self) -> str:
        return f"/dev/{self.name}"

    def nodes(self) -> list[str]:
        return [self.node] + [f"/dev/{p.name}" for p in self.partitions]

    def devnums(self) -> set[str]:
        return {self.devnum} | {p.devnum for p in self.partitions}


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def read_int(path: Path, default: int = 0) -> int:
    try:
        return int(read_text(path))
    except ValueError:
        return default


def udev_properties(paths: HostPaths, devnum: str) -> dict[str, str]:
    """``E:`` lines of ``/run/udev/data/b<major>:<minor>``."""
    props: dict[str, str] = {}
    text = read_text(paths.udev_data / f"b{devnum}")
    for line in text.splitlines():
        if line.startswith("E:") and "=" in line:
            key, value = line[2:].split("=", 1)
            props[key] = value
    return props


def usb_place(paths: HostPaths, sys_path: Path) -> UsbPlace | None:
    """The USB device a block device belongs to, or ``None`` for non-USB storage."""
    device: Path | None = None
    bus = controller = ""
    for parent in sys_path.parents:
        name = parent.name
        if device is None and USB_DEVICE.match(name):
            device = parent
        elif device is not None and not bus and re.fullmatch(r"usb\d+", name):
            bus = name
        elif CONTROLLER.match(name):
            controller = name
            break
    if device is None:
        return None
    match = USB_DEVICE.match(device.name)
    root_port = bool(match) and "." not in match.group(2)
    speed = read_text(device / "speed")
    try:
        speed_mbps = int(float(speed))
    except ValueError:
        speed_mbps = 0
    return UsbPlace(paths.rel(device), root_port, bus, controller, speed_mbps)


def partitions_of(block: Path) -> tuple[BlockNode, ...]:
    parts = []
    for child in block.iterdir():
        if (child / "partition").exists():
            parts.append(
                (
                    read_int(child / "partition"),
                    BlockNode(
                        child.name,
                        read_text(child / "dev"),
                        read_int(child / "size") * 512,
                        read_text(child / "ro") == "1",
                    ),
                )
            )
    return tuple(p for _, p in sorted(parts, key=lambda item: item[0]))


def read_disk(paths: HostPaths, name: str) -> Disk | None:
    link = paths.sys / "block" / name
    try:
        real = link.resolve(strict=True)
    except OSError:
        return None
    devnum = read_text(real / "dev")
    if not devnum:
        return None
    try:
        parts = partitions_of(real)
    except OSError:
        parts = ()
    return Disk(
        name=name,
        devnum=devnum,
        sys_path=paths.rel(real),
        size_bytes=read_int(real / "size") * 512,
        logical_sector=read_int(real / "queue" / "logical_block_size", 512) or 512,
        physical_sector=read_int(real / "queue" / "physical_block_size", 512) or 512,
        ro=read_text(real / "ro") == "1",
        removable=read_text(real / "removable") == "1",
        usb=usb_place(paths, real),
        partitions=parts,
        udev=udev_properties(paths, devnum),
    )


def scan_disks(paths: HostPaths, pattern: re.Pattern[str] = DISK_NAME) -> list[Disk]:
    """Every whole disk whose name matches ``pattern`` (``sd*`` on the device)."""
    block = paths.sys / "block"
    try:
        names = sorted(p.name for p in block.iterdir() if pattern.match(p.name))
    except OSError:
        return []
    disks = []
    for name in names:
        disk = read_disk(paths, name)
        # 0-byte disks are kept: an empty case or card reader must be shown, not hidden.
        if disk is not None:
            disks.append(disk)
    return disks


def holders(paths: HostPaths, disk: Disk) -> list[str]:
    """Device-mapper, md or loop devices stacked on the disk or its partitions."""
    found = []
    base = paths.sys / "block" / disk.name
    for directory in [base / "holders"] + [base / p.name / "holders" for p in disk.partitions]:
        try:
            found += sorted(h.name for h in directory.iterdir())
        except OSError:
            continue
    return found


# -- identity (SDD 12.4) ---------------------------------------------------------------------


@dataclass(frozen=True)
class Identity:
    id_path: str
    serial: str
    vendor: str
    model: str
    size_sectors: int
    logical_sector: int
    physical_sector: int

    def same_device(self, other: Identity) -> bool:
        """SR-006: the same media, when in doubt treated as the same."""
        serials_known = self.serial != "UNKNOWN" and other.serial != "UNKNOWN"
        if serials_known and self.serial != other.serial:
            return False
        return (self.vendor, self.model, self.size_sectors) == (
            other.vendor,
            other.model,
            other.size_sectors,
        )


def identity(paths: HostPaths, disk: Disk) -> Identity:
    props = disk.udev
    real = paths.at(disk.sys_path)
    usb_dir = paths.at(disk.usb.device) if disk.usb else None
    serial = props.get("ID_SERIAL_SHORT") or (read_text(usb_dir / "serial") if usb_dir else "")
    vendor = props.get("ID_VENDOR") or read_text(real / "device" / "vendor")
    model = props.get("ID_MODEL") or read_text(real / "device" / "model")
    return Identity(
        id_path=props.get("ID_PATH", ""),
        serial=serial or "UNKNOWN",
        vendor=_clean(vendor),
        model=_clean(model),
        size_sectors=disk.size_bytes // disk.logical_sector,
        logical_sector=disk.logical_sector,
        physical_sector=disk.physical_sector,
    )


def _clean(text: str) -> str:
    return " ".join(text.replace("_", " ").split())


# -- port pairs (FR-001A) --------------------------------------------------------------------


def peer_device_path(paths: HostPaths, usb_device: str) -> str:
    """The other bus path of the same physical connector, or ``""``.

    ``.../usb2/2-1`` is reached through the root hub port
    ``.../usb2/2-0:1.0/usb2-port1``, whose ``peer`` link points at
    ``.../usb1/1-0:1.0/usb1-port1``; the device path on that bus is ``.../usb1/1-1``.
    """
    port_dir = root_port_dir(paths, usb_device)
    if port_dir is None:
        return ""
    peer = port_dir / "peer"
    try:
        target = peer.resolve(strict=True)
    except OSError:
        return ""
    hub = target.parent.parent  # .../usb1
    number = target.name.rsplit("port", 1)[-1]
    if not re.fullmatch(r"usb\d+", hub.name) or not number.isdigit():
        return ""
    return paths.rel(hub / f"{hub.name[3:]}-{number}")


def root_port_dir(paths: HostPaths, usb_device: str) -> Path | None:
    """``.../usb2/2-0:1.0/usb2-port1`` for ``.../usb2/2-1``. Exists even when the port is empty."""
    device = paths.at(usb_device)
    match = USB_DEVICE.match(device.name)
    if not match or "." in match.group(2):
        return None
    hub = device.parent
    if not re.fullmatch(r"usb\d+", hub.name):
        return None
    bus = hub.name[3:]
    return hub / f"{bus}-0:1.0" / f"usb{bus}-port{match.group(2)}"


def port_exists(paths: HostPaths, usb_device: str) -> bool:
    port = root_port_dir(paths, usb_device)
    return port is not None and port.is_dir()
