"""Physical port calibration stored in ``/etc/fieldimager/device.json`` (SDD FR-001A, FR-001B).

Each calibrated connector is recorded by both of its sysfs paths: the one on
the USB 3 bus and its peer on the USB 2 bus of the same controller. A disk
belongs to a port only when its USB device is plugged straight into one of
those two root ports; anything behind a hub or elsewhere is "other" and
stays read-only (FR-001C).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fieldimager.core.errors import ConfigError
from fieldimager.core.states import Port

SCHEMA = 1


@dataclass(frozen=True)
class PortSpec:
    controller: str
    id_path: str
    usb3: str  # /sys/devices/.../usb2/2-1, or "" when unknown
    usb2: str  # /sys/devices/.../usb1/1-1, or ""

    def paths(self) -> tuple[str, ...]:
        return tuple(p for p in (self.usb3, self.usb2) if p)

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "id_path": self.id_path,
            "sysfs_ports": {"usb3": self.usb3, "usb2": self.usb2},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PortSpec:
        ports = data.get("sysfs_ports") or {}
        spec = cls(
            controller=str(data.get("controller", "")),
            id_path=str(data.get("id_path", "")),
            usb3=str(ports.get("usb3", "")),
            usb2=str(ports.get("usb2", "")),
        )
        if not spec.paths():
            raise ConfigError("device.json: a calibrated port has no sysfs path")
        return spec


@dataclass(frozen=True)
class DeviceFile:
    """The parsed ``device.json``. ``ports`` is empty until calibration."""

    ports: dict[Port, PortSpec]
    admin_pin: str = ""
    calibrated_at: str = ""

    @property
    def calibrated(self) -> bool:
        return set(self.ports) == {Port.SOURCE, Port.TARGET}

    def port_of(self, usb_device: str) -> tuple[Port | None, bool]:
        """``(port, on_usb2_path)`` for a USB device path plugged into a root port."""
        if not self.calibrated:
            return None, False
        for port, spec in self.ports.items():
            if usb_device and usb_device == spec.usb3:
                return port, False
            if usb_device and usb_device == spec.usb2:
                return port, True
        return None, False

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"schema": SCHEMA}
        if self.calibrated_at:
            data["calibrated_at"] = self.calibrated_at
        if self.ports:
            data["ports"] = {p.value: s.to_dict() for p, s in sorted(self.ports.items())}
        if self.admin_pin:
            data["admin_pin"] = self.admin_pin
        return data


def parse_device_file(text: str) -> DeviceFile:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"device.json is not valid JSON: {exc}") from None
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        raise ConfigError(f"device.json must be an object with schema {SCHEMA}")
    ports: dict[Port, PortSpec] = {}
    for name, value in (raw.get("ports") or {}).items():
        try:
            port = Port(name)
        except ValueError:
            raise ConfigError(f"device.json: unknown port {name!r}") from None
        if not isinstance(value, dict):
            raise ConfigError(f"device.json: port {name} must be an object")
        ports[port] = PortSpec.from_dict(value)
    if len(ports) == 2:
        overlap = set(ports[Port.SOURCE].paths()) & set(ports[Port.TARGET].paths())
        if overlap:
            raise ConfigError("device.json: SOURCE and TARGET share a sysfs path")
    pin = raw.get("admin_pin", "")
    if not isinstance(pin, str):
        raise ConfigError("device.json: admin_pin must be a string")
    return DeviceFile(ports, pin, str(raw.get("calibrated_at", "")))


def load_device_file(path: Path) -> DeviceFile:
    """A missing file means "not calibrated, no PIN"; a broken one is an error."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return DeviceFile({})
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror or exc}") from None
    return parse_device_file(text)


def save_device_file(path: Path, device: DeviceFile) -> None:
    """Atomic write, root-only readable (it holds the PIN hash)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    data = json.dumps(device.to_dict(), indent=2, ensure_ascii=False) + "\n"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
    try:
        os.write(fd, data.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
