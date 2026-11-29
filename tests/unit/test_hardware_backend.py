"""Device backend pieces that do not need a kernel: calibration, pre-check, health, report."""

from __future__ import annotations

import asyncio
import subprocess

import pytest

from fieldimager.core.config import Config
from fieldimager.core.model import Check, CheckStatus, IntegrityResult
from fieldimager.core.states import Port
from fieldimager.daemon.hardware import HardwareBackend
from fieldimager.daemon.syscheck import SystemChecks
from fieldimager.devices.calibration import DeviceFile, load_device_file
from fieldimager.devices.manager import DeviceManager
from fieldimager.health.pi import PiHealth, PowerInfo
from fieldimager.report.session import build, write_report
from fieldimager.tools import admin
from tests.unit.fakesys import FakeSys

OK = CheckStatus.OK


def trusted(_paths):
    return IntegrityResult("TRUSTED", "1.0.0", (Check("CHK-001", "Manifest", OK, "ok"),))


class Runner:
    """Answers systemctl and dpkg-query like a converted FieldImager."""

    def __init__(self):
        self.answers = {
            ("is-enabled", "udisks2.service"): (1, "masked"),
            ("is-active", "udisks2.service"): (3, "inactive"),
            ("is-enabled", "lightdm.service"): (1, "disabled"),
            ("get-default",): (0, "multi-user.target"),
        }

    def __call__(self, argv, timeout=10):
        if argv[0].endswith("dpkg-query"):
            return 1, ""
        return self.answers.get(tuple(argv[1:]), (4, "not-found"))


def backend_for(fake: FakeSys, device_file: DeviceFile | None = None, runner=None):
    if device_file is not None:
        from fieldimager.devices.calibration import save_device_file

        save_device_file(fake.paths.device_json, device_file)
    manager = DeviceManager(
        fake.paths, DeviceFile({}), prober=lambda n: {}, set_ro=lambda n, ro: None
    )
    return HardwareBackend(
        fake.paths,
        Config(),
        manager=manager,
        checks=SystemChecks(fake.paths, runner or Runner()),
        health=PiHealth(fake.paths, run=lambda *a: ""),
        require_service_result=False,
        integrity_fn=trusted,
    )


@pytest.fixture
def fake(tmp_path):
    return FakeSys(tmp_path)


@pytest.mark.req("FR-001A")
def test_calibration_wizard_captures_both_paths_and_saves(fake):
    backend = backend_for(fake)
    assert not backend.calibrated()

    async def flow():
        fake.plug("sda", "xhci-hcd.0", "usb2", "1")
        backend.manager.scan_once()
        backend.manager.scan_once()
        src = await backend.calibration_capture(Port.SOURCE)
        with pytest.raises(ValueError, match="TARGET port first"):
            await backend.calibration_capture(Port.TARGET)  # same stick, still in SOURCE
        fake.plug("sdb", "xhci-hcd.1", "usb3", "1", serial="T2")  # USB 2 stick on TARGET
        backend.manager.scan_once()
        backend.manager.scan_once()
        tgt = await backend.calibration_capture(Port.TARGET)
        await backend.calibration_save({Port.SOURCE: src, Port.TARGET: tgt})
        return src, tgt

    src, tgt = asyncio.run(flow())
    assert src.extra["usb3"].endswith("xhci-hcd.0/usb2/2-1")
    assert src.extra["usb2"].endswith("xhci-hcd.0/usb1/1-1")
    assert tgt.extra["usb3"].endswith("xhci-hcd.1/usb4/4-1")  # found through the peer link
    assert tgt.warning  # linked at USB 2 speed
    saved = load_device_file(fake.paths.device_json)
    assert saved.calibrated and backend.calibrated()
    assert fake.paths.seal.exists()
    # the sticks already plugged in now have their roles
    assert backend.present(Port.SOURCE).node == "/dev/sda"
    assert backend.present(Port.TARGET).node == "/dev/sdb"


@pytest.mark.req("FR-001A")
def test_calibration_rejects_usb2_only_ports_and_ambiguity(fake):
    backend = backend_for(fake)

    async def capture():
        return await backend.calibration_capture(Port.SOURCE)

    fake.plug("sda", "xhci-hcd.1", "usb3", "2")  # the touch port: USB 2 only
    backend.manager.scan_once()
    backend.manager.scan_once()
    with pytest.raises(ValueError, match="USB 2 only"):
        asyncio.run(capture())
    fake.plug("sdb", "xhci-hcd.0", "usb2", "1", serial="B")
    backend.manager.scan_once()
    backend.manager.scan_once()
    with pytest.raises(ValueError, match="only one"):
        asyncio.run(capture())


@pytest.mark.req("FR-001A")
def test_an_empty_case_is_enough_to_calibrate_a_port(fake):
    backend = backend_for(fake)
    fake.plug("sda", "xhci-hcd.0", "usb2", "1", size=0)  # NVMe case without a usable disk
    backend.manager.scan_once()
    backend.manager.scan_once()
    capture = asyncio.run(backend.calibration_capture(Port.SOURCE))
    assert capture.extra["usb3"].endswith("xhci-hcd.0/usb2/2-1")


def calibrated_file(fake: FakeSys) -> DeviceFile:
    from fieldimager.devices.calibration import PortSpec

    return DeviceFile(
        {
            Port.SOURCE: PortSpec(
                "xhci-hcd.0",
                "s",
                fake.usb_device("xhci-hcd.0", "usb2", "1"),
                fake.usb_device("xhci-hcd.0", "usb1", "1"),
            ),
            Port.TARGET: PortSpec(
                "xhci-hcd.1",
                "t",
                fake.usb_device("xhci-hcd.1", "usb4", "1"),
                fake.usb_device("xhci-hcd.1", "usb3", "1"),
            ),
        },
        admin_pin="scrypt$1",
    )


def checks_by_id(groups):
    return {(c.id, c.label): c for g in groups for c in g.items}


@pytest.mark.req("FR-019", "FR-001B", "CHK-003", "CHK-004", "CHK-006", "CHK-007", "CHK-008")
def test_precheck_on_a_converted_device(fake):
    (fake.root / "etc/udev/rules.d").mkdir(parents=True)
    rule = fake.root / "etc/udev/rules.d/10-fieldimager-ro.rules"
    rule.write_text('SUBSYSTEMS=="usb", RUN+="/usr/sbin/blockdev --setro $devnode"\n')
    (fake.root / "etc/modprobe.d").mkdir(parents=True)
    (fake.root / "etc/modprobe.d/fieldimager.conf").write_text("install sg /bin/false\n")
    (fake.root / "proc/modules").write_text("ext4 1 0\n")
    (fake.root / "opt/fieldimager/system").mkdir(parents=True)
    (fake.root / "opt/fieldimager/system/forbidden-packages.txt").write_text("mdadm mdmonitor\n")
    backend = backend_for(fake, calibrated_file(fake))
    assert backend.calibrated() and backend.pin_hash() == "scrypt$1"
    checks = checks_by_id(asyncio.run(backend.precheck()))
    for key in (
        ("CHK-003", "Read-only rule"),
        ("CHK-004", "Automount"),
        ("CHK-005", "Forbidden services"),
        ("CHK-006", "sg module"),
        ("CHK-008", "Calibrated topology"),
        ("CHK-007", "SOURCE"),
        ("CHK-015", "Desktop mode"),
        ("CHK-009", "Internal storage"),
    ):
        assert checks[key].status is OK, (key, checks[key])
    assert checks[("CHK-011", "E01 tools")].status is CheckStatus.FAIL  # not in the fake root
    fake.plug("sda", "xhci-hcd.0", "usb2", "1")
    backend.manager.scan_once()
    backend.manager.scan_once()
    checks = checks_by_id(asyncio.run(backend.precheck()))
    assert checks[("CHK-007", "SOURCE")].status is CheckStatus.FAIL


@pytest.mark.req("CHK-008")
def test_missing_calibrated_port_is_a_topology_mismatch(fake, tmp_path):
    device = calibrated_file(fake)
    backend = backend_for(fake, device)
    import shutil

    shutil.rmtree(fake.bus_dir("xhci-hcd.1", "usb4"))
    assert backend._topology() == (False, "TARGET port not found")


@pytest.mark.req("CHK-004", "CHK-005", "CHK-015")
def test_precheck_catches_automount_services_and_desktop(fake):
    runner = Runner()
    runner.answers.update(
        {
            ("is-enabled", "udisks2.service"): (0, "enabled"),
            ("is-active", "udisks2.service"): (0, "active"),
            ("is-enabled", "lightdm.service"): (0, "enabled"),
            ("get-default",): (0, "graphical.target"),
        }
    )
    checks = SystemChecks(fake.paths, runner)
    assert checks.automount().status is CheckStatus.FAIL
    assert checks.desktop_mode().status is CheckStatus.FAIL
    assert checks.ro_rule().value == "missing"
    (fake.root / "proc/modules").write_text("sg 40960 0 - Live 0x0\n")
    assert checks.sg_module().value == "loaded"


@pytest.mark.req("FR-020", "CHK-012", "CHK-013")
def test_pi_health_reads_temperature_power_and_fan(fake):
    zone = fake.root / "sys/class/thermal/thermal_zone0"
    zone.mkdir(parents=True)
    (zone / "temp").write_text("71250\n")
    power = fake.root / "proc/device-tree/chosen/power"
    power.mkdir(parents=True)
    (power / "max_current").write_bytes((3000).to_bytes(4, "big"))
    answers = {"get_throttled": "throttled=0x50005", "get_config": "usb_max_current_enable=1"}
    pi = PiHealth(fake.paths, run=lambda *a: answers[a[0]])
    sample = pi.sample()
    assert sample.temp_c == pytest.approx(71.25)
    assert sample.undervoltage and sample.throttled and sample.warning
    assert sample.supply == "3 A" and not sample.fan  # hot and no fan driver
    info = pi.power()
    assert info.usb_max_current_forced and not info.five_amp and info.undervoltage_seen
    fan = fake.root / "sys/devices/platform/cooling_fan/hwmon/hwmon2"
    fan.mkdir(parents=True)
    (fan / "fan1_input").write_text("3200\n")
    assert pi.fan_ok(71)
    assert PowerInfo(-1, 0, False).supply_text() == "unknown"


@pytest.mark.req("FR-011")
def test_report_pdf_holds_the_key_facts(tmp_path):
    meta = {
        "session": "01JE5K7Q3M8V2T6N4R9W0XYZAB",
        "outcome": "completed",
        "options": {
            "case": "Caso São Paulo",
            "evidence": "EV-3",
            "operator": "D. Oliveira",
            "format": "E01",
            "compression": "fast",
        },
        "software": {"version": "1.0.0", "mode": "DEV", "backend": "device"},
        "source": {
            "model": "Samsung T7",
            "serial": "S6WX",
            "size_bytes": 500107862016,
            "sectors": 976773168,
            "partitions": [{"name": "sda1", "size_bytes": 1, "fs": "ntfs", "label": "Data"}],
        },
        "result": {
            "sha256": "ab" * 32,
            "md5": "cd" * 16,
            "bad_sectors": 2,
            "bad_ranges": [[100, 2]],
            "verify_method": "ewfverify",
            "verify_sha256": "ab" * 32,
            "verify_ok": True,
            "file": "x.E01",
        },
    }
    doc = build(meta, {"events": 42, "final_hash": "ef" * 32, "file_sha256": "12" * 32})
    text = " ".join(" ".join(line.text.split()) for line in doc.lines)
    for needle in (
        "COMPLETED",
        "DEV BUILD",
        "Caso São Paulo",
        "S6WX",
        "LBA 100 + 2",
        "VERIFIED",
        "efef efef",
        "not a certified hardware write",
    ):
        assert needle in text, needle
    out = tmp_path / "r.pdf"
    write_report(out, meta, None)
    data = out.read_bytes()
    assert data.startswith(b"%PDF-1.4") and data.rstrip().endswith(b"%%EOF")
    pdftotext = __import__("shutil").which("pdftotext")
    if pdftotext:
        plain = subprocess.run([pdftotext, str(out), "-"], capture_output=True, text=True).stdout
        assert "Caso São Paulo" in plain and "Session report" in plain


@pytest.mark.req("SR-016")
def test_admin_set_pin_keeps_calibration_and_reseals(fake, monkeypatch):
    from fieldimager.core.pin import check_pin
    from fieldimager.devices.calibration import save_device_file

    save_device_file(fake.paths.device_json, calibrated_file(fake))
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("4321\n4321\n"))
    monkeypatch.setattr(admin, "systemctl", lambda *a: 0)
    assert admin.main(["--root", str(fake.root), "set-pin", "--stdin"]) == 0
    saved = load_device_file(fake.paths.device_json)
    assert saved.calibrated and check_pin("4321", saved.admin_pin)
    assert fake.paths.seal.exists()
    assert "PIN changed" in (fake.paths.var / "admin.log").read_text()
    assert admin.main(["--root", str(fake.root), "reset-calibration"]) == 0
    assert not load_device_file(fake.paths.device_json).calibrated
