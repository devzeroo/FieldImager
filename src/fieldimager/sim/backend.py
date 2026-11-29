"""Simulated backend (SDD FR-022). Implements ``fieldimager.daemon.backend.Backend``."""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import math
import time
from pathlib import Path

from fieldimager import __version__
from fieldimager.core.model import (
    Check,
    CheckGroup,
    CheckStatus,
    DeviceInfo,
    HealthSample,
    IntegrityResult,
    ProtectionState,
)
from fieldimager.core.states import Port
from fieldimager.daemon.backend import (
    AcquisitionFailure,
    AcquisitionPlan,
    CalibrationCapture,
    DeviceEvent,
    Progress,
    ProgressCallback,
    ReadResult,
    VerifyResult,
)
from fieldimager.daemon.system import FakeSystem
from fieldimager.sim.scenario import Scenario, SimDevice

OK, WARN, FAIL = CheckStatus.OK, CheckStatus.WARN, CheckStatus.FAIL

ID_PATHS = {
    Port.SOURCE: "platform-xhci-hcd.0-usb-0:1:1.0",
    Port.TARGET: "platform-xhci-hcd.1-usb-0:1:1.0",
    None: "platform-xhci-hcd.1-usb-0:2:1.0",
}
TICK_S = 0.1


class SimBackend:
    name = "sim"

    def __init__(self, scenario: Scenario, work_dir: Path) -> None:
        self.scenario = scenario
        self.work_dir = Path(work_dir)
        self.events: asyncio.Queue[DeviceEvent] = asyncio.Queue()
        self._plugged: dict[Port | None, SimDevice] = {}
        self._nodes: dict[Port | None, str] = {}
        self._violation: str | None = None
        self._calibrated = scenario.calibrated
        self._next_node = 0
        self._mounted: Path | None = None
        self.temp_c = scenario.temp_c
        self.time_scale = scenario.time_scale
        self.nominal_read_bps = scenario.read_rate_mbps * 1e6
        self.nominal_verify_bps = scenario.verify_rate_mbps * 1e6
        self.system = FakeSystem()

    # -- simulation controls (sim_* commands and scenario steps) -------------------

    def devices(self) -> list[dict[str, str]]:
        return [
            {"id": d.id, "name": d.name, "size": str(d.info.size_bytes)}
            for d in self.scenario.devices
        ]

    def plugged(self) -> dict[str, str | None]:
        return {
            "SOURCE": _id(self._plugged.get(Port.SOURCE)),
            "TARGET": _id(self._plugged.get(Port.TARGET)),
            "OTHER": _id(self._plugged.get(None)),
        }

    def plug(self, port: Port | None, device_id: str) -> DeviceInfo:
        if port in self._plugged:
            raise ValueError(f"{port or 'OTHER'} port is busy")
        device = self.scenario.device(device_id)
        if any(d.id == device_id for d in self._plugged.values()):
            raise ValueError(f"{device_id} is already plugged in")
        node = f"/dev/sd{chr(ord('a') + self._next_node % 26)}"
        self._next_node += 1
        self._plugged[port] = device
        self._nodes[port] = node
        if port is Port.SOURCE:
            self._violation = None
        info = self._info(port)
        self.events.put_nowait(DeviceEvent("added", port, info))
        return info

    def unplug(self, port: Port | None) -> None:
        if port not in self._plugged:
            raise ValueError(f"nothing on the {port or 'OTHER'} port")
        info = self._info(port)
        del self._plugged[port]
        del self._nodes[port]
        if port is Port.SOURCE:
            self._violation = None
        if port is Port.TARGET:
            self._mounted = None
        self.events.put_nowait(DeviceEvent("removed", port, info))

    def violate(self, kind: str) -> None:
        if Port.SOURCE not in self._plugged:
            raise ValueError("no source to violate")
        self._violation = kind

    async def run_steps(self) -> None:
        start = time.monotonic()
        for step in self.scenario.steps:
            await asyncio.sleep(max(0.0, step.at - (time.monotonic() - start)))
            port = None if step.port == "OTHER" else Port(step.port) if step.port else None
            if step.action == "plug":
                self.plug(port, step.device)
            elif step.action == "unplug":
                self.unplug(port)
            else:
                self.violate(step.kind)

    # -- Backend --------------------------------------------------------------------

    async def integrity(self) -> IntegrityResult:
        s = self.scenario
        files_ok = s.integrity != "UNTRUSTED" or not s.integrity_file
        signature_ok = s.integrity != "UNTRUSTED" or bool(s.integrity_file)
        checks = (
            Check(
                "CHK-001",
                "Manifest signature",
                _ok(signature_ok),
                "Ed25519 valid" if signature_ok else "invalid",
            ),
            Check(
                "CHK-001", "Protected files", _ok(files_ok), "214/214" if files_ok else "213/214"
            ),
            Check("CHK-002", "Device seal", OK, "valid"),
        )
        details = {}
        if s.integrity_file:
            details = {
                "path": s.integrity_file,
                "expected": "3f9a0c27d14e8b65" + "0" * 48,
                "found": "b71c44e09a2f1d83" + "0" * 48,
            }
        reason = s.integrity_reason or (
            "A protected file does not match the signed release."
            if s.integrity == "UNTRUSTED"
            else ""
        )
        return IntegrityResult(s.integrity, __version__, checks, reason, details)

    def calibrated(self) -> bool:
        return self._calibrated

    async def precheck(self) -> list[CheckGroup]:
        s = self.scenario
        dev = s.integrity == "DEV"
        topo_ok = s.topology == "ok"
        src_free = Port.SOURCE not in self._plugged
        tgt_free = Port.TARGET not in self._plugged
        software = [
            Check("CHK-001", "Manifest signature", OK, "Ed25519 valid" if not dev else "dev build"),
            Check("CHK-001", "Protected files", OK, "214/214"),
            Check("CHK-002", "Device seal", OK, "valid"),
            Check("CHK-011", "E01 tools", OK, "ewf-tools 20140816"),
        ]
        if dev:
            software.append(Check("CHK-014", "Development mode", WARN, "unsigned", blocking=False))
        usb = [
            Check("CHK-003", "Read-only rule", OK, "loaded"),
            Check("CHK-004", "Automount", OK, "absent"),
            Check("CHK-005", "Forbidden services", OK, "0 active"),
            Check("CHK-006", "sg module", OK, "blocked"),
            Check("CHK-015", "Desktop mode", OK, "off"),
        ]
        ports = [
            Check(
                "CHK-008",
                "Calibrated topology",
                _ok(topo_ok),
                "matches" if topo_ok else "TARGET port not found",
            ),
            Check(
                "CHK-007",
                "SOURCE",
                _ok(src_free),
                "USB 3 · free" if src_free else "remove the media",
                "Remove the media and tap Retry.",
            ),
            Check(
                "CHK-007",
                "TARGET",
                _ok(tgt_free),
                "USB 3 · free" if tgt_free else "remove the media",
                "Remove the media and tap Retry.",
            ),
        ]
        power_ok = s.supply == "5 A" and not s.undervoltage
        temp_ok = self.temp_c < 70 and s.fan
        hardware = [
            Check(
                "CHK-012",
                "Power supply",
                OK if power_ok else WARN,
                s.supply if not s.undervoltage else "undervoltage",
                blocking=False,
            ),
            Check(
                "CHK-013",
                "Temperature",
                OK if temp_ok else WARN,
                f"{self.temp_c:.0f} °C" + ("" if s.fan else " · no fan"),
                blocking=False,
            ),
            Check("CHK-009", "Internal storage", OK, "52.1 GB free"),
        ]
        return [
            CheckGroup("software", "Software", "shield", tuple(software)),
            CheckGroup("usb", "USB protection", "lock", tuple(usb)),
            CheckGroup("ports", "Ports", "usb", tuple(ports)),
            CheckGroup("hardware", "Hardware and clock", "cpu", tuple(hardware)),
        ]

    def present(self, port: Port) -> DeviceInfo | None:
        return self._info(port) if port in self._plugged else None

    async def check_protection(self, device: DeviceInfo) -> ProtectionState:
        source = self._plugged.get(Port.SOURCE)
        if source is None:
            return ProtectionState(False, (), False, 0, identity_ok=False, on_source_port=False)
        parts = len(source.info.partitions)
        v = self._violation
        return ProtectionState(
            ro=v != "rw",
            parts_ro=tuple(v != "rw" for _ in range(parts)),
            mounted=v == "mount",
            holders=1 if v == "holder" else 0,
            identity_ok=v != "identity" and self._info(Port.SOURCE).identity() == device.identity(),
        )

    async def target_free_bytes(self, device: DeviceInfo) -> int:
        target = self._plugged.get(Port.TARGET)
        return target.free_bytes if target else 0

    async def repair_target(self, device: DeviceInfo) -> tuple[DeviceInfo, str]:
        target = self._plugged.get(Port.TARGET)
        if target is None:
            raise AcquisitionFailure("WRITE_ERROR", "the target is gone")
        parts = tuple(dataclasses.replace(p, dirty=False) for p in target.info.partitions)
        info = dataclasses.replace(target.info, partitions=parts, dirty=False)
        self._plugged[Port.TARGET] = dataclasses.replace(target, info=info)
        return self._info(Port.TARGET), "simulated repair: the file system was marked clean"

    async def mount_target(self, device: DeviceInfo) -> Path:
        target = self._plugged.get(Port.TARGET)
        if target is None:
            raise AcquisitionFailure("WRITE_ERROR", "the target is gone")
        path = self.work_dir / "targets" / target.id
        path.mkdir(parents=True, exist_ok=True)
        self._mounted = path
        return path

    async def eject_target(self) -> None:
        self._mounted = None

    async def acquire(
        self, plan: AcquisitionPlan, progress: ProgressCallback, abort: asyncio.Event
    ) -> ReadResult:
        s = self.scenario
        source = self._plugged.get(Port.SOURCE)
        if source is None:
            raise AcquisitionFailure("ACQ_ERROR", "the source is gone")
        total = plan.source.size_bytes
        rate = s.read_rate_mbps * 1e6
        done = 0
        bad = 0
        bad_ranges: list[tuple[int, int]] = []
        pending = sorted(source.bad_sectors)
        sector = plan.source.logical_sector
        # The note stands in for the image file, so an early stop leaves a partial file.
        name = plan.base_name + (".E01" if plan.image_format == "E01" else ".dd")
        plan.target_dir.mkdir(parents=True, exist_ok=True)
        note = plan.target_dir / f"{name}.SIMULATED.txt"
        note.write_text(
            "FieldImager simulation: no real image was written.\n"
            f"Source: {plan.source.model} {plan.source.serial} ({total} bytes)\n",
            encoding="utf-8",
        )
        tick = 0
        while done < total:
            if abort.is_set():
                raise asyncio.CancelledError
            await asyncio.sleep(TICK_S)
            tick += 1
            now_rate = rate * _wobble(tick)
            done = min(total, done + int(now_rate * TICK_S * s.time_scale))
            while pending and pending[0][0] * sector <= done:
                lba, count = pending.pop(0)
                bad += count
                bad_ranges.append((lba, count))
                if bad > plan.bad_sector_limit:
                    raise AcquisitionFailure(
                        "READ_ERROR_RANGE",
                        f"{bad} unreadable sectors, more than the limit of {plan.bad_sector_limit}",
                        {"lba": lba, "count": count, "total": bad},
                    )
            if 0 <= s.write_error_at <= done / total:
                raise AcquisitionFailure("WRITE_ERROR", "the target refused a write (simulated)")
            progress(Progress("reading", done, total, now_rate, bad))
        seed = f"{plan.source.serial}:{total}".encode()
        segments = 1 if plan.image_format == "RAW" else max(1, -(-total // plan.segment_bytes))
        return ReadResult(
            files=(note.name,),
            image_bytes=total if plan.image_format == "RAW" else int(total * 0.62),
            sha256=hashlib.sha256(seed).hexdigest(),
            md5=hashlib.md5(seed, usedforsecurity=False).hexdigest() if plan.md5 else None,
            bad_sectors=bad,
            bad_ranges=tuple(bad_ranges),
            segments=segments,
            command=("ewfacquirestream", "(simulated)") if plan.image_format == "E01" else (),
        )

    async def verify(
        self,
        plan: AcquisitionPlan,
        read: ReadResult,
        progress: ProgressCallback,
        abort: asyncio.Event,
    ) -> VerifyResult:
        s = self.scenario
        total = plan.source.size_bytes
        rate = s.verify_rate_mbps * 1e6
        done = 0
        # The note stands in for the image file, so an early stop leaves a partial file.
        name = plan.base_name + (".E01" if plan.image_format == "E01" else ".dd")
        plan.target_dir.mkdir(parents=True, exist_ok=True)
        note = plan.target_dir / f"{name}.SIMULATED.txt"
        note.write_text(
            "FieldImager simulation: no real image was written.\n"
            f"Source: {plan.source.model} {plan.source.serial} ({total} bytes)\n",
            encoding="utf-8",
        )
        tick = 0
        while done < total:
            if abort.is_set():
                raise asyncio.CancelledError
            await asyncio.sleep(TICK_S)
            tick += 1
            now_rate = rate * _wobble(tick)
            done = min(total, done + int(now_rate * TICK_S * s.time_scale))
            progress(Progress("verifying", done, total, rate, read.bad_sectors))
        sha = read.sha256
        if s.verify_mismatch:
            sha = hashlib.sha256(b"mismatch" + sha.encode()).hexdigest()
        method = "ewfverify" if plan.image_format == "E01" else "re-read"
        return VerifyResult(method, sha, read.md5, sha == read.sha256)

    async def health(self) -> HealthSample:
        s = self.scenario
        return HealthSample(
            temp_c=self.temp_c,
            undervoltage=s.undervoltage,
            throttled=False,
            supply=s.supply,
            fan=s.fan,
        )

    async def calibration_capture(self, role: Port) -> CalibrationCapture:
        if role not in self._plugged:
            raise ValueError(f"Plug a USB stick into the {role} port first.")
        controller = "xhci-hcd.0 · usb2/2-1" if role is Port.SOURCE else "xhci-hcd.1 · usb4/4-1"
        return CalibrationCapture(ID_PATHS[role], controller, "USB 3 · 5 Gbps")

    async def calibration_save(self, captures: dict[Port, CalibrationCapture]) -> None:
        if set(captures) != {Port.SOURCE, Port.TARGET}:
            raise ValueError("both ports must be captured")
        self._calibrated = True

    # -- internals ------------------------------------------------------------------

    def _info(self, port: Port | None) -> DeviceInfo:
        device = self._plugged[port]
        node = self._nodes[port]
        letter = node[-1]
        parts = tuple(
            dataclasses.replace(p, name=f"sd{letter}{i}")
            for i, p in enumerate(device.info.partitions, start=1)
        )
        return dataclasses.replace(device.info, node=node, id_path=ID_PATHS[port], partitions=parts)


def _wobble(tick: int) -> float:
    """Deterministic speed variation (about ±6 %) so the S6 chart looks like a real drive."""
    return 1.0 + 0.04 * math.sin(tick * 0.37) + 0.02 * math.sin(tick * 1.91)


def _ok(flag: bool) -> CheckStatus:
    return OK if flag else FAIL


def _id(device: SimDevice | None) -> str | None:
    return device.id if device else None
