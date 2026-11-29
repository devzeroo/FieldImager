"""Scenario files for the simulation backend (``sim/scenarios/*.toml``)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fieldimager.core.errors import ConfigError
from fieldimager.core.model import DeviceInfo, Partition

ACTIONS = ("plug", "unplug", "violate")
VIOLATIONS = ("rw", "mount", "holder", "identity")


@dataclass(frozen=True)
class SimDevice:
    id: str
    name: str
    info: DeviceInfo
    free_bytes: int
    bad_sectors: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class Step:
    at: float
    action: str
    port: str = ""
    device: str = ""
    kind: str = ""


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str = ""
    integrity: str = "TRUSTED"
    integrity_reason: str = ""
    integrity_file: str = ""
    calibrated: bool = True
    topology: str = "ok"
    admin_pin: str = "1234"
    time_scale: float = 300.0
    read_rate_mbps: float = 68.0
    verify_rate_mbps: float = 140.0
    verify_mismatch: bool = False
    write_error_at: float = -1.0  # fraction of the image, or < 0 for none
    temp_c: float = 48.0
    supply: str = "5 A"
    undervoltage: bool = False
    fan: bool = True
    devices: tuple[SimDevice, ...] = ()
    steps: tuple[Step, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def device(self, device_id: str) -> SimDevice:
        for device in self.devices:
            if device.id == device_id:
                return device
        raise KeyError(device_id)


_SCALARS = {
    "name": str,
    "description": str,
    "integrity": str,
    "integrity_reason": str,
    "integrity_file": str,
    "calibrated": bool,
    "topology": str,
    "admin_pin": str,
    "time_scale": float,
    "read_rate_mbps": float,
    "verify_rate_mbps": float,
    "verify_mismatch": bool,
    "write_error_at": float,
    "temp_c": float,
    "supply": str,
    "undervoltage": bool,
    "fan": bool,
}


def load_scenario(path: Path) -> Scenario:
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot load scenario {path}: {exc}") from None
    return parse_scenario(raw)


def parse_scenario(raw: dict[str, Any]) -> Scenario:
    head = raw.get("scenario", {})
    unknown = set(raw) - {"scenario", "device", "step"}
    if unknown:
        raise ConfigError(f"scenario: unknown section(s) {sorted(unknown)}")
    values: dict[str, Any] = {}
    for key, value in head.items():
        kind = _SCALARS.get(key)
        if kind is None:
            raise ConfigError(f"scenario: unknown key {key!r}")
        if kind is float and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        if not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
            raise ConfigError(f"scenario: {key} must be {kind.__name__}")
        values[key] = value
    if values.get("integrity", "TRUSTED") not in ("TRUSTED", "DEV", "UNTRUSTED"):
        raise ConfigError("scenario: integrity must be TRUSTED, DEV or UNTRUSTED")
    if values.get("topology", "ok") not in ("ok", "mismatch"):
        raise ConfigError("scenario: topology must be ok or mismatch")
    if values.get("time_scale", 1.0) <= 0:
        raise ConfigError("scenario: time_scale must be positive")
    values.setdefault("name", "Unnamed scenario")

    devices = tuple(_device(d) for d in raw.get("device", []))
    ids = [d.id for d in devices]
    if len(ids) != len(set(ids)):
        raise ConfigError("scenario: device ids must be unique")
    steps = tuple(sorted((_step(s, set(ids)) for s in raw.get("step", [])), key=lambda s: s.at))
    return Scenario(**values, devices=devices, steps=steps)


def _device(raw: dict[str, Any]) -> SimDevice:
    try:
        parts = tuple(
            Partition(
                name=str(p["name"]),
                size_bytes=int(p["size"]),
                fs=str(p.get("fs", "")),
                label=str(p.get("label", "")),
                dirty=bool(p.get("dirty", False)),
            )
            for p in raw.get("partitions", [])
        )
        info = DeviceInfo(
            node="",
            id_path="",
            model=str(raw["model"]),
            serial=str(raw.get("serial", "")),
            size_bytes=int(raw["size"]),
            logical_sector=int(raw.get("logical_sector", 512)),
            physical_sector=int(raw.get("physical_sector", 512)),
            transport=str(raw.get("transport", "USB 3.2 Gen 1 · UAS")),
            link=str(raw.get("link", "5 Gbps")),
            partitions=parts,
            fs=str(raw.get("fs", "")),
            label=str(raw.get("label", "")),
        )
        bad = tuple((int(lba), int(count)) for lba, count in raw.get("bad_sectors", []))
        return SimDevice(
            id=str(raw["id"]),
            name=str(raw.get("name", info.model)),
            info=info,
            free_bytes=int(raw.get("free", info.size_bytes)),
            bad_sectors=bad,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"scenario: bad device {raw.get('id', '?')!r}: {exc}") from None


def _step(raw: dict[str, Any], ids: set[str]) -> Step:
    action = raw.get("action")
    if action not in ACTIONS:
        raise ConfigError(f"scenario: step action must be one of {ACTIONS}")
    step = Step(
        at=float(raw.get("at", 0)),
        action=action,
        port=str(raw.get("port", "")),
        device=str(raw.get("device", "")),
        kind=str(raw.get("kind", "")),
    )
    if action == "plug" and step.device not in ids:
        raise ConfigError(f"scenario: step plugs unknown device {step.device!r}")
    if action in ("plug", "unplug") and step.port not in ("SOURCE", "TARGET", "OTHER"):
        raise ConfigError("scenario: step port must be SOURCE, TARGET or OTHER")
    if action == "violate" and step.kind not in VIOLATIONS:
        raise ConfigError(f"scenario: violation kind must be one of {VIOLATIONS}")
    return step
