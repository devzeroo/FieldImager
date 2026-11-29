"""What the Session Controller needs from the machine (SDD 6.1).

``Backend`` is the boundary between the daemon's logic and the hardware. The
simulated backend (``fieldimager.sim``) and the device backend
(``fieldimager.daemon.hardware``, built on ``devices``, ``protection`` and
``imaging``) both implement it.
A backend only reports facts and performs actions; every decision (is this
TARGET acceptable, is this a violation) is made by ``policy`` and the
controller, so both backends share it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from fieldimager.core.model import (
    CheckGroup,
    DeviceInfo,
    HealthSample,
    IntegrityResult,
    ProtectionState,
)
from fieldimager.core.states import Port


@dataclass(frozen=True)
class DeviceEvent:
    kind: str  # "added" or "removed"
    port: Port | None  # None: storage on a port that is not calibrated
    device: DeviceInfo


@dataclass(frozen=True)
class AcquisitionPlan:
    source: DeviceInfo
    target_dir: Path  # session folder on the mounted TARGET, built by the daemon
    base_name: str  # sanitized file name without extension
    image_format: str  # RAW or E01
    compression: str
    md5: bool
    block_size: int
    bad_sector_limit: int
    segment_bytes: int
    # E01 header fields (FR-008); validated by policy.apply_options.
    case: str = ""
    evidence: str = ""
    examiner: str = ""
    description: str = ""
    notes: str = ""


@dataclass
class Progress:
    phase: str  # reading, verifying, finalizing
    bytes: int
    total: int
    rate_bps: float
    bad_sectors: int = 0


@dataclass(frozen=True)
class ReadResult:
    files: tuple[str, ...]
    image_bytes: int
    sha256: str
    md5: str | None
    bad_sectors: int
    bad_ranges: tuple[tuple[int, int], ...] = ()
    segments: int = 1
    command: tuple[str, ...] = ()
    tool_output: tuple[str, ...] = ()  # last lines of ewfacquirestream (E01_TOOL_OUTPUT)
    tool_exit: int | None = None


@dataclass(frozen=True)
class VerifyResult:
    method: str
    sha256: str
    md5: str | None
    match: bool


@dataclass(frozen=True)
class CalibrationCapture:
    id_path: str
    controller: str
    link: str
    warning: str = ""
    extra: dict[str, str] = field(default_factory=dict)


class AcquisitionFailure(Exception):
    """Reading or writing cannot continue (SDD 8.2 ``ACQUISITION_ERROR``)."""

    def __init__(self, event: str, message: str, data: dict | None = None) -> None:
        super().__init__(message)
        self.event = event
        self.message = message
        self.data = data or {}


ProgressCallback = Callable[[Progress], None]


class Backend(Protocol):
    name: str
    events: asyncio.Queue[DeviceEvent]

    async def integrity(self) -> IntegrityResult: ...

    def calibrated(self) -> bool: ...

    async def precheck(self) -> list[CheckGroup]: ...

    def present(self, port: Port) -> DeviceInfo | None: ...

    async def check_protection(self, device: DeviceInfo) -> ProtectionState: ...

    async def target_free_bytes(self, device: DeviceInfo) -> int: ...

    async def repair_target(self, device: DeviceInfo) -> tuple[DeviceInfo, str]:
        """Run the file system checker on the authorized TARGET volume (FR-006E).

        Returns the device read again and the checker's last line; raises
        ``AcquisitionFailure`` when the volume is still not clean.
        """
        ...

    async def mount_target(self, device: DeviceInfo) -> Path: ...

    async def eject_target(self) -> None: ...

    async def acquire(
        self, plan: AcquisitionPlan, progress: ProgressCallback, abort: asyncio.Event
    ) -> ReadResult: ...

    async def verify(
        self,
        plan: AcquisitionPlan,
        read: ReadResult,
        progress: ProgressCallback,
        abort: asyncio.Event,
    ) -> VerifyResult: ...

    async def health(self) -> HealthSample: ...

    async def calibration_capture(self, role: Port) -> CalibrationCapture: ...

    async def calibration_save(self, captures: dict[Port, CalibrationCapture]) -> None: ...
