"""Session Controller (SDD 6.1, 8, 10.3).

The controller owns the state machine, the current session and its audit log.
It reacts to commands from the UI and to device events from the backend,
applies ``policy``, and publishes every change as a protocol topic.

Session logs. A session log is closed (and anchored) as soon as the session
reaches an outcome: completed, aborted, acquisition error or protection
fault. The next log opens straight away and records everything until its
own outcome, so every event the daemon writes is in some chained log.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import shutil
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from fieldimager import __version__
from fieldimager.audit.chain import group_hex
from fieldimager.audit.events import Severity
from fieldimager.audit.log import Anchor, AuditLog, anchor_path_for
from fieldimager.core.clock import Clock, format_ts
from fieldimager.core.config import Config
from fieldimager.core.errors import AuditError
from fieldimager.core.ids import new_ulid, session_dir_name
from fieldimager.core.model import (
    Check,
    CheckGroup,
    CheckStatus,
    DeviceInfo,
    IntegrityResult,
    ProtectionState,
)
from fieldimager.core.pin import PinGuard
from fieldimager.core.protocol import CommandError, ErrorCode
from fieldimager.core.states import Port, State
from fieldimager.daemon import policy
from fieldimager.daemon.backend import (
    AcquisitionFailure,
    AcquisitionPlan,
    Backend,
    CalibrationCapture,
    DeviceEvent,
    Progress,
    ReadResult,
    VerifyResult,
)
from fieldimager.daemon.machine import (
    ACQUISITION_STARTED,
    FAULT_STATES,
    SOURCE_PRESENT_BEFORE_ACQUISITION,
    Machine,
    Trigger,
)
from fieldimager.daemon.system import (
    RELEASE_TAG,
    SystemActionError,
    SystemControl,
    UpdateInfo,
    offset_label,
    parse_local,
    zones,
)
from fieldimager.report.session import write_report

log = logging.getLogger("fieldimagerd")

#: States where the date, time and time zone may change: no session in progress (FR-024).
CLOCK_STATES = frozenset(
    {
        State.PRECHECK,
        State.WAIT_SOURCE,
        State.NOT_CALIBRATED,
        State.TOPOLOGY_MISMATCH,
        State.ADMIN,
        State.EJECTED,
    }
)


def host_info() -> dict[str, str]:
    """OS, kernel and board for the report (17.2)."""
    info = {"kernel": os.uname().release, "os": "", "model": ""}
    with contextlib.suppress(OSError):
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("PRETTY_NAME="):
                info["os"] = line.split("=", 1)[1].strip('"')
    with contextlib.suppress(OSError):
        info["model"] = Path("/proc/device-tree/model").read_text(errors="replace").strip("\x00")
    return info


class InvariantError(RuntimeError):
    """An internal invariant was broken: a bug, never an operator error."""


S = State
T = Trigger
Publish = Callable[[str, Any], None]

MONITORED = SOURCE_PRESENT_BEFORE_ACQUISITION | ACQUISITION_STARTED | {S.EJECTED}
PROGRESS_EVERY_S = 0.25
DEFAULT_READ_BPS = 68e6
DEFAULT_VERIFY_BPS = 140e6
CHECKPOINT_PERCENT = 5
TAIL = 8
HISTORY = 60  # speed samples shown on S6
HISTORY_EVERY_S = 10.0  # one sample every 10 s of acquisition time: the chart spans 10 min


@dataclass
class SourceSlot:
    info: DeviceInfo
    checks: list[Check] = field(default_factory=list)
    protection: ProtectionState | None = None
    status: str = "validating"  # validating, protected, fault
    identity_event: int = 0
    last_check: float = 0.0  # epoch seconds
    checks_ok: int = 0
    checks_total: int = 0
    violations: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "info": self.info.to_dict(),
            "checks": [c.to_dict() for c in self.checks],
            "protection": self.protection.to_dict() if self.protection else None,
            "status": self.status,
        }


@dataclass
class TargetSlot:
    info: DeviceInfo
    status: str = "validating"  # validating, repairing, authorized, rejected, writing, ejected
    decision: policy.TargetDecision | None = None
    mount_dir: Path | None = None
    written: int = 0
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = self.decision
        return {
            "info": self.info.to_dict(),
            "status": self.status,
            "checks": [c.to_dict() for c in d.checks] if d else [],
            "fix": list(d.fix) if d else [],
            "required_bytes": d.required_bytes if d else 0,
            "free_bytes": d.free_bytes if d else 0,
            "partition": d.partition if d else "",
            "repairable": bool(d and d.repairable and self.status == "rejected"),
            "written_bytes": self.written,
            "note": self.note,
            "mount_options": "nosuid,nodev,noexec" if self.status != "rejected" else "",
        }


@dataclass
class Session:
    id: str
    dir: Path
    log: AuditLog
    opened: datetime


class Controller:
    def __init__(
        self,
        backend: Backend,
        config: Config,
        clock: Clock,
        state_dir: Path,
        *,
        pin_hash: str | None = None,
        sim: Any = None,
        publish: Publish | None = None,
    ) -> None:
        self.backend = backend
        self.config = config
        self.clock = clock
        self.state_dir = Path(state_dir)
        self.sim = sim
        self._publish_fn: Publish = publish or (lambda topic, data: None)
        self.machine = Machine()
        self.since = clock.now()
        self.session: Session | None = None
        self.integrity: IntegrityResult | None = None
        self.check_groups: list[CheckGroup] = []
        self.clock_confirmed: datetime | None = None
        self.source: SourceSlot | None = None
        self.target: TargetSlot | None = None
        self.options = policy.Options()
        self.options_time: datetime | None = None
        self.progress: dict[str, Any] | None = None
        self.result: dict[str, Any] | None = None
        self.fault: dict[str, Any] | None = None
        self.health: dict[str, Any] | None = None
        self.alert: dict[str, Any] | None = None
        self.admin: dict[str, Any] = {"logged_in": False, "calibration": None, "error": ""}
        self.tail: deque[dict[str, Any]] = deque(maxlen=TAIL)
        self.pin = PinGuard(pin_hash) if pin_hash else None
        self.system: SystemControl | None = getattr(backend, "system", None)
        self.wifi: dict[str, Any] | None = None  # admin Wi-Fi panel (FR-025)
        self.update: dict[str, Any] | None = None  # admin update panel (FR-026)
        self._update_info: UpdateInfo | None = None
        self._lock = asyncio.Lock()
        self._tasks: list[asyncio.Task[Any]] = []
        self._acq_task: asyncio.Task[Any] | None = None
        self._abort = asyncio.Event()
        self._summary_at = 0.0
        self._last_progress_pub = 0.0
        self._last_checkpoint = 0
        self._health_warned = False
        self._history: deque[float] = deque(maxlen=HISTORY)
        self._history_at = 0.0
        self._acq_started_mono = 0.0
        self._stopping = False
        self._plan_current: AcquisitionPlan | None = None
        self._read: ReadResult | None = None
        self._read_s = 0.0
        self._health_summary: dict[str, Any] = {"max_temp_c": 0.0, "warnings": 0}
        self.commands: dict[str, tuple[frozenset[State] | None, Callable[..., Awaitable[Any]]]] = {
            "hello": (None, self.cmd_hello),
            "rerun_precheck": (frozenset({S.PRECHECK}), self.cmd_rerun_precheck),
            "confirm_clock": (frozenset({S.PRECHECK}), self.cmd_confirm_clock),
            "set_options": (frozenset({S.ACQUISITION_OPTIONS}), self.cmd_set_options),
            "review": (frozenset({S.ACQUISITION_OPTIONS}), self.cmd_review),
            "back": (frozenset({S.READY_TO_ACQUIRE}), self.cmd_back),
            "start_acquisition": (frozenset({S.READY_TO_ACQUIRE}), self.cmd_start),
            "abort": (frozenset({S.ACQUIRING, S.VERIFYING}), self.cmd_abort),
            "acknowledge_fault": (FAULT_STATES, self.cmd_acknowledge),
            "repair_target": (frozenset({S.TARGET_REJECTED}), self.cmd_repair_target),
            "eject_target": (
                frozenset(
                    {
                        S.COMPLETED,
                        S.ABORTED,
                        S.ACQUISITION_ERROR,
                        S.ACQUISITION_OPTIONS,
                        S.READY_TO_ACQUIRE,
                    }
                ),
                self.cmd_eject,
            ),
            "new_session": (
                frozenset({S.EJECTED, S.ABORTED, S.ACQUISITION_ERROR}),
                self.cmd_new_session,
            ),
            "admin_login": (
                frozenset({S.PRECHECK, S.WAIT_SOURCE, S.NOT_CALIBRATED, S.TOPOLOGY_MISMATCH}),
                self.cmd_admin_login,
            ),
            "admin_exit": (frozenset({S.ADMIN}), self.cmd_admin_exit),
            "calibrate_begin": (frozenset({S.ADMIN}), self.cmd_calibrate_begin),
            "calibrate_capture": (frozenset({S.ADMIN}), self.cmd_calibrate_capture),
            "calibrate_save": (frozenset({S.ADMIN}), self.cmd_calibrate_save),
            "calibrate_cancel": (frozenset({S.ADMIN}), self.cmd_calibrate_cancel),
            "clock_zones": (None, self.cmd_clock_zones),
            "set_clock": (CLOCK_STATES, self.cmd_set_clock),
            "wifi_scan": (frozenset({S.ADMIN}), self.cmd_wifi_scan),
            "wifi_connect": (frozenset({S.ADMIN}), self.cmd_wifi_connect),
            "wifi_off": (frozenset({S.ADMIN}), self.cmd_wifi_off),
            "update_check": (frozenset({S.ADMIN}), self.cmd_update_check),
            "update_start": (frozenset({S.ADMIN}), self.cmd_update_start),
            "shutdown": (frozenset({S.WAIT_SOURCE, S.EJECTED, S.ADMIN}), self.cmd_shutdown),
            "reboot": (frozenset({S.WAIT_SOURCE, S.EJECTED, S.ADMIN}), self.cmd_reboot),
            "sim_plug": (None, self.cmd_sim_plug),
            "sim_unplug": (None, self.cmd_sim_unplug),
            "sim_violate": (None, self.cmd_sim_violate),
            "sim_temperature": (None, self.cmd_sim_temperature),
        }

    @property
    def state(self) -> State:
        return self.machine.state

    # == lifecycle =====================================================================

    async def start(self) -> None:
        """Recover interrupted sessions, open a session, check integrity, run tasks."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        interrupted = self._recover_interrupted()
        self._open_session("daemon start")
        self._emit("DAEMON_START", data={"version": __version__, "backend": self.backend.name})
        for item in interrupted:
            self._emit("SESSION_INTERRUPTED", Severity.WARNING, item)
        if self.sim is not None:
            self._emit("DEV_MODE_ACTIVE", Severity.WARNING, {"mode": "simulation"})
        async with self._lock:
            await self._boot()
        self._tasks = [
            asyncio.create_task(self._device_loop(), name="devices"),
            asyncio.create_task(self._monitor_loop(), name="monitor"),
            asyncio.create_task(self._health_loop(), name="health"),
        ]
        if hasattr(self.backend, "run"):
            self._tasks.append(asyncio.create_task(self.backend.run(), name="backend"))
        if self.sim is not None and hasattr(self.sim, "run_steps"):
            self._tasks.append(asyncio.create_task(self.sim.run_steps(), name="scenario"))

    async def stop(self, reason: str = "shutdown") -> None:
        self._stopping = True
        if self._acq_task:
            await self._stop_acquisition()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if self.session and not self.session.log.closed:
            self._emit("SHUTDOWN_REQUESTED", data={"reason": reason})
            self._close_session("shutdown")

    async def _boot(self) -> None:
        self.integrity = await self.backend.integrity()
        result = self.integrity
        self._emit(
            "INTEGRITY_RESULT",
            Severity.INFO if result.trusted else Severity.CRITICAL,
            {"status": result.status, "version": result.version, "reason": result.reason},
        )
        self._publish("integrity", result.to_dict())
        await self._wifi_policy("boot")
        if not result.trusted:
            self._emit("INTEGRITY_FAILURE", Severity.CRITICAL, dict(result.details))
            seal = next((c for c in result.checks if c.id == "CHK-002" and c.failed), None)
            if seal is not None:
                self._emit("SEAL_FAILURE", Severity.CRITICAL, {"check": seal.value})
            await self._go(T.INTEGRITY_FAILED, result.reason or "integrity check failed")
        elif not self.backend.calibrated():
            await self._go(T.NOT_CALIBRATED, "device.json missing")
        else:
            self._emit("SEAL_VERIFIED")
            await self._go(T.INTEGRITY_OK, "integrity verified")

    # == sessions ======================================================================

    def _open_session(self, reason: str, previous: str | None = None) -> None:
        session_id = new_ulid(self.clock)
        directory = self.state_dir / "sessions" / session_id
        directory.mkdir(parents=True, mode=0o700)
        data: dict[str, Any] = {
            "version": __version__,
            "backend": self.backend.name,
            "reason": reason,
        }
        if previous:
            data["previous_session"] = previous
        audit = AuditLog.create(
            directory / "audit_log.jsonl", session_id, self.clock, data=data, state=self.state
        )
        self.session = Session(session_id, directory, audit, self.clock.now())
        self._tail_add(audit.seq, "SESSION_OPENED", Severity.INFO, reason)

    def _close_session(self, outcome: str, summary: dict[str, Any] | None = None) -> Anchor:
        if not (self.session is not None):  # invariant; raises even with python -O
            raise InvariantError("self.session is not None")
        data = {"outcome": outcome, **(summary or {})}
        anchor = self.session.log.close(data, state=self.state)
        self._tail_add(anchor.events, "SESSION_CLOSED", Severity.INFO, outcome)
        return anchor

    def _rotate_session(self, outcome: str, summary: dict[str, Any] | None = None) -> Anchor:
        """Close the current log at an outcome and open the next one."""
        if not (self.session is not None):  # invariant; raises even with python -O
            raise InvariantError("self.session is not None")
        previous = self.session
        anchor = self._close_session(outcome, summary)
        self._open_session(f"after {outcome}", previous=previous.id)
        return anchor

    def _recover_interrupted(self) -> list[dict[str, Any]]:
        """SDD 8.3 R-4: mark sessions left open by a crashed daemon."""
        found = []
        root = self.state_dir / "sessions"
        if not root.is_dir():
            return found
        for directory in sorted(root.iterdir()):
            path = directory / "audit_log.jsonl"
            if not path.is_file() or anchor_path_for(path).exists():
                continue
            item: dict[str, Any] = {"previous_session": directory.name}
            try:
                old = AuditLog.resume(path, self.clock)
                old.append("SESSION_INTERRUPTED", Severity.WARNING, {"reason": "daemon restart"})
                old.close({"outcome": "interrupted"})
                item["closed"] = True
            except AuditError as exc:
                item["closed"] = False
                item["error"] = str(exc)
            found.append(item)
        return found

    # == audit and publishing ==========================================================

    def _emit(
        self,
        event: str,
        sev: Severity = Severity.INFO,
        data: dict[str, Any] | None = None,
        *,
        port: str | None = None,
        dev: str | None = None,
        id_path: str | None = None,
        text: str = "",
    ) -> int:
        if not (self.session is not None):  # invariant; raises even with python -O
            raise InvariantError("self.session is not None")
        record = self.session.log.append(
            event, sev, data, state=self.state, port=port, dev=dev, id_path=id_path
        )
        if sev >= Severity.INFO:
            self._tail_add(record["seq"], event, sev, text or _summary(data))
        return record["seq"]

    def _log_quiet(self, event: str, data: dict[str, Any], **ctx: str) -> None:
        """A DEBUG event: chained in the log, not shown in the recent-events feed."""
        if self.session is not None and not self.session.log.closed:
            self.session.log.append(event, Severity.DEBUG, data, state=self.state, **ctx)

    def _tail_add(self, seq: int, event: str, sev: Severity, text: str) -> None:
        self.tail.appendleft(
            {
                "seq": seq,
                "time": f"{self.clock.now():%H:%M:%S}",
                "sev": sev.name,
                "event": event,
                "text": text,
            }
        )
        self._publish("audit_tail", list(self.tail))

    def _publish(self, topic: str, data: Any) -> None:
        try:
            self._publish_fn(topic, data)
        except Exception:  # pragma: no cover - a broken client must not stop the daemon
            log.exception("publish failed")

    def _alert(self, level: str, text: str) -> None:
        self.alert = {"level": level, "text": text, "at": time.time()}
        self._publish("alert", self.alert)

    def snapshot(self) -> dict[str, Any]:
        return {
            "meta": {
                "version": __version__,
                "language": self.config.ui.language,
                "backend": self.backend.name,
                "sim": self.sim is not None,
                "label": self.config.target.authorized_label,
                "operators": list(self.config.ui.operators),
            },
            "state": self._state_data(),
            "integrity": self.integrity.to_dict() if self.integrity else None,
            "checks": self._checks_data(),
            "source": self.source.to_dict() if self.source else None,
            "target": self.target.to_dict() if self.target else None,
            "options": self._options_data(),
            "progress": self.progress,
            "result": self.result,
            "fault": self.fault,
            "protection": self._protection_data(),
            "audit_tail": list(self.tail),
            "health": self.health,
            "alert": self.alert,
            "admin": self._admin_data(),
            "clock": self._clock_data(),
            "sim": self._sim_data(),
        }

    def _state_data(self) -> dict[str, Any]:
        if not (self.session is not None):  # invariant; raises even with python -O
            raise InvariantError("self.session is not None")
        return {
            "state": self.state.value,
            "since": format_ts(self.since),
            "session": self.session.id,
            "events": self.session.log.seq,
        }

    # == state changes =================================================================

    async def _go(self, trigger: Trigger, reason: str) -> None:
        previous, new = self.machine.fire(trigger)
        self.since = self.clock.now()
        self._emit(
            "STATE_CHANGED",
            data={"from": previous.value, "to": new.value, "reason": reason},
            text=f"{previous.value} → {new.value}",
        )
        self._publish("state", self._state_data())
        await self._on_enter(new)

    async def _on_enter(self, state: State) -> None:
        if state is S.PRECHECK:
            self._reset_session_data()
            await self._run_precheck()
        elif state is S.WAIT_SOURCE:
            source = self.backend.present(Port.SOURCE)
            if source is not None:
                await self._source_inserted(source)
        elif state is S.WAIT_TARGET:
            target = self.backend.present(Port.TARGET)
            if target is not None and (self.target is None or self.target.status != "ejected"):
                await self._target_inserted(target)
        elif state is S.ACQUISITION_OPTIONS:
            if self.options_time is None:
                self.options_time = self.clock.now()
            self._publish("options", self._options_data())

    def _reset_session_data(self) -> None:
        self._plan_current: AcquisitionPlan | None = None
        keep = self.options
        self.options = policy.Options(case=keep.case, operator=keep.operator)
        self.options_time = None
        self.source = None
        self.target = None
        self.progress = None
        self.result = None
        self.fault = None
        self.clock_confirmed = None
        for topic in ("source", "target", "progress", "result", "fault"):
            self._publish(topic, None)
        self._publish("options", self._options_data())
        self._publish("protection", self._protection_data())

    # == pre-check (FR-019) ============================================================

    async def _run_precheck(self) -> None:
        groups = await self.backend.precheck()
        clock_check = Check(
            "CHK-010",
            "Date and time",
            CheckStatus.OK if self.clock_confirmed else CheckStatus.WAIT,
            "confirmed" if self.clock_confirmed else "confirm on screen",
        )
        extra = (clock_check,) + ((await self._wifi_check(),) if self.system else ())
        self.check_groups = []
        for group in groups:
            items = group.items + (extra if group.id == "hardware" else ())
            self.check_groups.append(CheckGroup(group.id, group.title, group.icon, items))
        failed = [c for g in self.check_groups for c in g.items if c.failed and c.blocking]
        warned = [c for g in self.check_groups for c in g.items if c.status is CheckStatus.WARN]
        for group in self.check_groups:
            for item in group.items:
                self._log_quiet(
                    "PRECHECK_ITEM",
                    {
                        "id": item.id,
                        "label": item.label,
                        "status": item.status.value,
                        "value": item.value,
                    },
                )
        self._emit(
            "PRECHECK_RESULT",
            Severity.WARNING if failed else Severity.INFO,
            {
                "failed": [c.id for c in failed],
                "warnings": [c.id for c in warned],
                "clock_confirmed": bool(self.clock_confirmed),
            },
            text=f"{len(failed)} blocking, {len(warned)} warnings",
        )
        self._publish("checks", self._checks_data())
        if any(c.id == "CHK-008" for c in failed):
            self._emit("USB_TOPOLOGY_MISMATCH", Severity.ERROR)
            await self._go(T.TOPOLOGY_FAILED, "calibrated ports not found")
            return
        if not failed and self.clock_confirmed:
            await self._go(T.PRECHECK_PASSED, "all mandatory checks passed")

    def _checks_data(self) -> dict[str, Any]:
        failed = [c for g in self.check_groups for c in g.items if c.failed and c.blocking]
        return {
            "groups": [g.to_dict() for g in self.check_groups],
            "blocking_failed": len(failed),
            "clock": {
                "now": format_ts(self.clock.now()),
                "confirmed": bool(self.clock_confirmed),
                "confirmed_at": format_ts(self.clock_confirmed) if self.clock_confirmed else "",
            },
        }

    # == devices =======================================================================

    async def _device_loop(self) -> None:
        while True:
            event = await self.backend.events.get()
            try:
                async with self._lock:
                    await self._device_event(event)
            except Exception:  # pragma: no cover - logged, the loop must survive
                log.exception("device event failed")

    async def _device_event(self, event: DeviceEvent) -> None:
        info = event.device
        where = event.port.value if event.port else "OTHER"
        ctx = {"port": where, "dev": info.node, "id_path": info.id_path}
        if event.kind == "added":
            self._emit(
                "DEVICE_ADDED",
                data={"model": info.model, "serial": info.serial, "size": info.size_bytes},
                text=f"{where} {info.model}",
                **ctx,
            )
            if event.port is not None and info.link.startswith("USB 2"):
                # Logged, and shown quietly on S2 and S6: evidence often is USB 2 (FR-001A).
                self._emit("PORT_LINK_USB2", Severity.INFO, {"link": info.link}, **ctx)
            if event.port is None:
                self._emit("UNAUTHORIZED_PORT_DEVICE", Severity.WARNING, **ctx)
                self._alert("warn", "Storage on an unknown port is ignored and stays read-only.")
            elif event.port is Port.SOURCE:
                if self.state is S.WAIT_SOURCE:
                    await self._source_inserted(info)
                elif self.state is S.PRECHECK:
                    await self._run_precheck()
            elif event.port is Port.TARGET:
                if self.state is S.WAIT_TARGET:
                    await self._target_inserted(info)
                elif self.state is S.WAIT_SOURCE:
                    self._alert("info", "Plug the source first. The target stays read-only.")
                elif self.state is S.PRECHECK:
                    await self._run_precheck()
            return

        self._emit("DEVICE_REMOVED", text=f"{where} {info.model}", **ctx)
        if self.state is S.PRECHECK and event.port is not None:
            # CHK-007 asks for the ports to be empty: re-check as soon as media leaves.
            await self._run_precheck()
            return
        if event.port is Port.SOURCE:
            await self._source_removed(info)
        elif event.port is Port.TARGET:
            await self._target_removed(info)

    async def _source_inserted(self, info: DeviceInfo) -> None:
        if info.size_bytes == 0:
            # Nothing to acquire: keep waiting (it stays read-only) and say why.
            self._emit(
                "SOURCE_STATE_CHECK",
                Severity.WARNING,
                {"usable": False, "size": 0},
                port="SOURCE",
                dev=info.node,
                id_path=info.id_path,
            )
            self._alert("warn", "SOURCE: " + policy.NO_MEDIUM)
            return
        self.source = SourceSlot(info)
        await self._go(T.SOURCE_INSERTED, "storage on the SOURCE port")
        await self._validate_source()

    async def _validate_source(self) -> None:
        if not (self.source is not None):  # invariant; raises even with python -O
            raise InvariantError("self.source is not None")
        slot = self.source
        state = await self.backend.check_protection(slot.info)
        ctx = {"port": "SOURCE", "dev": slot.info.node, "id_path": slot.info.id_path}
        self._emit(
            "RO_APPLIED",
            data={"ro": state.ro, "parts_ro": list(state.parts_ro)},
            text=f"ro={int(state.ro)} parts={sum(state.parts_ro)}/{len(state.parts_ro)}",
            **ctx,
        )
        slot.identity_event = self._emit(
            "SOURCE_STATE_CHECK",
            data={**state.to_dict(), "identity": slot.info.to_dict()},
            text="identity recorded",
            **ctx,
        )
        slot.protection = state
        slot.checks = policy.source_checks(slot.info, state, slot.identity_event)
        slot.last_check = time.time()
        if state.ok:
            slot.status = "protected"
            self._publish("source", slot.to_dict())
            self._publish("protection", self._protection_data())
            await self._go(T.SOURCE_VALID, "source protected")
        else:
            await self._violation(state)

    async def _source_removed(self, info: DeviceInfo) -> None:
        if self.state in FAULT_STATES:
            self.source = None
            self._publish("source", None)
            await self._maybe_clear_fault()
            return
        if self.source is None:
            return
        self._emit(
            "SOURCE_REMOVED",
            Severity.WARNING if self._acq_task else Severity.INFO,
            port="SOURCE",
            dev=info.node,
        )
        if self.state in (S.ACQUIRING, S.VERIFYING):
            await self._stop_acquisition()
            self.source = None
            await self._acquisition_failed(
                T.SOURCE_REMOVED,
                AcquisitionFailure("ACQ_ERROR", "The source was removed during acquisition."),
            )
            return
        self.source = None
        self._publish("source", None)
        self._publish("protection", self._protection_data())
        if self.machine.can(T.SOURCE_REMOVED):
            if self.target and self.target.status in ("authorized", "writing"):
                await self._unmount_target("source removed")
            await self._go(T.SOURCE_REMOVED, "source removed")

    async def _target_inserted(self, info: DeviceInfo) -> None:
        self.target = TargetSlot(info)
        self._emit(
            "TARGET_DETECTED",
            data={"model": info.model, "serial": info.serial, "size": info.size_bytes},
            port="TARGET",
            dev=info.node,
            id_path=info.id_path,
        )
        await self._go(T.TARGET_INSERTED, "storage on the TARGET port")
        await self._validate_target()

    async def _validate_target(self) -> None:
        if not (
            self.target is not None and self.source is not None
        ):  # invariant; raises even with python -O
            raise InvariantError("self.target is not None and self.source is not None")
        slot = self.target
        free = await self.backend.target_free_bytes(slot.info)
        decision = policy.evaluate_target(slot.info, self.source.info, free, self.config)
        slot.decision = decision
        ctx = {"port": "TARGET", "dev": slot.info.node}
        for event, data in decision.events:
            sev = Severity.INFO if event == "TARGET_LABEL_READ" else Severity.WARNING
            self._emit(event, sev, data, **ctx)
        if decision.ok:
            integrity = await self.backend.integrity()
            self._emit("INTEGRITY_REVALIDATED", data={"status": integrity.status})
            if not integrity.trusted:
                decision = policy.TargetDecision(
                    False,
                    (
                        *decision.checks,
                        Check("CHK-001", "Software integrity", CheckStatus.FAIL, integrity.status),
                    ),
                    ("Call the administrator: the software failed its integrity check.",),
                    (),
                )
                slot.decision = decision
        if not decision.ok:
            slot.status = "rejected"
            self._publish("target", slot.to_dict())
            await self._go(T.TARGET_REJECTED, "target rejected")
            return
        try:
            slot.mount_dir = await self.backend.mount_target(slot.info)
        except AcquisitionFailure as exc:
            slot.status = "rejected"
            self._emit("WRITE_ERROR", Severity.ERROR, {"message": exc.message}, **ctx)
            self._publish("target", slot.to_dict())
            await self._go(T.TARGET_REJECTED, "target could not be mounted")
            return
        slot.status = "authorized"
        self._emit("TARGET_RW_GRANTED", data={"partition": decision.partition}, **ctx)
        self._emit("TARGET_MOUNTED", data={"options": "rw,nosuid,nodev,noexec,noatime"}, **ctx)
        self._publish("target", slot.to_dict())
        await self._go(T.TARGET_APPROVED, "target authorized and mounted")

    async def _target_removed(self, info: DeviceInfo) -> None:
        slot = self.target
        if slot is None:
            return
        unsafe = slot.status in ("authorized", "writing")
        if unsafe:
            self._emit("TARGET_REMOVED_UNSAFE", Severity.WARNING, port="TARGET", dev=info.node)
        self.target = None
        if self.state in (S.ACQUIRING, S.VERIFYING):
            await self._stop_acquisition()
            await self._acquisition_failed(
                T.TARGET_REMOVED,
                AcquisitionFailure("WRITE_ERROR", "The target was removed during acquisition."),
            )
            return
        self._publish("target", None)
        if self.machine.can(T.TARGET_REMOVED):
            await self._go(T.TARGET_REMOVED, "target removed")

    async def _unmount_target(self, reason: str) -> None:
        if self.target is None:
            return
        await self.backend.eject_target()
        self.target.status = "ejected"
        self.target.mount_dir = None
        self._emit(
            "TARGET_EJECTED", data={"reason": reason}, port="TARGET", dev=self.target.info.node
        )
        self._publish("target", self.target.to_dict())

    # == protection monitoring (FR-004) ================================================

    async def _monitor_loop(self) -> None:
        while True:
            busy = self.state in (S.ACQUIRING, S.VERIFYING)
            interval = (
                self.config.monitor.interval_acquiring_s
                if busy
                else self.config.monitor.interval_idle_s
            )
            await asyncio.sleep(interval)
            try:
                async with self._lock:
                    await self.check_source_now()
            except Exception:  # pragma: no cover
                log.exception("protection check failed")

    async def check_source_now(self) -> None:
        if self.source is None or self.state not in MONITORED or self.source.status == "fault":
            return
        slot = self.source
        state = await self.backend.check_protection(slot.info)
        slot.protection = state
        slot.last_check = time.time()
        slot.checks_total += 1
        if not state.ok:
            await self._violation(state)
            return
        slot.checks_ok += 1
        self._log_quiet("SOURCE_STATE_CHECK", state.to_dict(), port="SOURCE", dev=slot.info.node)
        now = time.monotonic()
        if now - self._summary_at >= self.config.monitor.summary_every_s:
            self._summary_at = now
            self._emit(
                "SOURCE_STATE_SUMMARY",
                data={"ok": slot.checks_ok, "total": slot.checks_total},
                text=f"{slot.checks_ok}/{slot.checks_total} ok",
                port="SOURCE",
            )
        self._publish("protection", self._protection_data())

    def _protection_data(self) -> dict[str, Any]:
        slot = self.source
        events = self.session.log.seq if self.session else 0
        if slot is None:
            return {"status": "off", "last_check": 0, "events": events}
        status = "bad" if slot.status == "fault" else "ok" if slot.protection else "off"
        return {
            "status": status,
            "last_check": slot.last_check,
            "events": events,
            "checks_ok": slot.checks_ok,
            "checks_total": slot.checks_total,
        }

    async def _violation(self, state: ProtectionState) -> None:
        """SDD 8.3 R-5."""
        if not (
            self.source is not None and self.session is not None
        ):  # invariant; raises even with python -O
            raise InvariantError("self.source is not None and self.session is not None")
        slot = self.source
        event, message = state.violation() or ("PROTECTION_FAULT", "protection check failed")
        when = self.clock.now()
        slot.status = "fault"
        slot.violations += 1
        slot.checks = policy.source_checks(slot.info, state, slot.identity_event)
        seq = self._emit(
            event,
            Severity.CRITICAL,
            state.to_dict(),
            port="SOURCE",
            dev=slot.info.node,
            text=message,
        )
        compromised = self.state in ACQUISITION_STARTED
        trigger = T.SOURCE_INVALID if self.state is S.VALIDATE_SOURCE else T.PROTECTION_VIOLATION
        self._emit(
            "PROTECTION_FAULT",
            Severity.CRITICAL,
            {"cause": event, "compromised": compromised},
            text=message,
        )
        acquiring = self._acq_task is not None
        percent = self._percent()
        if acquiring:
            await self._stop_acquisition()
        await self._go(trigger, message)
        done: list[dict[str, str]] = []
        if acquiring:
            done.append({"label": "Stopped the acquisition", "value": f"at {percent:.1f}%"})
            self._mark_incomplete()
            done.append({"label": "Marked the partial image", "value": ".INCOMPLETE"})
        done.append({"label": "Preserved the log", "value": f"event #{seq} CRITICAL"})
        self.fault = {
            "kind": "compromised" if compromised else "fault",
            "code": event,
            "time": f"{when:%H:%M:%S}",
            "message": message,
            "detail": f"{self.state.value} · {event} · {slot.info.node}",
            "acknowledged": False,
            "actions": done,
            "node": slot.info.node,
        }
        self._publish("source", slot.to_dict())
        self._publish("protection", self._protection_data())
        outcome = "compromised" if compromised else "protection_fault"
        exported = self._finish_session(outcome, {"cause": event})
        if exported:
            done.append({"label": "Wrote a partial report", "value": "internal + target"})
        else:
            done.append({"label": "Wrote a partial report", "value": "internal"})
        if self.target and self.target.status in ("authorized", "writing"):
            await self._unmount_target("protection fault")
            done.append({"label": "Synced and unmounted the target", "value": ""})
        self._publish("fault", self.fault)

    async def _maybe_clear_fault(self) -> None:
        if self.fault and self.fault["acknowledged"] and self.source is None:
            await self._go(T.FAULT_CLEARED, "fault acknowledged and source removed")

    # == acquisition (FR-007 to FR-010A) ===============================================

    def _plan(self) -> AcquisitionPlan:
        if not (
            self.source and self.target and self.target.mount_dir and self.session
        ):  # invariant; raises even with python -O
            raise InvariantError(
                "self.source and self.target and self.target.mount_dir and self.session"
            )
        opts = self.options
        folder = session_dir_name(self.session.id, self.clock.now())
        return AcquisitionPlan(
            source=self.source.info,
            target_dir=self.target.mount_dir / folder,
            base_name=self._file_base(),
            image_format=opts.format,
            compression=opts.compression,
            md5=opts.md5,
            block_size=self.config.imaging.block_size_mib << 20,
            bad_sector_limit=self.config.imaging.bad_sector_limit,
            segment_bytes=self.config.imaging.e01_segment_bytes,
            case=opts.case,
            evidence=opts.evidence,
            examiner=opts.operator,
            description=opts.description,
            notes=opts.notes,
        )

    def _file_base(self) -> str:
        if self.options.file_name:
            return self.options.file_name
        when = self.options_time or self.clock.now()
        return policy.generated_name(self.options.case, self.options.evidence, when)

    async def _run_acquisition(self, plan: AcquisitionPlan) -> None:
        self._abort.clear()
        self._acq_started_mono = time.monotonic()
        self._last_checkpoint = 0
        self._history.clear()
        self._history_at = 0.0
        self._read_s = 0.0
        self._plan_current = plan
        try:
            read = await self.backend.acquire(plan, self._on_progress, self._abort)
        except asyncio.CancelledError:
            return
        except AcquisitionFailure as exc:
            async with self._lock:
                self._acq_task = None
                await self._acquisition_failed(T.ACQ_FAILED, exc)
            return
        async with self._lock:
            if read.tool_exit is not None:
                for line in read.tool_output[-10:]:
                    self._log_quiet("E01_TOOL_OUTPUT", {"line": line})
                self._emit("E01_TOOL_EXITED", data={"code": read.tool_exit})
            for lba, count in read.bad_ranges:
                self._emit("READ_ERROR_RANGE", Severity.WARNING, {"lba": lba, "count": count})
            self._emit(
                "ACQ_FINISHED",
                data={
                    "bytes": plan.source.size_bytes,
                    "sha256": read.sha256,
                    "md5": read.md5,
                    "bad_sectors": read.bad_sectors,
                },
            )
            self._read = read
            self._read_s = (time.monotonic() - self._acq_started_mono) * getattr(
                self.backend, "time_scale", 1.0
            )
            await self._go(T.READ_DONE, "end of read")
            self._emit(
                "VERIFY_STARTED",
                data={"method": "ewfverify" if plan.image_format == "E01" else "re-read"},
            )
        try:
            verify = await self.backend.verify(plan, read, self._on_progress, self._abort)
        except asyncio.CancelledError:
            return
        except AcquisitionFailure as exc:
            async with self._lock:
                self._acq_task = None
                await self._acquisition_failed(T.ACQ_FAILED, exc)
            return
        async with self._lock:
            self._acq_task = None
            self._emit(
                "VERIFY_RESULT",
                Severity.INFO if verify.match else Severity.ERROR,
                {"method": verify.method, "match": verify.match, "sha256": verify.sha256},
            )
            await self._go(T.VERIFY_DONE, "verification finished")
            await self._finalize(plan, read, verify)

    def _on_progress(self, p: Progress) -> None:
        now = time.monotonic()
        # In SIM mode time runs faster; progress uses the simulated time.
        elapsed = (now - self._acq_started_mono) * getattr(self.backend, "time_scale", 1.0)
        if p.phase == "reading" and elapsed - self._history_at >= HISTORY_EVERY_S:
            self._history_at = elapsed
            self._history.append(p.rate_bps)
        remaining = (p.total - p.bytes) / p.rate_bps if p.rate_bps else 0
        self.progress = {
            "phase": p.phase,
            "bytes": p.bytes,
            "total": p.total,
            "rate_bps": p.rate_bps,
            "elapsed_s": elapsed,
            "eta_s": remaining,
            "bad_sectors": p.bad_sectors,
            "history": list(self._history),
            "format": self.options.format,
        }
        if self.target and p.phase == "reading":
            self.target.written = p.bytes
            self.target.status = "writing"
        percent = int(100 * p.bytes / p.total) if p.total else 100
        if p.phase == "reading" and percent >= self._last_checkpoint + CHECKPOINT_PERCENT:
            self._last_checkpoint = percent - percent % CHECKPOINT_PERCENT
            self._emit(
                "ACQ_CHECKPOINT",
                data={"percent": self._last_checkpoint, "bytes": p.bytes},
                text=f"{self._last_checkpoint}% {policy.human(p.bytes)}",
            )
        if now - self._last_progress_pub >= PROGRESS_EVERY_S or p.bytes >= p.total:
            self._last_progress_pub = now
            self._publish("progress", self.progress)
            if self.target:
                self._publish("target", self.target.to_dict())

    def _percent(self) -> float:
        if not self.progress or not self.progress["total"]:
            return 0.0
        return 100 * self.progress["bytes"] / self.progress["total"]

    async def _stop_acquisition(self) -> None:
        task, self._acq_task = self._acq_task, None
        if task is None:
            return
        self._abort.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    def _mark_incomplete(self) -> list[str]:
        """Writing stopped early: rename the partial files and stop showing the target as busy."""
        if self.target and self.target.status == "writing":
            self.target.status = "authorized"
            self._publish("target", self.target.to_dict())
        plan = self._plan_current
        if plan is None or not plan.target_dir.is_dir():
            return []
        renamed = []
        for path in sorted(plan.target_dir.glob(plan.base_name + ".*")):
            if path.name.endswith(".INCOMPLETE"):
                continue
            target = path.with_name(path.name + ".INCOMPLETE")
            path.rename(target)
            renamed.append(target.name)
        return renamed

    async def _acquisition_failed(self, trigger: Trigger, exc: AcquisitionFailure) -> None:
        percent = self._percent()
        output = exc.data.pop("output", None)
        if output:
            for line in output:
                self._log_quiet("E01_TOOL_OUTPUT", {"line": str(line)})
        self._emit(exc.event, Severity.ERROR, {"message": exc.message, **exc.data})
        if exc.event != "ACQ_ERROR":
            self._emit("ACQ_ERROR", Severity.ERROR, {"cause": exc.event})
        partial = self._mark_incomplete()
        await self._go(trigger, exc.message)
        self.result = {
            "outcome": "error",
            "message": exc.message,
            "code": exc.event,
            "percent": percent,
            "partial_files": partial,
            "bytes": self.progress["bytes"] if self.progress else 0,
        }
        self._finish_session("acquisition_error", {"cause": exc.event})
        self._publish("result", self.result)

    def _finish_session(self, outcome: str, summary: dict[str, Any]) -> bool:
        """Write metadata, close and anchor the log, write the report, copy all to the TARGET."""
        if not (self.session is not None):  # invariant; raises even with python -O
            raise InvariantError("self.session is not None")
        session = self.session
        metadata = self._metadata(outcome)
        self._write_json(session.dir / "session_metadata.json", metadata)
        self._emit(
            "REPORT_GENERATED",
            data={
                "files": ["session_metadata.json", "session_report.pdf"]
                + (["hashes.txt"] if (session.dir / "hashes.txt").exists() else []),
                "note": "the PDF is written right after this log is closed, with its final hash",
            },
        )
        anchor = self._rotate_session(outcome, summary)
        log_info = {
            "final_hash": anchor.final_hash,
            "events": anchor.events,
            "file_sha256": anchor.file_sha256,
            "session": anchor.session,
            "grouped": group_hex(anchor.final_hash),
        }
        if self.result is not None:
            self.result["log"] = log_info
        if self.fault is not None:
            self.fault["log"] = log_info
        try:
            write_report(session.dir / "session_report.pdf", metadata, log_info)
        except Exception:  # the log is already closed and anchored; the report is a copy
            log.exception("report failed")
        exported = self._export(session)
        return exported

    def _export(self, session: Session) -> bool:
        """FR-012: copy the closed log, its anchor and metadata to the TARGET folder."""
        plan = self._plan_current
        target = self.target
        if target is None or target.mount_dir is None:
            return False
        folder = (
            plan.target_dir
            if plan
            else target.mount_dir / session_dir_name(session.id, session.opened)
        )
        folder.mkdir(parents=True, exist_ok=True)
        copied = []
        names = (
            "audit_log.jsonl",
            "audit_log.sha256",
            "session_metadata.json",
            "session_report.pdf",
            "hashes.txt",
        )
        try:
            for name in names:
                src = session.dir / name
                if src.exists():
                    shutil.copy2(src, folder / name)
                    copied.append(name)
            baseline = getattr(self.backend, "baseline_files", lambda: [])()
            if baseline:
                (folder / "software_baseline").mkdir(exist_ok=True)
                for src in baseline:
                    shutil.copy2(src, folder / "software_baseline" / src.name)
                    copied.append(f"software_baseline/{src.name}")
            os.sync()
        except OSError as exc:
            self._emit("WRITE_ERROR", Severity.ERROR, {"message": f"export failed: {exc}"})
            return False
        self._emit(
            "EXPORT_COPIED", data={"session": session.id, "files": copied, "folder": folder.name}
        )
        return True

    async def _finalize(
        self, plan: AcquisitionPlan, read: ReadResult, verify: VerifyResult
    ) -> None:
        if not (self.session is not None):  # invariant; raises even with python -O
            raise InvariantError("self.session is not None")
        scale = getattr(self.backend, "time_scale", 1.0)  # simulated time in SIM mode
        duration = (time.monotonic() - self._acq_started_mono) * scale
        hashes = [f"{read.sha256}  {plan.base_name}{policy.extension(plan.image_format)}"]
        if read.md5:
            hashes.append(f"# MD5 {read.md5}")
        (self.session.dir / "hashes.txt").write_text("\n".join(hashes) + "\n", encoding="utf-8")
        name = plan.base_name + policy.extension(plan.image_format)
        self.result = {
            "outcome": "verified" if verify.match else "mismatch",
            "file": name,
            "folder": plan.target_dir.name,
            "image_bytes": read.image_bytes,
            "source_bytes": plan.source.size_bytes,
            "segments": read.segments,
            "duration_s": duration,
            "read_s": self._read_s,
            "avg_rate_bps": plan.source.size_bytes / self._read_s if self._read_s > 0 else 0,
            "bad_sectors": read.bad_sectors,
            "sha256": read.sha256,
            "md5": read.md5,
            "verify_method": verify.method,
            "verify_sha256": verify.sha256,
            "verify_ok": verify.match,
            "format": plan.image_format,
            "violations": self.source.violations if self.source else 0,
            "simulated": self.sim is not None,
            "files": list(read.files),
            "bad_ranges": [list(r) for r in read.bad_ranges],
            "command": list(read.command),
        }
        self._finish_session(
            "completed" if verify.match else "verify_mismatch",
            {"sha256": read.sha256, "verified": verify.match},
        )
        if self.target:
            self.target.status = "authorized"
            self.target.note = "report and log written"
            self._publish("target", self.target.to_dict())
        self.progress = {**(self.progress or {}), "phase": "finalizing"}
        self._publish("progress", self.progress)
        await self._go(T.FINALIZED, "report and log written")
        self._publish("result", self.result)

    def _metadata(self, outcome: str) -> dict[str, Any]:
        baseline = getattr(self.backend, "baseline", lambda: {})()
        integrity = self.integrity
        mode = "SIM" if self.sim is not None else (integrity.status if integrity else "")
        source = self.source
        target = self.target
        return {
            "schema": "fieldimager/session_metadata/v1",
            "session": self.session.id if self.session else None,
            "outcome": outcome,
            "started_at": format_ts(self.session.opened) if self.session else "",
            "finished_at": format_ts(self.clock.now()),
            "clock_confirmed_at": format_ts(self.clock_confirmed) if self.clock_confirmed else "",
            "software": {
                "version": __version__,
                "backend": self.backend.name,
                "mode": mode,
                "integrity": integrity.status if integrity else "",
                **{k: v for k, v in baseline.items() if k not in ("mode", "integrity")},
            },
            "host": host_info(),
            "options": self.options.values(),
            "source": source.info.to_dict() if source else None,
            "protection": {
                "checks_ok": source.checks_ok,
                "checks_total": source.checks_total,
                "violations": source.violations,
            }
            if source
            else None,
            "target": target.info.to_dict() if target else None,
            "target_state": {
                "status": target.status,
                "free_bytes": target.decision.free_bytes if target.decision else 0,
                "partition": target.decision.partition if target.decision else "",
                "folder": self._plan_current.target_dir.name if self._plan_current else "",
            }
            if target
            else None,
            "health": dict(self._health_summary),
            "result": {k: v for k, v in (self.result or {}).items() if k != "log"},
        }

    def _write_json(self, path: Path, data: dict[str, Any]) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    # == health (FR-020) ===============================================================

    async def _health_loop(self) -> None:
        while True:
            try:
                sample = await self.backend.health()
                self.health = sample.to_dict()
                summary = self._health_summary
                summary["max_temp_c"] = max(summary.get("max_temp_c", 0.0), sample.temp_c)
                self._publish("health", self.health)
                if self.state in (S.ACQUIRING, S.VERIFYING):
                    self._log_quiet("HEALTH_SAMPLE", self.health)
                if sample.warning and not self._health_warned:
                    summary["warnings"] = summary.get("warnings", 0) + 1
                    self._emit("HEALTH_WARNING", Severity.WARNING, self.health)
                    if sample.temp_c >= 85:
                        self._alert("fault", "The device is overheating. Improve cooling.")
                self._health_warned = sample.warning
            except Exception:  # pragma: no cover
                log.exception("health sample failed")
            await asyncio.sleep(5)

    # == commands (SDD 10.3) ===========================================================

    async def handle(self, name: str, args: dict[str, Any]) -> Any:
        entry = self.commands.get(name)
        if entry is None:
            raise CommandError(ErrorCode.UNKNOWN_COMMAND, f"unknown command {name!r}")
        states, handler = entry
        if name.startswith("sim_") and self.sim is None:
            raise CommandError(ErrorCode.DENIED, "simulation commands need simulation mode")
        async with self._lock:
            if states is not None and self.state not in states:
                raise CommandError(
                    ErrorCode.INVALID_STATE, f"{name} is not allowed in {self.state.value}"
                )
            return await handler(**_kwargs(handler, args))

    async def cmd_hello(self, client: str = "ui") -> dict[str, Any]:
        self._emit("UI_CONNECTED", data={"client": str(client)[:32]})
        return self.snapshot()

    async def client_disconnected(self) -> None:
        async with self._lock:
            if self.session is not None and not self.session.log.closed:
                self._emit("UI_DISCONNECTED", Severity.WARNING)

    async def cmd_rerun_precheck(self) -> dict[str, Any]:
        await self._run_precheck()
        return {}

    async def cmd_confirm_clock(
        self, confirmed: bool = False, reported_offset_s: float | None = None
    ) -> dict[str, Any]:
        if reported_offset_s is not None:
            self._emit(
                "CLOCK_CONFIRMED",
                Severity.WARNING,
                {"confirmed": False, "reported_offset_s": float(reported_offset_s)},
            )
            self._alert("warn", "Set the correct date and time in admin mode before acquiring.")
            return {"confirmed": False}
        if confirmed is not True:
            raise CommandError(ErrorCode.INVALID_ARGS, "confirmed must be true")
        self.clock_confirmed = self.clock.now()
        self._emit(
            "CLOCK_CONFIRMED", data={"confirmed": True, "ts": format_ts(self.clock_confirmed)}
        )
        await self._run_precheck()
        return {"confirmed": True}

    async def cmd_set_options(self, **args: Any) -> dict[str, Any]:
        self.options = policy.apply_options(self.options, args)
        self._publish("options", self._options_data())
        return {"errors": self.options.errors}

    def _options_data(self) -> dict[str, Any]:
        base = (
            self._file_base() if self.state in (S.ACQUISITION_OPTIONS, S.READY_TO_ACQUIRE) else ""
        )
        estimate = 0.0
        if self.source:
            read = getattr(self.backend, "nominal_read_bps", DEFAULT_READ_BPS)
            verify = getattr(self.backend, "nominal_verify_bps", DEFAULT_VERIFY_BPS)
            estimate = self.source.info.size_bytes * (1 / read + 1 / verify)
        return {
            "values": self.options.values(),
            "errors": self.options.errors,
            "file": base + policy.extension(self.options.format) if base else "",
            "estimate_s": estimate,
            "operators": list(self.config.ui.operators),
        }

    async def cmd_review(self) -> dict[str, Any]:
        self.options = policy.apply_options(self.options, {})
        if self.options.errors:
            self._publish("options", self._options_data())
            raise CommandError(
                ErrorCode.INVALID_ARGS,
                "fix the highlighted fields",
                {"errors": self.options.errors},
            )
        self._emit(
            "ACQ_OPTIONS_SET",
            data=self.options.values(),
            text=f"{self.options.format} {self._file_base()}",
        )
        await self._go(T.REVIEW, "options valid")
        self._publish("options", self._options_data())
        return {}

    async def cmd_back(self) -> dict[str, Any]:
        await self._go(T.BACK, "operator went back")
        return {}

    async def cmd_start(self) -> dict[str, Any]:
        if not (self.source is not None):  # invariant; raises even with python -O
            raise InvariantError("self.source is not None")
        integrity = await self.backend.integrity()
        self._emit("INTEGRITY_REVALIDATED", data={"status": integrity.status})
        if not integrity.trusted:
            raise CommandError(ErrorCode.DENIED, "software integrity check failed")
        state = await self.backend.check_protection(self.source.info)
        if not state.ok:
            await self._violation(state)
            raise CommandError(ErrorCode.DENIED, "source protection failed")
        if self.target is None or self.target.mount_dir is None:
            raise CommandError(ErrorCode.INVALID_STATE, "the target is not mounted")
        plan = self._plan()
        self._emit(
            "ACQ_STARTED",
            data={
                "format": plan.image_format,
                "file": plan.base_name,
                "folder": plan.target_dir.name,
                "bytes": plan.source.size_bytes,
            },
        )
        if plan.image_format == "E01":
            command_for = getattr(self.backend, "command_for", None)
            argv = command_for(plan) if command_for else ["ewfacquirestream", "(simulated)"]
            self._emit("E01_TOOL_STARTED", data={"argv": argv, "simulated": self.sim is not None})
        self.progress = {
            "phase": "reading",
            "bytes": 0,
            "total": plan.source.size_bytes,
            "rate_bps": 0,
            "elapsed_s": 0,
            "eta_s": 0,
            "bad_sectors": 0,
            "history": [],
            "format": plan.image_format,
        }
        await self._go(T.START, "operator held start")
        self._publish("progress", self.progress)
        self._acq_task = asyncio.create_task(self._run_acquisition(plan), name="acquisition")
        return {}

    async def cmd_abort(self) -> dict[str, Any]:
        percent = self._percent()
        await self._stop_acquisition()
        self._emit("ACQ_ABORTED", Severity.WARNING, {"percent": round(percent, 1)})
        partial = self._mark_incomplete()
        await self._go(T.ABORT, "operator aborted")
        self.result = {
            "outcome": "aborted",
            "message": "The operator aborted the acquisition.",
            "code": "ACQ_ABORTED",
            "percent": percent,
            "partial_files": partial,
            "bytes": self.progress["bytes"] if self.progress else 0,
        }
        self._finish_session("aborted", {"percent": round(percent, 1)})
        self._publish("result", self.result)
        return {}

    async def cmd_acknowledge(self) -> dict[str, Any]:
        if not (self.fault is not None):  # invariant; raises even with python -O
            raise InvariantError("self.fault is not None")
        if not self.fault["acknowledged"]:
            self.fault["acknowledged"] = True
            self._emit("FAULT_ACKNOWLEDGED", Severity.WARNING, {"code": self.fault["code"]})
            self._publish("fault", self.fault)
        await self._maybe_clear_fault()
        return {"waiting_for_source_removal": self.source is not None}

    async def cmd_repair_target(self) -> dict[str, Any]:
        """FR-006E: run the checker on a labeled TARGET that was not safely removed."""
        slot = self.target
        if slot is None or slot.decision is None or not slot.decision.repairable:
            raise CommandError(ErrorCode.INVALID_STATE, "this target cannot be repaired here")
        ctx = {"port": "TARGET", "dev": slot.info.node}
        part = slot.decision.partition or next(
            (p.name for p in slot.info.partitions if p.dirty), slot.info.node.rsplit("/", 1)[-1]
        )
        self._emit("TARGET_REPAIR_STARTED", Severity.WARNING, {"partition": part}, **ctx)
        await self._go(T.REPAIR, "operator asked to repair the target file system")
        slot.status = "repairing"
        slot.note = "Checking the file system…"
        self._publish("target", slot.to_dict())
        try:
            info, last = await self.backend.repair_target(slot.info)
        except AcquisitionFailure as exc:
            if self.target is not slot:
                return {"repaired": False}
            self._emit("TARGET_REPAIR_FAILED", Severity.ERROR, {"message": exc.message}, **ctx)
            d = slot.decision
            slot.decision = policy.TargetDecision(
                False,
                d.checks,
                (
                    f"The repair did not finish: {exc.message}",
                    "Repair it on another computer, or use other media.",
                    *d.fix[-1:],
                ),
                (),
                required_bytes=d.required_bytes,
            )
            slot.status = "rejected"
            slot.note = ""
            self._publish("target", slot.to_dict())
            await self._go(T.TARGET_REJECTED, "target repair failed")
            return {"repaired": False}
        if self.target is not slot:  # removed while the checker ran
            return {"repaired": False}
        self._emit("TARGET_REPAIRED", Severity.WARNING, {"partition": part, "result": last}, **ctx)
        slot.info = info
        slot.status = "validating"
        slot.note = ""
        await self._validate_target()
        return {"repaired": True}

    async def cmd_eject(self) -> dict[str, Any]:
        if self.target is None or self.target.status == "ejected":
            raise CommandError(ErrorCode.INVALID_STATE, "no target to eject")
        await self._unmount_target("operator")
        if self.machine.can(T.EJECT):
            await self._go(T.EJECT, "target ejected")
        return {}

    async def cmd_new_session(self) -> dict[str, Any]:
        if self.target and self.target.status in ("authorized", "writing"):
            await self._unmount_target("new session")
        await self._go(T.NEW_SESSION, "operator started a new session")
        return {}

    # -- admin ---------------------------------------------------------------------------

    def _admin_data(self) -> dict[str, Any]:
        locked = self.pin.locked(self.clock.mono_ns()) if self.pin else 0
        return {**self.admin, "locked_s": locked, "wifi": self.wifi, "update": self.update}

    def _check_pin(self, pin: str, purpose: str = "admin") -> None:
        """Raise unless ``pin`` is the admin PIN; failures count toward the lockout."""
        if self.pin is None:
            raise CommandError(ErrorCode.DENIED, "no admin PIN is configured")
        now = self.clock.mono_ns()
        locked = self.pin.locked(now)
        if locked:
            raise CommandError(
                ErrorCode.LOCKED_OUT, f"try again in {locked} s", {"locked_s": locked}
            )
        if not self.pin.attempt(str(pin), now):
            self._emit(
                "ADMIN_LOGIN_FAILED",
                Severity.WARNING,
                {
                    "failures": self.pin.failures,
                    "locked": bool(self.pin.locked(now)),
                    "purpose": purpose,
                },
            )
            self._publish("admin", self._admin_data())
            raise CommandError(ErrorCode.DENIED, "wrong PIN", self._admin_data())

    async def cmd_admin_login(self, pin: str = "") -> dict[str, Any]:
        self._check_pin(pin)
        self._emit("ADMIN_LOGIN")
        self.admin = {"logged_in": True, "calibration": None, "error": ""}
        self.wifi = self.update = None
        self._update_info = None
        await self._go(T.ADMIN_LOGIN, "admin login")
        self._publish("admin", self._admin_data())
        return {}

    async def cmd_admin_exit(self) -> dict[str, Any]:
        self._emit("ADMIN_LOGOUT")
        self.admin = {"logged_in": False, "calibration": None, "error": ""}
        self.wifi = self.update = None
        self._update_info = None
        await self._wifi_policy("admin exit")
        self._publish("admin", self._admin_data())
        await self._go(T.ADMIN_EXIT, "admin exit")
        return {}

    # -- clock (FR-024) --------------------------------------------------------------------

    def _clock_data(self) -> dict[str, Any]:
        if self.system is None:
            offset = self.clock.now().utcoffset()
            seconds = int(offset.total_seconds()) if offset else 0
            return {
                "timezone": "",
                "offset_s": seconds,
                "label": offset_label(seconds),
                "skew_s": 0,
            }
        return self.system.clock_info()

    async def cmd_clock_zones(self) -> dict[str, Any]:
        return {"zones": zones(), "current": self._clock_data()["timezone"]}

    async def cmd_set_clock(
        self,
        pin: str = "",
        date: str = "",
        time: str = "",
        timezone: str = "",
    ) -> dict[str, Any]:
        if self.system is None:
            raise CommandError(ErrorCode.DENIED, "this backend cannot change the clock")
        if self.state is not S.ADMIN:
            self._check_pin(pin, "clock")
        before = self._clock_data()
        zone = timezone or before["timezone"] or "UTC"
        when = None
        if date or time:
            try:
                when = parse_local(date, time, zone)
            except ValueError as exc:
                raise CommandError(ErrorCode.INVALID_ARGS, str(exc)) from None
        elif timezone:
            try:
                parse_local("2026-01-01", "00:00", zone)
            except ValueError as exc:
                raise CommandError(ErrorCode.INVALID_ARGS, str(exc)) from None
        if when is None and (not timezone or timezone == before["timezone"]):
            raise CommandError(ErrorCode.INVALID_ARGS, "nothing to change")
        was = self.clock.now()
        try:
            done = await self.system.set_clock(
                when, timezone if timezone and timezone != before["timezone"] else None
            )
        except SystemActionError as exc:
            raise CommandError(ErrorCode.INTERNAL, str(exc)) from None
        after = self._clock_data()
        self._emit(
            "CLOCK_SET",
            Severity.WARNING,
            {
                "before": format_ts(was),
                "requested": when.isoformat(timespec="seconds") if when else "",
                "timezone_before": before["timezone"],
                "timezone_after": after["timezone"],
                "offset_after": after["label"],
                "simulated": self.system.simulated,
                **{k: v for k, v in done.items() if k == "ntp"},
            },
            text=f"clock set ({after['label']})",
        )
        self._publish("clock", after)
        self._publish("checks", self._checks_data())
        return {"clock": after}

    # -- Wi-Fi in admin mode only (FR-025) ----------------------------------------------------

    @property
    def _wifi_enforced(self) -> bool:
        """Release builds keep the radio off outside admin mode; DEV builds leave it alone."""
        return not (self.integrity is not None and self.integrity.status == "DEV")

    async def _wifi_policy(self, reason: str) -> None:
        if self.system is None or not self._wifi_enforced:
            return
        try:
            status = await self.system.wifi_status()
            if status.radio:
                await self.system.wifi_radio(False)
                self._emit("WIFI_RADIO", data={"on": False, "reason": reason})
        except SystemActionError as exc:
            self._emit(
                "WIFI_RADIO", Severity.ERROR, {"on": None, "reason": reason, "error": str(exc)}
            )

    async def _wifi_check(self) -> Check:
        assert self.system is not None  # noqa: S101 - caller checks
        try:
            status = await self.system.wifi_status()
        except SystemActionError as exc:
            return Check("CHK-016", "Wi-Fi", CheckStatus.WARN, "unknown", str(exc), False)
        if not status.radio:
            return Check("CHK-016", "Wi-Fi", CheckStatus.OK, "off" if status.available else "none")
        if self._wifi_enforced:
            return Check(
                "CHK-016",
                "Wi-Fi",
                CheckStatus.FAIL,
                "on",
                "Wi-Fi is only allowed in admin mode. Restart the device.",
            )
        return Check("CHK-016", "Wi-Fi", CheckStatus.WARN, "on · dev build", blocking=False)

    async def _wifi_publish(self, networks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        assert self.system is not None  # noqa: S101 - caller checks
        status = await self.system.wifi_status()
        self.wifi = {
            **status.to_dict(),
            "networks": networks if networks is not None else (self.wifi or {}).get("networks", []),
        }
        self._publish("admin", self._admin_data())
        return self.wifi

    def _need_system(self) -> SystemControl:
        if self.system is None:
            raise CommandError(ErrorCode.DENIED, "this backend has no network control")
        return self.system

    async def cmd_wifi_scan(self) -> dict[str, Any]:
        system = self._need_system()
        try:
            if not (await system.wifi_status()).radio:
                await system.wifi_radio(True)
                self._emit("WIFI_RADIO", data={"on": True, "reason": "admin"})
                await asyncio.sleep(0 if system.simulated else 3)  # let it associate
            networks = await system.wifi_scan()
        except SystemActionError as exc:
            raise CommandError(ErrorCode.INTERNAL, str(exc)) from None
        return {"wifi": await self._wifi_publish(networks)}

    async def cmd_wifi_connect(
        self, ssid: str = "", password: str = "", security: str = ""
    ) -> dict[str, Any]:
        system = self._need_system()
        if not ssid or len(ssid) > 32 or len(password) > 63:
            raise CommandError(ErrorCode.INVALID_ARGS, "SSID of 1 to 32 characters required")
        if password and len(password) < 8:
            raise CommandError(ErrorCode.INVALID_ARGS, "The password has at least 8 characters.")
        try:
            status = await system.wifi_connect(ssid, password, security)
        except (SystemActionError, ValueError) as exc:
            self._emit("WIFI_CONNECTED", Severity.WARNING, {"ssid": ssid, "ok": False})
            raise CommandError(ErrorCode.INTERNAL, str(exc)) from None
        # The password is never logged.
        self._emit("WIFI_CONNECTED", data={"ssid": ssid, "ok": True, "ip": status.ip})
        return {"wifi": await self._wifi_publish()}

    async def cmd_wifi_off(self) -> dict[str, Any]:
        system = self._need_system()
        try:
            await system.wifi_radio(False)
        except SystemActionError as exc:
            raise CommandError(ErrorCode.INTERNAL, str(exc)) from None
        self._emit("WIFI_RADIO", data={"on": False, "reason": "admin"})
        return {"wifi": await self._wifi_publish([])}

    # -- software update from admin mode (FR-026) ----------------------------------------------

    async def cmd_update_check(self) -> dict[str, Any]:
        system = self._need_system()
        dev = self.integrity is not None and self.integrity.status == "DEV"
        try:
            info = await system.update_check(dev)
        except SystemActionError as exc:
            info = UpdateInfo(__version__, dev, error=str(exc))
        self._update_info = info
        self.update = {**info.to_dict(), "running": False, "lines": []}
        self._emit(
            "UPDATE_CHECKED",
            Severity.WARNING if info.error else Severity.INFO,
            {"current": info.current, "available": info.available, "error": info.error},
        )
        self._publish("admin", self._admin_data())
        return {"update": self.update}

    async def cmd_update_start(self, target: str = "") -> dict[str, Any]:
        system = self._need_system()
        info = self._update_info
        if info is None or target not in info.available:
            raise CommandError(ErrorCode.INVALID_ARGS, "check for updates first")
        if target != "dev" and not RELEASE_TAG.match(target):
            raise CommandError(ErrorCode.INVALID_ARGS, "not a release tag")
        if self.update and self.update.get("running"):
            raise CommandError(ErrorCode.BUSY, "an update is already running")
        to = f"{info.branch}@{info.remote}" if target == "dev" else target
        self._emit("UPDATE_STARTED", Severity.WARNING, {"from": info.current, "to": to})
        try:
            await system.update_start(target)
        except SystemActionError as exc:
            raise CommandError(ErrorCode.INTERNAL, str(exc)) from None
        self.update = {**(self.update or {}), "running": True, "target": to, "lines": []}
        self._publish("admin", self._admin_data())
        self._tasks.append(asyncio.create_task(self._update_watch(system), name="update"))
        return {"update": self.update}

    async def _update_watch(self, system: SystemControl) -> None:
        """Show the last lines of the update until it ends (the device then reboots)."""
        while self.update is not None and self.update.get("running"):
            await asyncio.sleep(2)
            try:
                status = await system.update_status()
            except SystemActionError:
                continue
            if self.update is None:
                return
            self.update = {**self.update, "lines": status.get("lines", [])}
            if status.get("active") not in ("active", "activating"):
                self.update["running"] = False
            self._publish("admin", self._admin_data())

    async def cmd_calibrate_begin(self) -> dict[str, Any]:
        self.admin["calibration"] = {"step": "SOURCE", "captures": {}}
        self.admin["error"] = ""
        self._publish("admin", self._admin_data())
        return {}

    async def cmd_calibrate_capture(self) -> dict[str, Any]:
        cal = self.admin.get("calibration")
        if not cal or cal["step"] not in ("SOURCE", "TARGET"):
            raise CommandError(ErrorCode.INVALID_STATE, "start the calibration first")
        role = Port(cal["step"])
        try:
            capture = await self.backend.calibration_capture(role)
        except ValueError as exc:
            self.admin["error"] = str(exc)
            self._publish("admin", self._admin_data())
            raise CommandError(ErrorCode.INVALID_ARGS, str(exc)) from None
        other = cal["captures"].get("SOURCE")
        if role is Port.TARGET and other and other["id_path"] == capture.id_path:
            self.admin["error"] = "The TARGET port must be different from the SOURCE port."
            self._publish("admin", self._admin_data())
            raise CommandError(ErrorCode.INVALID_ARGS, self.admin["error"])
        cal["captures"][role.value] = capture.__dict__
        cal["step"] = "TARGET" if role is Port.SOURCE else "SAVE"
        self.admin["error"] = ""
        self._publish("admin", self._admin_data())
        return {"captured": capture.__dict__}

    async def cmd_calibrate_save(self) -> dict[str, Any]:
        cal = self.admin.get("calibration")
        if not cal or cal["step"] != "SAVE":
            raise CommandError(ErrorCode.INVALID_STATE, "capture both ports first")
        captures = {Port(k): CalibrationCapture(**v) for k, v in cal["captures"].items()}
        await self.backend.calibration_save(captures)
        self._emit("PORTS_CALIBRATED", data=cal["captures"])
        self._emit("CONFIG_CHANGED", data={"file": "device.json", "seal": "recreated"})
        cal["step"] = "DONE"
        self._publish("admin", self._admin_data())
        return {}

    async def cmd_calibrate_cancel(self) -> dict[str, Any]:
        self.admin["calibration"] = None
        self._publish("admin", self._admin_data())
        return {}

    async def cmd_shutdown(self, action: str = "poweroff") -> dict[str, Any]:
        self._emit("SHUTDOWN_REQUESTED", data={"action": action, "simulated": self.sim is not None})
        power = getattr(self.backend, "power", None)
        if power is not None and self.sim is None:
            task = asyncio.create_task(power(action), name="power")
            self._tasks.append(task)
        return {"simulated": self.sim is not None}

    async def cmd_reboot(self) -> dict[str, Any]:
        return await self.cmd_shutdown("reboot")

    # -- simulation ------------------------------------------------------------------------

    def _sim_data(self) -> dict[str, Any] | None:
        if self.sim is None:
            return None
        scenario = getattr(self.sim, "scenario", None)
        return {
            "scenario": scenario.name if scenario else "",
            "description": scenario.description if scenario else "",
            "devices": self.sim.devices(),
            "plugged": self.sim.plugged(),
            "temp_c": getattr(self.sim, "temp_c", 0),
        }

    async def cmd_sim_plug(self, port: str = "", device: str = "") -> dict[str, Any]:
        where = _sim_port(port)
        try:
            self.sim.plug(where, device)
        except (KeyError, ValueError) as exc:
            raise CommandError(ErrorCode.INVALID_ARGS, str(exc)) from None
        self._emit("SIM_ACTION", Severity.DEBUG, {"action": "plug", "port": port, "device": device})
        self._publish("sim", self._sim_data())
        return {}

    async def cmd_sim_unplug(self, port: str = "") -> dict[str, Any]:
        try:
            self.sim.unplug(_sim_port(port))
        except ValueError as exc:
            raise CommandError(ErrorCode.INVALID_ARGS, str(exc)) from None
        self._emit("SIM_ACTION", Severity.DEBUG, {"action": "unplug", "port": port})
        self._publish("sim", self._sim_data())
        return {}

    async def cmd_sim_violate(self, kind: str = "") -> dict[str, Any]:
        try:
            self.sim.violate(kind)
        except ValueError as exc:
            raise CommandError(ErrorCode.INVALID_ARGS, str(exc)) from None
        self._emit("SIM_ACTION", Severity.DEBUG, {"action": "violate", "kind": kind})
        await self.check_source_now()
        return {}

    async def cmd_sim_temperature(self, temp_c: float = 48.0) -> dict[str, Any]:
        self.sim.temp_c = float(temp_c)
        self._emit("SIM_ACTION", Severity.DEBUG, {"action": "temperature", "temp_c": temp_c})
        self._publish("sim", self._sim_data())
        return {}


def _sim_port(port: str) -> Port | None:
    if port == "OTHER":
        return None
    try:
        return Port(port)
    except ValueError:
        raise CommandError(ErrorCode.INVALID_ARGS, "port must be SOURCE, TARGET or OTHER") from None


def _kwargs(handler: Callable[..., Any], args: dict[str, Any]) -> dict[str, Any]:
    """Pass only the arguments a handler declares; unknown ones are an error."""
    import inspect

    params = inspect.signature(handler).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(args)
    unknown = set(args) - set(params)
    if unknown:
        raise CommandError(ErrorCode.INVALID_ARGS, f"unknown argument(s): {sorted(unknown)}")
    return dict(args)


def _summary(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    parts = []
    for key, value in list(data.items())[:3]:
        if isinstance(value, (dict, list)):
            continue
        parts.append(f"{key}={value}")
    return " ".join(parts)[:80]
