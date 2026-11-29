"""Plain data types exchanged between the daemon's components and sent to the UI.

They are converted to JSON with ``to_dict``. Nothing here touches devices.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class CheckStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    WAIT = "wait"


@dataclass(frozen=True)
class Check:
    """One line of a check list (pre-check item, SOURCE or TARGET check)."""

    id: str
    label: str
    status: CheckStatus
    value: str = ""
    detail: str = ""
    blocking: bool = True

    @property
    def failed(self) -> bool:
        return self.status is CheckStatus.FAIL

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "status": self.status.value}


@dataclass(frozen=True)
class CheckGroup:
    id: str
    title: str
    icon: str
    items: tuple[Check, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "icon": self.icon,
            "items": [c.to_dict() for c in self.items],
        }


@dataclass(frozen=True)
class Partition:
    name: str
    size_bytes: int
    fs: str = ""
    label: str = ""
    dirty: bool = False  # the file system was not cleanly unmounted (TARGET_FS_DIRTY)


@dataclass(frozen=True)
class DeviceInfo:
    """Identity of a block device as read without mounting (SDD 12.4)."""

    node: str
    id_path: str
    model: str
    serial: str
    size_bytes: int
    logical_sector: int = 512
    physical_sector: int = 512
    transport: str = ""
    link: str = ""
    partitions: tuple[Partition, ...] = ()
    fs: str = ""
    label: str = ""
    dirty: bool = False

    @property
    def sectors(self) -> int:
        return self.size_bytes // self.logical_sector

    def identity(self) -> tuple[str, str, int]:
        return (self.model, self.serial, self.size_bytes)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["sectors"] = self.sectors
        data["partitions"] = [asdict(p) for p in self.partitions]
        return data


@dataclass(frozen=True)
class ProtectionState:
    """Result of one SOURCE protection check (SDD 12.3)."""

    ro: bool
    parts_ro: tuple[bool, ...]
    mounted: bool
    holders: int
    identity_ok: bool = True
    on_source_port: bool = True

    @property
    def ok(self) -> bool:
        return (
            self.ro
            and all(self.parts_ro)
            and not self.mounted
            and self.holders == 0
            and self.identity_ok
            and self.on_source_port
        )

    def violation(self) -> tuple[str, str] | None:
        """``(event, message)`` for the first problem found, or ``None``."""
        if not self.on_source_port:
            return "UNAUTHORIZED_PORT_DEVICE", "the source is no longer on the SOURCE port"
        if not self.identity_ok:
            return "SOURCE_IDENTITY_CHANGED", "the device identity changed"
        if not self.ro or not all(self.parts_ro):
            return "SOURCE_RW_DETECTED", "the read-only flag was removed"
        if self.mounted:
            return "SOURCE_MOUNT_DETECTED", "a partition of the source was mounted"
        if self.holders:
            return "SOURCE_HOLDER_DETECTED", "another device layer (dm, md, loop) holds the source"
        return None

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "parts_ro": list(self.parts_ro), "ok": self.ok}


@dataclass(frozen=True)
class IntegrityResult:
    """Outcome of the integrity service (SDD 16.4)."""

    status: str  # TRUSTED, DEV or UNTRUSTED
    version: str
    checks: tuple[Check, ...] = ()
    reason: str = ""
    details: dict[str, str] = field(default_factory=dict)

    @property
    def trusted(self) -> bool:
        return self.status in ("TRUSTED", "DEV")

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "version": self.version,
            "checks": [c.to_dict() for c in self.checks],
            "reason": self.reason,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class HealthSample:
    temp_c: float
    undervoltage: bool = False
    throttled: bool = False
    supply: str = "5 A"
    fan: bool = True

    @property
    def warning(self) -> bool:
        return self.undervoltage or self.throttled or self.temp_c >= 70

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "warning": self.warning, "alarm": self.temp_c >= 85}
