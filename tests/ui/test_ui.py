"""Headless UI tests: every screen renders from real snapshots, holds need a hold, and the
socket client follows a running daemon (SDD 9, 10; NFR-001, NFR-009, NFR-011)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtQuick", reason="PySide6 is needed for the UI tests")

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from fieldimager.tools import ui_preview

ROOT = Path(__file__).resolve().parents[2]

EXPECTED = {
    "boot": "BootScreen",
    "s1-clock": "PrecheckScreen",
    "s1-ready": "PrecheckScreen",
    "s2-source": "SourceScreen",
    "s3-rejected": "TargetScreen",
    "s3-dirty": "TargetScreen",
    "s3-authorized": "TargetScreen",
    "s4-options": "OptionsScreen",
    "s5-review": "ReviewScreen",
    "s6-reading": "AcquisitionScreen",
    "s6-verifying": "AcquisitionScreen",
    "s7-complete": "CompleteScreen",
    "s7-ejected": "CompleteScreen",
    "x1-fault": "FaultScreen",
    "x1-acknowledged": "FaultScreen",
    "x4-aborted": "StoppedScreen",
    "sim-drawer": "PrecheckScreen",
    "x2-untrusted": "UntrustedScreen",
    "x3-not-calibrated": "TopologyScreen",
    "pin-pad": "TopologyScreen",
    "a1-admin": "AdminScreen",
    "a1-network": "AdminScreen",
    "a1-network-scrolled": "AdminScreen",
    "clock-dialog": "TopologyScreen",
    "a1-calibration": "AdminScreen",
    "x3-topology": "TopologyScreen",
}


@pytest.fixture(scope="module")
def shots():
    return ui_preview.collect(time_scale=8000.0)


def app() -> QGuiApplication:
    return QGuiApplication.instance() or QGuiApplication(sys.argv[:1])


@pytest.mark.req("FR-022", "NFR-009", "NFR-011")
def test_every_screen_renders_without_qml_warnings(shots, tmp_path):
    results = ui_preview.render(shots, None, settle=0.05)
    assert set(results) == set(EXPECTED)
    for name, rendered in results.items():
        assert rendered.warnings == [], name
        assert rendered.screen == EXPECTED[name], name


@pytest.mark.req("NFR-009")
def test_device_resolution_renders(shots, tmp_path):
    one = [s for s in shots if s.name == "s6-reading"]
    results = ui_preview.render(one, tmp_path, scale=1.5, settle=0.05)
    assert results["s6-reading"].warnings == []
    from PySide6.QtGui import QImage

    image = QImage(str(tmp_path / "s6-reading.png"))
    assert (image.width(), image.height()) == (1920, 1200)


class _Window:
    """Main.qml with a stand-in client, for interaction tests."""

    def __init__(self, snap):
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlApplicationEngine

        from fieldimager.ui.app import MAIN_QML

        app()
        self.client = _client_class()(snap)
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("daemon", self.client)
        self.engine.rootContext().setContextProperty("fieldimagerKeyboard", False)
        self.engine.load(QUrl.fromLocalFile(str(MAIN_QML)))
        self.window = self.engine.rootObjects()[0]
        self.window.setProperty("width", 1280)
        self.window.setProperty("height", 800)
        self.wait(0.1)

    def wait(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app().processEvents()
            time.sleep(0.01)

    def center(self, name):
        item = self.window.findChild(QQuickItem, name)
        assert item is not None, name
        point = item.mapToScene(item.boundingRect().center())
        return QPoint(int(point.x()), int(point.y()))

    def close(self):
        self.window.close()
        self.engine.deleteLater()


def _client_class():
    from PySide6.QtCore import Property, Signal, Slot

    class Client(QObject):
        snapChanged = Signal()
        connectedChanged = Signal()
        result = Signal(int, bool, "QVariantMap", "QVariantMap")

        def __init__(self, snap):
            super().__init__()
            self._snap = snap
            self.sent = []

        @Property("QVariantMap", notify=snapChanged)
        def snap(self):
            return self._snap

        @Property(bool, notify=connectedChanged)
        def connected(self):
            return True

        @Slot(str, result=int)
        @Slot(str, "QVariantMap", result=int)
        def send(self, cmd, args=None):
            self.sent.append((cmd, dict(args or {})))
            return len(self.sent)

    return Client


@pytest.mark.req("NFR-001")
def test_start_needs_a_full_hold(shots):
    review = next(s for s in shots if s.name == "s5-review")
    w = _Window(review.snap)
    try:
        where = w.center("hold")
        QTest.mousePress(w.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, where)
        w.wait(0.5)
        QTest.mouseRelease(
            w.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, where
        )
        w.wait(0.1)
        assert [c for c, _ in w.client.sent] == []

        QTest.mousePress(w.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, where)
        w.wait(1.7)
        QTest.mouseRelease(
            w.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, where
        )
        w.wait(0.1)
        assert [c for c, _ in w.client.sent] == ["start_acquisition"]
    finally:
        w.close()


@pytest.mark.req("SR-016")
def test_pin_mask_shows_one_dot_per_digit_typed(shots):
    pad_shot = next(s for s in shots if s.name == "pin-pad")
    w = _Window(pad_shot.snap)
    try:
        w.window.findChild(QQuickItem, "app").setProperty("pinOpen", True)
        pad = w.window.findChild(QQuickItem, "pinPad")
        dots = w.window.findChild(QQuickItem, "pinDots")

        def shown():
            return len([c for c in dots.childItems() if c.isVisible() and c.width() == 18])

        for typed in ("", "1234", "123456", "123456789012"):
            pad.setProperty("pin", typed)
            w.wait(0.05)
            assert shown() == len(typed), typed
    finally:
        w.close()


@pytest.mark.req("FR-013")
def test_a_dev_build_is_not_shown_as_trusted(shots):
    from PySide6.QtQuick import QQuickItem as Item

    snap = dict(next(s for s in shots if s.name == "x3-not-calibrated").snap)
    snap["integrity"] = {**snap.get("integrity", {}), "status": "DEV"}
    snap["meta"] = {**snap.get("meta", {}), "sim": False}  # as on the device
    w = _Window(snap)
    try:
        texts = [
            c.property("text")
            for c in w.window.findChildren(Item)
            if c.property("text") is not None and c.isVisible()
        ]
        assert "Dev build" in texts and "Trusted" not in texts
        assert not any("DEVELOPMENT BUILD" in str(t) for t in texts)  # the badge is enough
    finally:
        w.close()


@pytest.mark.req("FR-001A")
def test_calibration_says_to_tap_capture_and_names_ports_by_role(shots):
    from PySide6.QtQuick import QQuickItem as Item

    def visible_texts(item: Item) -> list[str]:
        # Walk the visual tree: Repeater-made items are not QObject children of the window.
        if not item.isVisible():
            return []
        own = [str(item.property("text"))] if item.property("text") is not None else []
        return own + [t for c in item.childItems() for t in visible_texts(c)]

    w = _Window(next(s for s in shots if s.name == "a1-calibration").snap)
    try:
        texts = visible_texts(w.window.contentItem())
        assert any("then tap Capture TARGET" in t for t in texts)
        # The reference Pi has no panel: ports are named by role, never by side.
        assert not any("panel" in t or "left" in t or "right" in t for t in texts)
    finally:
        w.close()


@pytest.mark.req("FR-024")
def test_the_top_bar_shows_the_zone_and_the_clock_opens_the_dialog(shots):
    snap = dict(next(s for s in shots if s.name == "x3-not-calibrated").snap)
    snap["clock"] = {"timezone": "Asia/Kolkata", "offset_s": 19800, "label": "GMT+5:30"}
    w = _Window(snap)
    try:
        zone = w.window.findChild(QQuickItem, "topClockZone")
        assert zone.property("text") == "GMT+5:30" and zone.isVisible()
        QTest.mouseClick(
            w.window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            w.center("topClock"),
        )
        w.wait(0.1)
        assert [c for c, _ in w.client.sent] == ["clock_zones"]
    finally:
        w.close()


@pytest.mark.req("SR-016")
def test_the_system_screen_has_a_visible_admin_button(shots):
    w = _Window(next(s for s in shots if s.name == "s1-clock").snap)
    try:
        QTest.mouseClick(
            w.window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            w.center("adminButton"),
        )
        w.wait(0.1)
        assert w.window.findChild(QQuickItem, "pinPad").isVisible()
    finally:
        w.close()


@pytest.mark.req("ADR-007", "SR-013")
def test_client_follows_a_running_daemon(tmp_path):
    from fieldimager.ui.client import DaemonClient

    socket = tmp_path / "control.sock"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    daemon = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "fieldimager.daemon",
            "--sim",
            str(ROOT / "sim" / "scenarios" / "happy_path.toml"),
            "--socket",
            str(socket),
            "--state-dir",
            str(tmp_path / "state"),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        app()
        client = DaemonClient(str(socket))
        results = []
        client.result.connect(lambda *r: results.append(r))
        client.start()

        def until(check, timeout=10.0):
            end = time.monotonic() + timeout
            while not check():
                assert time.monotonic() < end, client.snap.get("state")
                app().processEvents()
                time.sleep(0.01)

        def state():
            return (client.snap.get("state") or {}).get("state")

        until(lambda: client.connected)
        assert state() == "PRECHECK"
        assert client.snap["meta"]["sim"] is True

        client.send("confirm_clock", {"confirmed": True})
        until(lambda: state() == "WAIT_SOURCE")
        client.send("sim_plug", {"port": "SOURCE", "device": "t7"})
        until(lambda: state() == "WAIT_TARGET")
        assert client.snap["source"]["status"] == "protected"

        bad = client.send("start_acquisition", {})
        until(lambda: any(r[0] == bad for r in results))
        reply = next(r for r in results if r[0] == bad)
        assert reply[1] is False and reply[3]["code"] == "INVALID_STATE"
    finally:
        daemon.terminate()
        daemon.wait(timeout=10)


@pytest.mark.req("FR-006E")
def test_the_repair_button_asks_for_a_second_tap(shots):
    plain = _Window(next(s for s in shots if s.name == "s3-rejected").snap)
    try:
        assert not plain.window.findChild(QQuickItem, "repairButton").isVisible()
    finally:
        plain.close()
    w = _Window(next(s for s in shots if s.name == "s3-dirty").snap)
    try:
        assert w.window.findChild(QQuickItem, "repairButton").isVisible()
        for _ in range(2):
            QTest.mouseClick(
                w.window,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                w.center("repairButton"),
            )
            w.wait(0.1)
            if not w.client.sent:
                assert w.window.findChild(QQuickItem, "repairButton").property("text") == (
                    "Tap again to repair"
                )
        assert [c for c, _ in w.client.sent] == ["repair_target"]
    finally:
        w.close()


@pytest.mark.req("NFR-009")
def test_a_screen_taller_than_the_display_scrolls_with_a_drag(shots):
    fixed = _Window(next(s for s in shots if s.name == "s1-ready").snap)
    try:
        assert fixed.window.findChild(QQuickItem, "screenFlick").property("interactive") is False
    finally:
        fixed.close()
    w = _Window(next(s for s in shots if s.name == "a1-network").snap)
    try:
        flick = w.window.findChild(QQuickItem, "screenFlick")
        assert flick.property("interactive") is True
        assert flick.property("contentHeight") > flick.property("height") + 300
        start = w.center("screenFlick")
        QTest.mousePress(w.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        for step in range(1, 13):
            QTest.mouseMove(w.window, QPoint(start.x(), start.y() - 25 * step), 15)
        QTest.mouseRelease(
            w.window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(start.x(), start.y() - 300),
        )
        w.wait(0.3)
        assert flick.property("contentY") > 100
    finally:
        w.close()
