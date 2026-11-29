"""A fake Raspberry Pi 5 sysfs tree: two xHCI controllers, each with a USB 2 and a USB 3 bus.

Layout of the reference device (SDD 5.1.1): the blue USB 3 connectors are port 1
of ``xhci-hcd.0`` (buses usb1/usb2) and of ``xhci-hcd.1`` (buses usb3/usb4). The
touch screen sits on USB 2 port 2 of ``xhci-hcd.1`` (``3-2``), which has no USB 3 peer.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from fieldimager.core.paths import HostPaths

PCIE = "sys/devices/platform/axi/1000120000.pcie"
CONTROLLERS = {
    "xhci-hcd.0": ("1f00200000.usb", "usb1", "usb2"),
    "xhci-hcd.1": ("1f00300000.usb", "usb3", "usb4"),
}


class FakeSys:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.paths = HostPaths(root)
        (root / "sys" / "block").mkdir(parents=True)
        (root / "run" / "udev" / "data").mkdir(parents=True)
        (root / "dev").mkdir()
        (root / "proc" / "self").mkdir(parents=True)
        (root / "proc" / "self" / "mountinfo").write_text("")
        self.next_minor = 0
        for controller, (soc, usb2bus, usb3bus) in CONTROLLERS.items():
            base = root / PCIE / soc / controller
            for bus, speed in ((usb2bus, "480"), (usb3bus, "5000")):
                hub = base / bus
                (hub / f"{bus[3:]}-0:1.0").mkdir(parents=True)
                (hub / "speed").write_text(speed + "\n")
                for port in (1, 2):
                    (hub / f"{bus[3:]}-0:1.0" / f"{bus}-port{port}").mkdir()
            for port in (1,):  # only port 1 of each controller is a USB 3 connector
                a = base / usb2bus / f"{usb2bus[3:]}-0:1.0" / f"{usb2bus}-port{port}"
                b = base / usb3bus / f"{usb3bus[3:]}-0:1.0" / f"{usb3bus}-port{port}"
                os.symlink(os.path.relpath(b, a), a / "peer")
                os.symlink(os.path.relpath(a, b), b / "peer")

    def bus_dir(self, controller: str, bus: str) -> Path:
        soc = CONTROLLERS[controller][0]
        return self.root / PCIE / soc / controller / bus

    def usb_device(self, controller: str, bus: str, port: str) -> str:
        """Absolute device path of the USB device on ``port`` (``"1"`` or ``"1.2"``)."""
        hub = self.bus_dir(controller, bus)
        parts = port.split(".")
        path = hub / f"{bus[3:]}-{parts[0]}"
        for depth in range(1, len(parts)):
            path = path / f"{bus[3:]}-{'.'.join(parts[: depth + 1])}"
        return self.paths.rel(path)

    def plug(
        self,
        name: str,
        controller: str = "xhci-hcd.0",
        bus: str = "usb2",
        port: str = "1",
        *,
        size: int = 64 << 30,
        serial: str = "SER123",
        vendor: str = "Samsung",
        model: str = "T7",
        partitions: tuple[int, ...] = (63 << 30,),
        ro: bool = False,
        speed: str | None = None,
        udev: bool = True,
    ) -> Path:
        usb = self.root / self.usb_device(controller, bus, port).lstrip("/")
        usb.mkdir(parents=True, exist_ok=True)
        (usb / "speed").write_text((speed or ("5000" if bus in ("usb2", "usb4") else "480")) + "\n")
        (usb / "serial").write_text(serial + "\n")
        scsi = usb / f"{usb.name}:1.0" / "host0" / "target0:0:0" / "0:0:0:0"
        scsi.mkdir(parents=True)
        (scsi / "vendor").write_text(vendor.ljust(8) + "\n")
        (scsi / "model").write_text(model.ljust(16) + "\n")
        block = scsi / "block" / name
        block.mkdir(parents=True)
        os.symlink("../..", block / "device")
        minor = self.next_minor
        self.next_minor += 16
        devnum = f"8:{minor}"
        self._node(block, devnum, size, ro)
        (block / "removable").write_text("1\n")
        (block / "queue").mkdir()
        (block / "queue" / "logical_block_size").write_text("512\n")
        (block / "queue" / "physical_block_size").write_text("4096\n")
        (block / "holders").mkdir()
        for index, part_size in enumerate(partitions, start=1):
            part = block / f"{name}{index}"
            part.mkdir()
            self._node(part, f"8:{minor + index}", part_size, ro)
            (part / "partition").write_text(f"{index}\n")
            (part / "holders").mkdir()
        os.symlink(
            os.path.relpath(block, self.root / "sys" / "block"), self.root / "sys/block" / name
        )
        if udev:
            props = {
                "ID_PATH": f"platform-{controller}-usb-0:{port}:1.0-scsi-0:0:0:0",
                "ID_SERIAL_SHORT": serial,
                "ID_VENDOR": vendor,
                "ID_MODEL": model,
                "ID_BUS": "usb",
            }
            text = "".join(f"E:{k}={v}\n" for k, v in props.items())
            (self.root / "run/udev/data" / f"b{devnum}").write_text(text)
        return block

    @staticmethod
    def _node(directory: Path, devnum: str, size: int, ro: bool) -> None:
        (directory / "dev").write_text(devnum + "\n")
        (directory / "size").write_text(f"{size // 512}\n")
        (directory / "ro").write_text("1\n" if ro else "0\n")

    def unplug(self, name: str) -> None:
        link = self.root / "sys" / "block" / name
        real = link.resolve()
        link.unlink()
        usb = next(p for p in real.parents if p.name.count("-") == 1 and ":" not in p.name)
        shutil.rmtree(usb)

    def set_ro(self, name: str, ro: bool) -> None:
        block = (self.root / "sys" / "block" / name.rstrip("0123456789")).resolve()
        target = block if name == block.name else block / name
        (target / "ro").write_text("1\n" if ro else "0\n")

    def mount(self, devnum: str, where: str = "/mnt") -> None:
        line = f"36 25 {devnum} / {where} rw,relatime shared:1 - ext4 /dev/sdx1 rw\n"
        path = self.root / "proc" / "self" / "mountinfo"
        path.write_text(path.read_text() + line)
