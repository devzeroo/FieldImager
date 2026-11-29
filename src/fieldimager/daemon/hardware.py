"""The device backend: real USB storage, protection, imaging and health (SDD 6.1, M2 to M4).

It implements ``fieldimager.daemon.backend.Backend`` with the Device Manager,
the Protection Engine, the Imaging Engine, the health monitor and the
integrity service. Decisions stay in ``policy`` and the controller.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fieldimager.core.config import Config
from fieldimager.core.model import (
    Check,
    CheckGroup,
    CheckStatus,
    DeviceInfo,
    HealthSample,
    IntegrityResult,
    Partition,
    ProtectionState,
)
from fieldimager.core.paths import HostPaths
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
from fieldimager.daemon.syscheck import SystemChecks
from fieldimager.daemon.system import HostSystem, SystemControl
from fieldimager.devices import blkid
from fieldimager.devices.calibration import (
    DeviceFile,
    PortSpec,
    load_device_file,
    save_device_file,
)
from fieldimager.devices.manager import DeviceManager
from fieldimager.devices.sysfs import Disk, Identity, identity, peer_device_path, root_port_dir
from fieldimager.health.pi import PiHealth
from fieldimager.imaging import sinks
from fieldimager.imaging.pipeline import (
    Aborted,
    RateMeter,
    ReadLimitExceeded,
    ReadStats,
    SinkError,
    SourceReader,
    hash_file,
    run_pipeline,
)
from fieldimager.integrity.manifest import write_seal
from fieldimager.integrity.service import evaluate, read_result
from fieldimager.protection import blockdev, target
from fieldimager.protection.source import check_source

log = logging.getLogger("fieldimagerd.hardware")

OK, WARN, FAIL = CheckStatus.OK, CheckStatus.WARN, CheckStatus.FAIL
_RANK = {"TRUSTED": 0, "DEV": 1, "UNTRUSTED": 2}


class HardwareBackend:
    name = "device"
    time_scale = 1.0

    def __init__(
        self,
        paths: HostPaths,
        config: Config,
        *,
        manager: DeviceManager | None = None,
        checks: SystemChecks | None = None,
        health: PiHealth | None = None,
        require_service_result: bool = True,
        integrity_fn=evaluate,
        set_ro=blockdev.set_ro,
        get_ro=blockdev.get_ro,
        system: SystemControl | None = None,
    ) -> None:
        self.paths = paths
        self.system: SystemControl = system or HostSystem(paths)
        self.config = config
        self.device_file: DeviceFile = load_device_file(paths.device_json)
        self.manager = manager or DeviceManager(paths, self.device_file, set_ro=set_ro)
        self.manager.device_file = self.device_file
        self.checks = checks or SystemChecks(paths)
        self.pi = health or PiHealth(paths)
        self.require_service_result = require_service_result
        self.integrity_fn = integrity_fn
        self.set_ro = set_ro
        self.get_ro = get_ro
        self.events: asyncio.Queue[DeviceEvent] = self.manager.events
        self._watched: dict[str, tuple[Disk, Identity]] = {}
        #: (disk node, partition node, device names) of the TARGET granted RW.
        self._target: tuple[str, str, set[str]] | None = None
        self._captures: dict[Port, CalibrationCapture] = {}
        self._e01_version = ""
        self._last_integrity: IntegrityResult | None = None
        self.last_sink: Any = None

    # -- lifecycle -------------------------------------------------------------------------

    async def run(self) -> None:
        self._e01_version = await asyncio.to_thread(
            sinks.tool_version, str(self.paths.at(sinks.EWFACQUIRESTREAM))
        )
        await self.manager.run()

    def pin_hash(self) -> str | None:
        return self.device_file.admin_pin or None

    # -- integrity (FR-013 to FR-016) ------------------------------------------------------

    async def integrity(self) -> IntegrityResult:
        result = await asyncio.to_thread(self.integrity_fn, self.paths)
        if self.require_service_result:
            service = read_result(self.paths)
            if service is None:
                result = IntegrityResult(
                    "UNTRUSTED",
                    result.version,
                    result.checks,
                    "The integrity service did not run before the daemon.",
                    dict(result.details),
                )
            elif _RANK.get(service.get("status", ""), 2) > _RANK.get(result.status, 2):
                result = IntegrityResult(
                    "UNTRUSTED" if service.get("status") == "UNTRUSTED" else result.status,
                    result.version,
                    result.checks,
                    service.get("reason") or "The integrity service reported a problem at boot.",
                    {**result.details, **(service.get("details") or {})},
                )
        self._last_integrity = result
        return result

    def baseline(self) -> dict[str, Any]:
        result = self._last_integrity
        details = result.details if result else {}
        return {
            "mode": result.status if result else "",
            "integrity": result.status if result else "",
            "manifest_sha256": details.get("manifest_sha256", ""),
            "manifest_version": details.get("manifest_version", ""),
            "seal_sha256": details.get("seal_sha256", ""),
            "e01_tools": self._e01_version,
        }

    def baseline_files(self) -> list[Path]:
        """Manifest (and signature) copied into the session package (17.1)."""
        if self.paths.release_manifest.exists():
            return [self.paths.release_manifest, self.paths.release_signature]
        return [self.paths.local_manifest] if self.paths.local_manifest.exists() else []

    # -- calibration and pre-check -----------------------------------------------------------

    def calibrated(self) -> bool:
        return self.device_file.calibrated

    async def precheck(self) -> list[CheckGroup]:
        return await asyncio.to_thread(self._precheck)

    def _precheck(self) -> list[CheckGroup]:
        c = self.checks
        integrity = self._last_integrity or self.integrity_fn(self.paths)
        software = [*integrity.checks, c.e01_tools(self._e01_version)]
        usb = [c.ro_rule(), c.automount(), c.forbidden(), c.sg_module(), c.desktop_mode()]
        topo_ok, topo_text = self._topology()
        ports = [
            Check("CHK-008", "Calibrated topology", OK if topo_ok else FAIL, topo_text),
            self._port_free(Port.SOURCE),
            self._port_free(Port.TARGET),
        ]
        temp = self.pi.temperature_c()
        power = self.pi.power()
        if power.undervoltage or power.undervoltage_seen:
            supply = Check("CHK-012", "Power supply", WARN, "undervoltage", blocking=False)
        elif power.five_amp:
            supply = Check("CHK-012", "Power supply", OK, "5 A", blocking=False)
        elif power.usb_max_current_forced:
            supply = Check(
                "CHK-012",
                "Power supply",
                WARN,
                f"{power.supply_text()} · USB current limit forced",
                blocking=False,
            )
        else:
            supply = Check("CHK-012", "Power supply", WARN, power.supply_text(), blocking=False)
        fan = self.pi.fan_ok(temp)
        hot = temp >= 70 or power.throttled_now
        thermal = Check(
            "CHK-013",
            "Temperature",
            WARN if hot or not fan else OK,
            f"{temp:.0f} °C" + ("" if fan else " · no fan"),
            blocking=False,
        )
        hardware = [supply, thermal, c.internal_storage()]
        return [
            CheckGroup("software", "Software", "shield", tuple(software)),
            CheckGroup("usb", "USB protection", "lock", tuple(usb)),
            CheckGroup("ports", "Ports", "usb", tuple(ports)),
            CheckGroup("hardware", "Hardware and clock", "cpu", tuple(hardware)),
        ]

    def _topology(self) -> tuple[bool, str]:
        if not self.device_file.calibrated:
            return False, "not calibrated"
        for port, spec in self.device_file.ports.items():
            for path in spec.paths():
                port_dir = root_port_dir(self.paths, path)
                if port_dir is None or not port_dir.is_dir():
                    return False, f"{port.value} port not found"
        return True, "matches"

    def _port_free(self, port: Port) -> Check:
        free = self.manager.present(port) is None
        return Check(
            "CHK-007",
            port.value,
            OK if free else FAIL,
            "USB 3 · free" if free else "remove the media",
            "Remove the media and tap Retry.",
        )

    # -- devices --------------------------------------------------------------------------

    def present(self, port: Port) -> DeviceInfo | None:
        return self.manager.present(port)

    def _known_disk(self, device: DeviceInfo) -> Disk | None:
        for item in self.manager.known.values():
            if item.info.node == device.node:
                return item.disk
        return None

    async def check_protection(self, device: DeviceInfo) -> ProtectionState:
        return await asyncio.to_thread(self._check_protection, device)

    def _check_protection(self, device: DeviceInfo) -> ProtectionState:
        watched = self._watched.get(device.node)
        if watched is None:
            disk = self._known_disk(device)
            if disk is None:
                return ProtectionState(False, (), False, 0, identity_ok=False, on_source_port=False)
            watched = (disk, identity(self.paths, disk))
            self._watched = {device.node: watched}
        disk, ident = watched

        def on_source(current: Disk) -> bool:
            return self.manager.classify(current)[0] is Port.SOURCE

        return check_source(self.paths, disk, ident, on_source, self.get_ro)

    # -- TARGET ---------------------------------------------------------------------------

    def _authorized_volume(self, device: DeviceInfo, allow_dirty: bool = False) -> Partition | None:
        label = self.config.target.authorized_label
        volumes = list(device.partitions) or (
            [
                Partition(
                    device.node.rsplit("/", 1)[-1],
                    device.size_bytes,
                    device.fs,
                    device.label,
                    device.dirty,
                )
            ]
            if device.fs
            else []
        )
        labeled = [v for v in volumes if v.label == label]
        if len(labeled) != 1:
            return None
        volume = labeled[0]
        if volume.fs not in self.config.target.allowed_filesystems:
            return None
        if volume.dirty and not allow_dirty:
            return None
        return volume

    async def target_free_bytes(self, device: DeviceInfo) -> int:
        volume = self._authorized_volume(device)
        if volume is None:
            return 0
        node = str(self.paths.at(f"/dev/{volume.name}"))
        try:
            return await asyncio.to_thread(
                target.probe_free_bytes, node, volume.fs, self.paths.probe_mount
            )
        except (OSError, target.TargetError) as exc:
            log.warning("free space probe of %s failed: %s", node, exc)
            return 0

    async def repair_target(self, device: DeviceInfo) -> tuple[DeviceInfo, str]:
        volume = self._authorized_volume(device, allow_dirty=True)
        if volume is None or not volume.dirty:
            raise AcquisitionFailure("WRITE_ERROR", "no labeled volume to repair")
        disk_node = str(self.paths.at(device.node))
        part_node = str(self.paths.at(f"/dev/{volume.name}"))
        names = {device.node, f"/dev/{volume.name}"}
        self.manager.rw_allowed |= names
        try:
            last = await asyncio.to_thread(
                target.repair, disk_node, part_node, volume.fs, self.set_ro
            )
        except target.TargetError as exc:
            raise AcquisitionFailure("WRITE_ERROR", str(exc)) from None
        finally:
            self.manager.rw_allowed -= names
        dirty = await asyncio.to_thread(blkid.is_dirty, part_node, volume.fs)
        fixed = dataclasses.replace(volume, dirty=dirty)
        if device.partitions:
            parts = tuple(fixed if p.name == volume.name else p for p in device.partitions)
            device = dataclasses.replace(device, partitions=parts)
        else:
            device = dataclasses.replace(device, dirty=dirty)
        if dirty:
            raise AcquisitionFailure("WRITE_ERROR", f"still marked dirty after the check: {last}")
        return device, last

    async def mount_target(self, device: DeviceInfo) -> Path:
        volume = self._authorized_volume(device)
        if volume is None:
            raise AcquisitionFailure("WRITE_ERROR", "no authorized partition on the target")
        disk_node = str(self.paths.at(device.node))
        part_node = str(self.paths.at(f"/dev/{volume.name}"))
        names = {device.node, f"/dev/{volume.name}"}
        self.manager.rw_allowed |= names
        try:
            where = await asyncio.to_thread(
                target.grant_and_mount,
                disk_node,
                part_node,
                volume.fs,
                self.paths.target_mount,
                self.set_ro,
            )
        except target.TargetError as exc:
            self.manager.rw_allowed -= names
            raise AcquisitionFailure(
                "WRITE_ERROR", f"the target could not be mounted: {exc}"
            ) from None
        self._target = (disk_node, part_node, names)
        return where

    async def eject_target(self) -> None:
        if self._target is None:
            return
        disk_node, part_node, names = self._target
        self._target = None
        await asyncio.to_thread(
            target.release, disk_node, part_node, self.paths.target_mount, self.set_ro
        )
        self.manager.rw_allowed -= names

    # -- acquisition (FR-007 to FR-010A) -----------------------------------------------------

    def _sink(self, plan: AcquisitionPlan):
        if plan.image_format == "E01":
            return sinks.E01Sink(
                plan.target_dir,
                plan.base_name,
                sinks.E01Options(
                    case=plan.case,
                    evidence=plan.evidence,
                    examiner=plan.examiner,
                    description=plan.description,
                    notes=plan.notes,
                    compression=plan.compression,
                    segment_bytes=plan.segment_bytes,
                    total_bytes=plan.source.size_bytes,
                    sector=plan.source.logical_sector,
                ),
                binary=str(self.paths.at(sinks.EWFACQUIRESTREAM)),
            )
        return sinks.RawSink(plan.target_dir, plan.base_name)

    def command_for(self, plan: AcquisitionPlan) -> list[str]:
        sink = self._sink(plan)
        return sink.argv() if isinstance(sink, sinks.E01Sink) else []

    async def acquire(
        self, plan: AcquisitionPlan, progress: ProgressCallback, abort: asyncio.Event
    ) -> ReadResult:
        loop = asyncio.get_running_loop()
        stop = threading.Event()
        total = plan.source.size_bytes
        reader_stats = ReadStats()
        reader = SourceReader(
            str(self.paths.at(plan.source.node)),
            total,
            plan.source.logical_sector,
            plan.block_size,
            plan.bad_sector_limit,
            reader_stats,
        )
        sink = self._sink(plan)
        self.last_sink = sink

        def report(done: int, rate: float, bad: int) -> None:
            loop.call_soon_threadsafe(progress, Progress("reading", done, total, rate, bad))

        def work():
            return run_pipeline(reader, sink, plan.md5, stop, report)

        try:
            hashes, files = await self._in_thread(work, abort, stop)
        except Aborted:
            raise asyncio.CancelledError from None
        except ReadLimitExceeded as exc:
            raise AcquisitionFailure(
                "READ_ERROR_RANGE",
                str(exc),
                {"lba": exc.lba, "count": exc.count, "total": exc.bad},
            ) from None
        except SinkError as exc:
            data = {"output": list(getattr(sink, "output", []))[-5:]}
            raise AcquisitionFailure("WRITE_ERROR", str(exc), data) from None
        except OSError as exc:
            raise AcquisitionFailure(
                "ACQ_ERROR", f"reading the source failed: {exc.strerror}"
            ) from None
        sizes = sum(Path(f).stat().st_size for f in files)
        e01 = isinstance(sink, sinks.E01Sink)
        return ReadResult(
            files=tuple(Path(f).name for f in files),
            image_bytes=sizes,
            sha256=hashes.sha256,
            md5=hashes.md5,
            bad_sectors=reader_stats.bad_sectors,
            bad_ranges=tuple(reader_stats.bad_ranges),
            segments=len(files),
            command=tuple(sink.argv()) if e01 else (),
            tool_output=tuple(list(sink.output)[-20:]) if e01 else (),
            tool_exit=sink.returncode if e01 else None,
        )

    async def verify(
        self,
        plan: AcquisitionPlan,
        read: ReadResult,
        progress: ProgressCallback,
        abort: asyncio.Event,
    ) -> VerifyResult:
        loop = asyncio.get_running_loop()
        stop = threading.Event()
        total = plan.source.size_bytes
        files = [str(plan.target_dir / name) for name in read.files]

        def report(done: int, rate: float, _bad: int) -> None:
            loop.call_soon_threadsafe(
                progress, Progress("verifying", min(done, total), total, rate, read.bad_sectors)
            )

        if plan.image_format == "E01":
            meter = RateMeter()

            def on_percent(pct: int) -> None:
                done = total * pct // 100
                report(done, meter.add(time.monotonic(), done), 0)

            def work():
                for path in files:
                    _drop_cache(path)
                return sinks.ewfverify(
                    Path(files[0]), stop, on_percent, binary=str(self.paths.at(sinks.EWFVERIFY))
                )

            try:
                result = await self._in_thread(work, abort, stop)
            except Aborted:
                raise asyncio.CancelledError from None
            report(total, 0.0, 0)
            sha = result.get("SHA256", "calculated")
            md5_calc = result.get("MD5", "calculated")
            md5_stored = result.get("MD5", "stored")
            match = (
                result.returncode == 0
                and sha == read.sha256
                and (not md5_stored or md5_stored == md5_calc)
                and (read.md5 is None or md5_calc == read.md5)
            )
            return VerifyResult("ewfverify", sha, md5_calc or None, match)

        def raw_work():
            return hash_file(files, total, plan.md5, stop, report)

        try:
            hashes = await self._in_thread(raw_work, abort, stop)
        except Aborted:
            raise asyncio.CancelledError from None
        except OSError as exc:
            raise AcquisitionFailure(
                "WRITE_ERROR", f"re-reading the image failed: {exc.strerror}"
            ) from None
        size_ok = sum(Path(f).stat().st_size for f in files) == total
        match = (
            size_ok
            and hashes.sha256 == read.sha256
            and (read.md5 is None or hashes.md5 == read.md5)
        )
        return VerifyResult("re-read", hashes.sha256, hashes.md5, match)

    async def _in_thread(self, fn, abort: asyncio.Event, stop: threading.Event):
        """Run ``fn`` in a thread; abort or cancellation stops it and waits for it to finish."""
        future = asyncio.get_running_loop().run_in_executor(None, fn)

        async def mirror() -> None:
            await abort.wait()
            stop.set()

        watcher = asyncio.create_task(mirror())
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            stop.set()
            with contextlib.suppress(BaseException):
                await future  # let the sink rename its partial files before the controller looks
            raise
        finally:
            watcher.cancel()

    # -- health (FR-020) -------------------------------------------------------------------

    async def health(self) -> HealthSample:
        return await asyncio.to_thread(self.pi.sample)

    # -- calibration (FR-001A) ---------------------------------------------------------------

    async def calibration_capture(self, role: Port) -> CalibrationCapture:
        if role is Port.SOURCE:
            self._captures.clear()
        taken = {c.extra.get("device", "") for c in self._captures.values()}
        candidates = [
            item
            for item in self.manager.storage()
            if item.disk.usb is not None
            and item.disk.usb.root_port
            and item.disk.usb.device not in taken
        ]
        if not candidates:
            other = " (or move the first stick there)" if role is Port.TARGET else ""
            raise ValueError(f"Plug a USB stick into the {role.value} port first{other}.")
        if len(candidates) > 1:
            raise ValueError(
                f"Leave only one new USB stick plugged in: the one in the {role.value} port."
            )
        disk = candidates[0].disk
        usb = disk.usb
        assert usb is not None  # noqa: S101 - filtered above
        peer = peer_device_path(self.paths, usb.device)
        if not peer:
            raise ValueError(
                "This port has no USB 3 pair (USB 2 only). Use one of the blue USB 3 ports."
            )
        if self._bus_speed(usb.device) >= self._bus_speed(peer):
            usb3, usb2 = usb.device, peer
        else:
            usb3, usb2 = peer, usb.device
        ident = identity(self.paths, disk)
        warning = (
            "This stick linked at USB 2 speed (it is probably a USB 2 stick). "
            "The port was recorded with its USB 3 pair, so calibration is fine."
            if usb.usb2_link
            else ""
        )
        capture = CalibrationCapture(
            id_path=ident.id_path or usb.device,
            controller=f"{usb.controller} · port {usb.device.rsplit('/', 1)[-1]}",
            link=usb.link,
            warning=warning,
            extra={"device": usb.device, "usb3": usb3, "usb2": usb2, "controller": usb.controller},
        )
        self._captures[role] = capture
        return capture

    def _bus_speed(self, usb_device: str) -> int:
        hub = self.paths.at(usb_device).parent
        try:
            return int(float((hub / "speed").read_text().strip()))
        except (OSError, ValueError):
            return 0

    async def calibration_save(self, captures: dict[Port, CalibrationCapture]) -> None:
        if set(captures) != {Port.SOURCE, Port.TARGET}:
            raise ValueError("both ports must be captured")
        ports = {
            role: PortSpec(
                controller=c.extra.get("controller", ""),
                id_path=c.id_path,
                usb3=c.extra.get("usb3", ""),
                usb2=c.extra.get("usb2", ""),
            )
            for role, c in captures.items()
        }
        if set(ports[Port.SOURCE].paths()) & set(ports[Port.TARGET].paths()):
            raise ValueError("SOURCE and TARGET must be different connectors")
        device = DeviceFile(
            ports,
            admin_pin=self.device_file.admin_pin,
            calibrated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        await asyncio.to_thread(save_device_file, self.paths.device_json, device)
        await asyncio.to_thread(write_seal, self.paths)
        self.device_file = device
        self.manager.reload(device)
        self._captures.clear()

    # -- power -------------------------------------------------------------------------------

    async def power(self, action: str) -> None:
        verb = "reboot" if action == "reboot" else "poweroff"
        await asyncio.sleep(1.0)
        with contextlib.suppress(OSError):
            subprocess.Popen(  # noqa: S603 - fixed binary, list arguments
                ["/usr/bin/systemctl", verb], close_fds=True
            )


def _drop_cache(path: str) -> None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return
    try:
        os.fdatasync(fd)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    except OSError:
        pass
    finally:
        os.close(fd)
