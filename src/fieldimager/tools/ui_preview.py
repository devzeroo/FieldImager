"""Render every UI screen offscreen from real simulation snapshots (development tool).

    python -m fieldimager.tools.ui_preview --out build/ui-preview

Each screen is reached by driving the daemon controller with the simulation backend, the
same code the device runs, and its snapshot is fed to the QML through a stand-in client.
The PNGs are for visual review against docs/ui/mockups.html; tests/ui uses the same
snapshots to check that every screen loads without QML errors.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from fieldimager.core.clock import SystemClock
from fieldimager.core.pin import hash_pin
from fieldimager.core.states import State
from fieldimager.daemon.controller import Controller
from fieldimager.daemon.main import SCENARIOS, sim_config
from fieldimager.daemon.system import zones
from fieldimager.sim.backend import SimBackend
from fieldimager.sim.scenario import Scenario, load_scenario

OPTIONS = {
    "case": "2026-0412",
    "evidence": "EV-03",
    "operator": "D. Oliveira",
    "description": "External SSD seized in lab 2",
}


@dataclass
class Shot:
    """One screen to render: a snapshot plus UI-only settings."""

    name: str
    snap: dict[str, Any]
    ui: dict[str, Any] = field(default_factory=dict)  # properties set on the QML app item


class Driver:
    def __init__(self, scenario: Scenario, tmp: Path, time_scale: float = 2000.0) -> None:
        self.scenario = replace(scenario, time_scale=time_scale, steps=())
        self.sim = SimBackend(self.scenario, tmp / "sim")
        self.controller = Controller(
            self.sim,
            sim_config(),
            SystemClock(),
            tmp / "state",
            pin_hash=hash_pin(self.scenario.admin_pin),
            sim=self.sim,
            publish=lambda t, d: None,
        )

    @property
    def state(self) -> State:
        return self.controller.state

    async def cmd(self, name: str, **args: Any) -> Any:
        return await self.controller.handle(name, args)

    async def until(self, check: Callable[[], bool], timeout: float = 30.0) -> None:
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while not check():
            if loop.time() > end:
                raise TimeoutError(f"state {self.state.value}")
            await asyncio.sleep(0.01)

    async def at(self, state: State) -> None:
        await self.until(lambda: self.state is state)

    async def plug(self, port: str, device: str, wait: State | None = None) -> None:
        await self.cmd("sim_plug", port=port, device=device)
        if wait:
            await self.at(wait)
        else:
            await asyncio.sleep(0.05)

    def fraction(self) -> float:
        p = self.controller.progress or {}
        return p.get("bytes", 0) / p["total"] if p.get("total") else 0.0

    async def start(self) -> None:
        await self.controller.start()
        await asyncio.sleep(0.05)  # let the first health sample arrive

    def snap(self) -> dict[str, Any]:
        return copy.deepcopy(json.loads(json.dumps(self.controller.snapshot(), default=str)))


Flow = Callable[[Driver, list[Shot]], Awaitable[None]]


async def main_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    boot = d.snap()
    boot["state"]["state"] = "BOOT"
    shots.append(Shot("boot", boot))
    shots.append(Shot("s1-clock", d.snap()))
    await d.cmd("confirm_clock", confirmed=True)
    shots.append(Shot("s1-ready", d.snap()))
    await d.plug("SOURCE", "t7", State.WAIT_TARGET)
    shots.append(Shot("s2-source", d.snap()))
    await d.plug("TARGET", "sandisk", State.TARGET_REJECTED)
    shots.append(Shot("s3-rejected", d.snap()))
    await d.cmd("sim_unplug", port="TARGET")
    await d.at(State.WAIT_TARGET)
    await d.plug("TARGET", "nvme", State.TARGET_REJECTED)
    shots.append(Shot("s3-dirty", d.snap()))
    await d.cmd("sim_unplug", port="TARGET")
    await d.at(State.WAIT_TARGET)
    await d.plug("TARGET", "passport", State.ACQUISITION_OPTIONS)
    shots.append(Shot("s3-authorized", d.snap()))
    await d.cmd("set_options", **OPTIONS)
    shots.append(Shot("s4-options", d.snap(), {"targetSeen": True}))
    await d.cmd("review")
    shots.append(Shot("s5-review", d.snap()))
    await d.cmd("start_acquisition")
    await d.until(lambda: d.fraction() >= 0.473)
    shots.append(Shot("s6-reading", d.snap()))
    await d.until(
        lambda: (d.controller.progress or {}).get("phase") == "verifying" and d.fraction() >= 0.3
    )
    shots.append(Shot("s6-verifying", d.snap()))
    await d.at(State.COMPLETED)
    shots.append(Shot("s7-complete", d.snap()))
    await d.cmd("eject_target")
    shots.append(Shot("s7-ejected", d.snap()))
    await d.controller.stop()


async def fault_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    await d.cmd("confirm_clock", confirmed=True)
    await d.plug("SOURCE", "t7", State.WAIT_TARGET)
    await d.plug("TARGET", "passport", State.ACQUISITION_OPTIONS)
    await d.cmd("set_options", **OPTIONS)
    await d.cmd("review")
    await d.cmd("start_acquisition")
    await d.until(lambda: d.fraction() >= 0.473)
    await d.cmd("sim_violate", kind="mount")
    await d.at(State.SESSION_COMPROMISED)
    shots.append(Shot("x1-fault", d.snap()))
    await d.cmd("acknowledge_fault")
    shots.append(Shot("x1-acknowledged", d.snap()))
    await d.controller.stop()


async def abort_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    await d.cmd("confirm_clock", confirmed=True)
    await d.plug("SOURCE", "t7", State.WAIT_TARGET)
    await d.plug("TARGET", "passport", State.ACQUISITION_OPTIONS)
    await d.cmd("set_options", **OPTIONS)
    await d.cmd("review")
    await d.cmd("start_acquisition")
    await d.until(lambda: d.fraction() >= 0.2)
    await d.cmd("abort")
    shots.append(Shot("x4-aborted", d.snap()))
    await d.controller.stop()


async def untrusted_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    shots.append(Shot("x2-untrusted", d.snap()))
    await d.controller.stop()


async def calibration_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    shots.append(Shot("x3-not-calibrated", d.snap()))
    shots.append(Shot("pin-pad", d.snap(), {"pin": True}))
    shots.append(Shot("clock-dialog", d.snap(), {"clock": True}))
    await d.cmd("admin_login", pin=d.scenario.admin_pin)
    shots.append(Shot("a1-admin", d.snap()))
    nearby = [
        {"ssid": f"Neighbour-{i:02d}", "signal": 70 - 4 * i, "security": "WPA2", "in_use": False}
        for i in range(12)
    ]
    d.controller.system.networks = d.controller.system.networks + nearby
    await d.cmd("wifi_scan")
    sim_password = "x" * 8  # the simulated network accepts any 8+ characters
    await d.cmd("wifi_connect", ssid="Lab-5G", password=sim_password, security="WPA2")
    await d.cmd("update_check")
    shots.append(Shot("a1-network", d.snap()))
    shots.append(Shot("a1-network-scrolled", d.snap(), {"scroll": "end"}))
    await d.cmd("calibrate_begin")
    await d.plug("SOURCE", "stick1")
    await d.cmd("calibrate_capture")
    await d.cmd("sim_unplug", port="SOURCE")
    shots.append(Shot("a1-calibration", d.snap()))
    await d.controller.stop()


async def topology_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    shots.append(Shot("x3-topology", d.snap()))
    await d.controller.stop()


async def drawer_flow(d: Driver, shots: list[Shot]) -> None:
    await d.start()
    await d.cmd("confirm_clock", confirmed=True)
    shots.append(Shot("sim-drawer", d.snap(), {"drawer": True}))
    await d.controller.stop()


FLOWS: list[tuple[str, Flow]] = [
    ("happy_path", main_flow),
    ("happy_path", fault_flow),
    ("happy_path", abort_flow),
    ("happy_path", drawer_flow),
    ("untrusted", untrusted_flow),
    ("not_calibrated", calibration_flow),
    ("topology_mismatch", topology_flow),
]


def collect(scenarios: Path = SCENARIOS, time_scale: float = 2000.0) -> list[Shot]:
    """Drive the controller through every flow and return the snapshots, in order."""
    shots: list[Shot] = []
    with tempfile.TemporaryDirectory(prefix="fieldimager-preview-") as tmp:
        for i, (name, flow) in enumerate(FLOWS):
            scenario = load_scenario(scenarios / f"{name}.toml")
            driver = Driver(scenario, Path(tmp) / str(i), time_scale)
            asyncio.run(flow(driver, shots))
    return shots


# -- rendering ------------------------------------------------------------------------


@dataclass
class Rendered:
    screen: str  # QML file the state mapped to, e.g. "OptionsScreen"
    warnings: list[str]


def render(
    shots: list[Shot], out: Path | None, scale: float = 1.0, settle: float = 0.6
) -> dict[str, Rendered]:
    """Load Main.qml once per shot; save PNGs when ``out`` is set."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem

    from fieldimager.ui.app import MAIN_QML

    class FakeClient(QObject):
        snapChanged = Signal()
        connectedChanged = Signal()
        result = Signal(int, bool, "QVariantMap", "QVariantMap")

        def __init__(self, snap: dict[str, Any]) -> None:
            super().__init__()
            self._snap = snap
            self.sent: list[tuple[str, dict[str, Any]]] = []

        @Property("QVariantMap", notify=snapChanged)
        def snap(self) -> dict[str, Any]:
            return self._snap

        @Property(bool, notify=connectedChanged)
        def connected(self) -> bool:
            return True

        @Slot(str, result=int)
        @Slot(str, "QVariantMap", result=int)
        def send(self, cmd: str, args: dict[str, Any] | None = None) -> int:
            self.sent.append((cmd, dict(args or {})))
            return len(self.sent)

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    results: dict[str, Rendered] = {}
    if out:
        out.mkdir(parents=True, exist_ok=True)
    for shot in shots:
        client = FakeClient(shot.snap)
        engine = QQmlApplicationEngine()
        messages: list[str] = []
        engine.warnings.connect(lambda errs, m=messages: m.extend(e.toString() for e in errs))
        engine.rootContext().setContextProperty("daemon", client)
        engine.rootContext().setContextProperty("fieldimagerKeyboard", False)
        engine.load(QUrl.fromLocalFile(str(MAIN_QML)))
        roots = engine.rootObjects()
        if not roots:
            results[shot.name] = Rendered("", messages or ["Main.qml did not load"])
            continue
        window = roots[0]
        window.setProperty("width", int(1280 * scale))
        window.setProperty("height", int(800 * scale))
        item = window.findChild(QQuickItem, "app")
        for key, value in shot.ui.items():
            if key == "pin":
                item.setProperty("pinOpen", True)
            elif key == "drawer":
                item.setProperty("drawerOpen", True)
            elif key == "clock":
                from PySide6.QtCore import Q_ARG, QMetaObject

                dialog = window.findChild(QQuickItem, "clockDialog")
                QMetaObject.invokeMethod(dialog, "open", Q_ARG("QVariant", zones()))
            elif key == "scroll":
                _settle(app, settle)
                flick = window.findChild(QQuickItem, "screenFlick")
                if flick is not None:
                    end = flick.property("contentHeight") - flick.property("height")
                    flick.setProperty("contentY", max(0.0, end))
            else:
                item.setProperty(key, value)
        _settle(app, settle)
        if out:
            window.grabWindow().save(str(out / f"{shot.name}.png"))
        loader = window.findChild(QObject, "screen")
        source = loader.property("source").toString() if loader else ""
        results[shot.name] = Rendered(Path(source).stem, messages)
        window.close()
        engine.deleteLater()
        _settle(app, 0.05)
    return results


def _settle(app: Any, seconds: float) -> None:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ui_preview", description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=Path("build/ui-preview"))
    parser.add_argument("--scale", type=float, default=1.0, help="1.5 renders 1920x1200")
    parser.add_argument("--only", help="render only shots whose name contains this text")
    args = parser.parse_args(argv)
    shots = collect()
    if args.only:
        shots = [s for s in shots if args.only in s.name]
    problems = 0
    for name, rendered in render(shots, args.out, args.scale).items():
        for message in rendered.warnings:
            problems += 1
            print(f"{name}: {message}", file=sys.stderr)
    print(
        f"{len(shots)} screens written to {args.out}"
        + (f", {problems} QML warnings" if problems else "")
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
