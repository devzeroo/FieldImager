"""Device Manager: finds USB storage, applies RO, assigns ports (SDD 6.1, FR-001, FR-002).

The manager polls ``/sys/block`` (every 0.5 s by default). It does not wait
for udev: the moment a disk appears it is set read-only with ``BLKROSET`` on
the disk and every partition, before anything else looks at it. The udev rule
does the same independently (12.1), so RO holds even if the daemon is down.

A disk is reported once it has been seen in two consecutive scans with the
same partitions, so the partition table scan has finished.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from fieldimager.core.model import DeviceInfo, Partition
from fieldimager.core.paths import HostPaths
from fieldimager.core.states import Port
from fieldimager.daemon.backend import DeviceEvent
from fieldimager.devices import blkid
from fieldimager.devices.calibration import DeviceFile
from fieldimager.devices.sysfs import DISK_NAME, Disk, identity, scan_disks
from fieldimager.protection import blockdev

log = logging.getLogger("fieldimagerd.devices")


@dataclass
class Known:
    disk: Disk
    info: DeviceInfo
    port: Port | None
    usb2_path: bool
    reported: bool = False


Classifier = Callable[[Disk], tuple[Port | None, bool]]


class DeviceManager:
    def __init__(
        self,
        paths: HostPaths,
        device_file: DeviceFile,
        *,
        pattern: re.Pattern[str] = DISK_NAME,
        usb_only: bool = True,
        prober: blkid.Prober = blkid.probe,
        set_ro: Callable[[str, bool], None] = blockdev.set_ro,
        classifier: Classifier | None = None,
        interval_s: float = 0.5,
    ) -> None:
        self.paths = paths
        self.device_file = device_file
        self.pattern = pattern
        self.usb_only = usb_only
        self.prober = prober
        self.set_ro = set_ro
        self.classifier = classifier
        self.interval_s = interval_s
        self.events: asyncio.Queue[DeviceEvent] = asyncio.Queue()
        self.known: dict[str, Known] = {}
        #: Partitions the protection engine made writable (the authorized TARGET).
        self.rw_allowed: set[str] = set()

    # -- queries -------------------------------------------------------------------------

    def present(self, port: Port) -> DeviceInfo | None:
        for item in self.known.values():
            if item.port is port and item.reported:
                return item.info
        return None

    def disk_on(self, port: Port) -> Disk | None:
        for item in self.known.values():
            if item.port is port and item.reported:
                return item.disk
        return None

    def storage(self) -> list[Known]:
        return [k for k in self.known.values() if k.reported]

    def classify(self, disk: Disk) -> tuple[Port | None, bool]:
        if self.classifier is not None:
            return self.classifier(disk)
        if disk.usb is None or not disk.usb.root_port:
            return None, False
        return self.device_file.port_of(disk.usb.device)

    # -- polling -------------------------------------------------------------------------

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.scan_once)
            except Exception:  # pragma: no cover - logged, polling must go on
                log.exception("device scan failed")
            await asyncio.sleep(self.interval_s)

    def scan_once(self) -> list[DeviceEvent]:
        """One poll: protect new disks, report stable ones and removals."""
        emitted: list[DeviceEvent] = []
        seen: dict[str, Disk] = {}
        for disk in scan_disks(self.paths, self.pattern):
            if self.usb_only and disk.usb is None:
                continue
            seen[disk.name] = disk
        for name in list(self.known):
            item = self.known[name]
            disk = seen.get(name)
            # A medium leaving or entering a kept node (card reader, empty case, detached
            # loop device) changes the size to or from 0: report it as removal + addition.
            medium_changed = disk is not None and (disk.size_bytes > 0) != (
                item.disk.size_bytes > 0
            )
            if disk is None or disk.devnum != item.disk.devnum or medium_changed:
                del self.known[name]
                self.rw_allowed -= set(item.disk.nodes())
                if item.reported:
                    emitted.append(DeviceEvent("removed", item.port, item.info))
        for name, disk in seen.items():
            item = self.known.get(name)
            if item is None:
                self._protect(disk)
                port, usb2 = self.classify(disk)
                self.known[name] = Known(disk, self._info(disk), port, usb2)
                continue
            same_parts = [p.name for p in disk.partitions] == [p.name for p in item.disk.partitions]
            if not same_parts:
                # New partitions (for example after a partition table rescan): protect them.
                self._protect(disk)
                item.disk = disk
                item.info = self._info(disk)
                continue
            item.disk = disk
            if not item.reported:
                item.info = self._info(disk)  # udev has had time to fill its database
                item.reported = True
                emitted.append(DeviceEvent("added", item.port, item.info))
        for event in emitted:
            self.events.put_nowait(event)
        return emitted

    def reload(self, device_file: DeviceFile) -> None:
        """After calibration: re-assign ports of the disks already present."""
        self.device_file = device_file
        for item in self.known.values():
            item.port, item.usb2_path = self.classify(item.disk)
            item.info = self._info(item.disk)

    # -- internals -----------------------------------------------------------------------

    def _protect(self, disk: Disk) -> None:
        for node in disk.nodes():
            if node in self.rw_allowed:
                continue
            try:
                self.set_ro(str(self.paths.at(node)), True)
            except OSError as exc:
                log.warning("could not set %s read-only: %s", node, exc)

    def _info(self, disk: Disk) -> DeviceInfo:
        ident = identity(self.paths, disk)
        parts = []
        for part in disk.partitions:
            node = str(self.paths.at(f"/dev/{part.name}"))
            props = self.prober(node)
            fs = props.get("ID_FS_TYPE", "")
            parts.append(
                Partition(
                    part.name,
                    part.size_bytes,
                    fs,
                    props.get("LABEL", ""),
                    dirty=blkid.is_dirty(node, fs) if fs in ("ext4", "exfat") else False,
                )
            )
        whole_node = str(self.paths.at(disk.node))
        whole = self.prober(whole_node) if not disk.partitions else {}
        fs = whole.get("ID_FS_TYPE", "")
        info = DeviceInfo(
            node=disk.node,
            id_path=ident.id_path or (disk.usb.device if disk.usb else disk.sys_path),
            model=" ".join(x for x in (ident.vendor, ident.model) if x) or "Unknown device",
            serial=ident.serial if ident.serial != "UNKNOWN" else "",
            size_bytes=disk.size_bytes,
            logical_sector=disk.logical_sector,
            physical_sector=disk.physical_sector,
            transport="usb" if disk.usb else "",
            link=disk.usb.link if disk.usb else "",
            partitions=tuple(parts),
            fs=fs,
            label=whole.get("LABEL", ""),
            dirty=blkid.is_dirty(whole_node, fs) if fs in ("ext4", "exfat") else False,
        )
        return info
