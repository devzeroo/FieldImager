"""The device backend on a real kernel, with loop devices as SOURCE and TARGET (SDD 21.1, 21.2)."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from fieldimager.core.config import Config
from fieldimager.core.model import Check, CheckStatus, IntegrityResult
from fieldimager.core.paths import HostPaths
from fieldimager.core.states import Port
from fieldimager.daemon import policy
from fieldimager.daemon.backend import AcquisitionPlan, Progress
from fieldimager.daemon.hardware import HardwareBackend
from fieldimager.daemon.syscheck import SystemChecks
from fieldimager.devices.calibration import DeviceFile
from fieldimager.devices.manager import DeviceManager
from fieldimager.protection import blockdev
from tests.integration.loopdev import Loops, image_of, needs_loop

pytestmark = needs_loop


class PassingChecks(SystemChecks):
    """The appliance's system checks pass; this host is not a FieldImager."""

    def __getattribute__(self, name):
        if name in ("ro_rule", "automount", "forbidden", "sg_module", "desktop_mode"):
            return lambda: Check("CHK-TEST", name, CheckStatus.OK, "test")
        return super().__getattribute__(name)


def trusted(_paths):
    return IntegrityResult("DEV", "test", (Check("CHK-001", "test", CheckStatus.OK, "test"),))


@pytest.fixture
def loops(tmp_path):
    media = Loops(tmp_path)
    yield media
    media.cleanup()


@pytest.fixture
def rig(tmp_path, loops):
    source = loops.make(48, partition=True, fs="ext4", label="Evidence")
    # Random bytes after the file system, so the image hash depends on real content.
    with open(image_of(source), "r+b") as handle:
        handle.seek(40 << 20)
        handle.write(os.urandom(4 << 20))
    target = loops.make(256, partition=True, fs="ext4", label="TargetMedia")
    names = {Path(source).name: Port.SOURCE, Path(target).name: Port.TARGET}
    paths = HostPaths(
        Path("/"), run_dir=tmp_path / "run", var_dir=tmp_path / "var", etc_dir=tmp_path / "etc"
    )
    manager = DeviceManager(
        paths,
        DeviceFile({}),
        pattern=re.compile("^(" + "|".join(names) + ")$"),
        usb_only=False,
        classifier=lambda disk: (names.get(disk.name), False),
    )
    backend = HardwareBackend(
        paths,
        Config(),
        manager=manager,
        checks=PassingChecks(paths),
        require_service_result=False,
        integrity_fn=trusted,
    )
    manager.scan_once()
    events = manager.scan_once()
    assert {e.port for e in events} == {Port.SOURCE, Port.TARGET}
    return backend, source, target, tmp_path


def run(coro):
    return asyncio.run(coro)


@pytest.mark.req("FR-002", "SR-001")
def test_new_media_are_set_read_only_disk_and_partitions(rig):
    _backend, source, target, _ = rig
    for node in (source, f"{source}p1", target, f"{target}p1"):
        assert blockdev.get_ro(node), node
        assert Path(f"/sys/class/block/{Path(node).name}/ro").read_text().strip() == "1"


@pytest.mark.req("FR-004", "FR-001")
def test_source_protection_check_passes_then_detects_setrw_and_mount(rig, tmp_path):
    backend, source, _, _ = rig
    info = backend.present(Port.SOURCE)
    assert info is not None and info.node == source
    state = run(backend.check_protection(info))
    assert state.ok, state
    # The kernel keeps a partition read-only while its disk is: an attacker clears both.
    subprocess.run(["blockdev", "--setrw", source], check=True)
    subprocess.run(["blockdev", "--setrw", f"{source}p1"], check=True)
    state = run(backend.check_protection(info))
    assert not state.ok and state.violation()[0] == "SOURCE_RW_DETECTED"
    subprocess.run(["blockdev", "--setro", source], check=True)
    subprocess.run(["blockdev", "--setro", f"{source}p1"], check=True)
    assert run(backend.check_protection(info)).ok
    where = tmp_path / "manual"
    where.mkdir()
    subprocess.run(["mount", "-o", "ro,noload", f"{source}p1", str(where)], check=True)
    try:
        state = run(backend.check_protection(info))
        assert state.mounted and state.violation()[0] == "SOURCE_MOUNT_DETECTED"
    finally:
        subprocess.run(["umount", str(where)], check=True)
    assert run(backend.check_protection(info)).ok


@pytest.mark.req("FR-006", "FR-006A", "FR-006C", "FR-006D", "SR-004")
def test_target_is_granted_mounted_and_ejected(rig):
    backend, source, target, _ = rig
    info = backend.present(Port.TARGET)
    src = backend.present(Port.SOURCE)
    free = run(backend.target_free_bytes(info))
    assert free > 150 << 20
    decision = policy.evaluate_target(info, src, free, Config())
    assert decision.ok, decision.fix
    where = run(backend.mount_target(info))
    assert where.is_mount()
    assert not blockdev.get_ro(f"{target}p1") and not blockdev.get_ro(target)
    assert blockdev.get_ro(source) and blockdev.get_ro(f"{source}p1")  # SOURCE untouched
    mount = next(m for m in Path("/proc/self/mounts").read_text().splitlines() if str(where) in m)
    assert {"nosuid", "nodev", "noexec", "noatime"} <= set(mount.split()[3].split(","))
    run(backend.eject_target())
    assert not where.is_mount()
    assert blockdev.get_ro(f"{target}p1") and blockdev.get_ro(target)


@pytest.mark.req("FR-006", "SR-004A")
def test_wrong_label_or_unsupported_fs_is_rejected(tmp_path, loops):
    wrong = loops.make(64, partition=True, fs="ext4", label="targetmedia")
    names = {Path(wrong).name: Port.TARGET}
    paths = HostPaths(Path("/"), run_dir=tmp_path / "run", var_dir=tmp_path / "v")
    manager = DeviceManager(
        paths,
        DeviceFile({}),
        pattern=re.compile(f"^{Path(wrong).name}$"),
        usb_only=False,
        classifier=lambda disk: (names.get(disk.name), False),
    )
    manager.scan_once()
    manager.scan_once()
    info = manager.present(Port.TARGET)
    assert info.partitions[0].label == "targetmedia"
    backend = HardwareBackend(
        paths, Config(), manager=manager, require_service_result=False, integrity_fn=trusted
    )
    assert run(backend.target_free_bytes(info)) == 0
    decision = policy.evaluate_target(
        info, info.__class__(**{**info.__dict__, "serial": "x"}), 0, Config()
    )
    assert not decision.ok
    assert any(c.id == "TGT_LABEL" and c.status is CheckStatus.FAIL for c in decision.checks)


def _plan(backend, target_dir: Path, image_format: str, md5: bool = True) -> AcquisitionPlan:
    return AcquisitionPlan(
        source=backend.present(Port.SOURCE),
        target_dir=target_dir,
        base_name="case_ev",
        image_format=image_format,
        compression="fast",
        md5=md5,
        block_size=4 << 20,
        bad_sector_limit=16,
        segment_bytes=1 << 20,
        case="Caso São Paulo",
        evidence="EV-1",
        examiner="Tester",
    )


def _expected(source: str) -> tuple[str, str]:
    data = Path(image_of(source)).read_bytes()
    return hashlib.sha256(data).hexdigest(), hashlib.md5(data, usedforsecurity=False).hexdigest()


@pytest.mark.req("FR-007", "FR-009", "FR-009A", "FR-010")
def test_raw_acquisition_and_verification(rig):
    backend, source, _, _ = rig
    where = run(backend.mount_target(backend.present(Port.TARGET)))
    plan = _plan(backend, where / "FI_test", "RAW")
    seen: list[Progress] = []

    async def go():
        abort = asyncio.Event()
        read = await backend.acquire(plan, seen.append, abort)
        verify = await backend.verify(plan, read, seen.append, abort)
        return read, verify

    try:
        read, verify = run(go())
        sha, md5 = _expected(source)
        assert (read.sha256, read.md5) == (sha, md5)
        assert read.files == ("case_ev.dd",)
        assert (where / "FI_test" / "case_ev.dd").stat().st_size == plan.source.size_bytes
        assert verify.match and verify.method == "re-read" and verify.sha256 == sha
        assert seen and seen[-1].phase == "verifying"
        assert any(p.phase == "reading" and p.bytes == plan.source.size_bytes for p in seen)
    finally:
        run(backend.eject_target())


@pytest.mark.req("FR-008", "FR-009A")
@pytest.mark.skipif(shutil.which("ewfacquirestream") is None, reason="needs ewf-tools")
def test_e01_acquisition_and_ewfverify(rig):
    backend, source, _, _ = rig
    where = run(backend.mount_target(backend.present(Port.TARGET)))
    plan = _plan(backend, where / "FI_e01", "E01")

    async def go():
        abort = asyncio.Event()
        read = await backend.acquire(plan, lambda p: None, abort)
        verify = await backend.verify(plan, read, lambda p: None, abort)
        return read, verify

    try:
        read, verify = run(go())
        sha, md5 = _expected(source)
        assert read.sha256 == sha and read.md5 == md5
        assert (
            read.files[0] == "case_ev.E01" and read.segments >= 4
        )  # 4 MiB of random data in 1 MiB segments
        assert read.tool_exit == 0
        assert read.command[0].endswith("ewfacquirestream") and "-B" not in read.command
        assert verify.match and verify.method == "ewfverify" and verify.md5 == md5
    finally:
        run(backend.eject_target())


@pytest.mark.req("FR-010A")
def test_abort_leaves_incomplete_file(rig):
    backend, _, _, _ = rig
    where = run(backend.mount_target(backend.present(Port.TARGET)))
    plan = _plan(backend, where / "FI_abort", "RAW")

    async def go():
        abort = asyncio.Event()
        task = asyncio.create_task(backend.acquire(plan, lambda p: abort.set(), abort))
        with pytest.raises(asyncio.CancelledError):
            await task

    try:
        run(go())
        names = sorted(p.name for p in (where / "FI_abort").iterdir())
        assert names == ["case_ev.dd.INCOMPLETE"]
    finally:
        run(backend.eject_target())


@pytest.mark.req("FR-001C")
def test_removal_is_reported(rig, loops):
    backend, source, _, _ = rig
    manager = backend.manager
    subprocess.run(["losetup", "-d", source], check=True)
    events = manager.scan_once()
    assert [(e.kind, e.port) for e in events] == [("removed", Port.SOURCE)]
    loops.devices.remove(source)


class LoopBackend(HardwareBackend):
    """Ports come from the classifier, so the calibration file is not needed."""

    def calibrated(self) -> bool:
        return True

    def _topology(self):
        return True, "matches"


async def _until(controller, state, timeout=30.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while controller.state is not state:
        if loop.time() > end:
            raise AssertionError(f"state is {controller.state}, wanted {state}")
        await asyncio.sleep(0.05)


@pytest.mark.req("FR-011", "FR-012", "FR-021", "FR-023")
def test_full_session_on_loop_devices_writes_the_package(tmp_path, loops):
    from fieldimager.audit.verify import verify_log
    from fieldimager.core.clock import SystemClock
    from fieldimager.core.states import State
    from fieldimager.daemon.controller import Controller

    names: dict[str, Port] = {}
    paths = HostPaths(
        Path("/"), run_dir=tmp_path / "run", var_dir=tmp_path / "var", etc_dir=tmp_path / "etc"
    )
    manager = DeviceManager(
        paths,
        DeviceFile({}),
        pattern=re.compile(r"^loop\d+$"),
        usb_only=False,
        classifier=lambda disk: (names.get(disk.name), False),
        interval_s=0.1,
    )
    backend = LoopBackend(
        paths,
        Config(),
        manager=manager,
        checks=PassingChecks(paths),
        require_service_result=False,
        integrity_fn=trusted,
    )
    controller = Controller(backend, Config(), SystemClock(), tmp_path / "state")

    async def flow():
        await controller.start()
        try:
            assert controller.state is State.PRECHECK, controller.check_groups
            await controller.handle("confirm_clock", {"confirmed": True})
            assert controller.state is State.WAIT_SOURCE, controller._checks_data()
            source = loops.make(32, partition=True, fs="ext4", label="Evidence")
            names[Path(source).name] = Port.SOURCE
            await _until(controller, State.WAIT_TARGET)
            target = loops.make(128, partition=True, fs="ext4", label="TargetMedia")
            names[Path(target).name] = Port.TARGET
            await _until(controller, State.ACQUISITION_OPTIONS)
            await controller.handle(
                "set_options",
                {"case": "C-1", "evidence": "EV-1", "operator": "Tester", "format": "RAW"},
            )
            await controller.handle("review", {})
            await controller.handle("start_acquisition", {})
            await _until(controller, State.COMPLETED, 60)
            result = dict(controller.result)
            folder = paths.target_mount / result["folder"]
            files = sorted(p.name for p in folder.iterdir())
            log_ok = verify_log(folder / "audit_log.jsonl", anchor=folder / "audit_log.sha256")
            await controller.handle("eject_target", {})
            await _until(controller, State.EJECTED)
            return result, files, log_ok, source, target
        finally:
            await controller.stop()

    result, files, log_ok, source, target = run(flow())
    assert result["outcome"] == "verified" and result["verify_ok"]
    assert result["sha256"] == hashlib.sha256(image_of(source).read_bytes()).hexdigest()
    assert {
        result["file"],
        "audit_log.jsonl",
        "audit_log.sha256",
        "session_metadata.json",
        "session_report.pdf",
        "hashes.txt",
    } <= set(files)
    assert log_ok.complete, log_ok.to_dict()
    assert blockdev.get_ro(target) and blockdev.get_ro(f"{target}p1")


@pytest.mark.req("FR-006E", "SR-004")
def test_a_dirty_target_is_repaired_and_left_read_only(tmp_path, loops):
    disk = loops.make(256, partition=True, fs="ext4", label="TargetMedia")
    part = f"{disk}p1"
    subprocess.run(["debugfs", "-w", "-R", "ssv state 0", part], check=True, capture_output=True)
    names = {Path(disk).name: Port.TARGET}
    paths = HostPaths(Path("/"), run_dir=tmp_path / "run", var_dir=tmp_path / "v")
    manager = DeviceManager(
        paths,
        DeviceFile({}),
        pattern=re.compile(f"^{Path(disk).name}$"),
        usb_only=False,
        classifier=lambda d: (names.get(d.name), False),
    )
    manager.scan_once()
    manager.scan_once()
    info = manager.present(Port.TARGET)
    assert info.partitions[0].dirty and blockdev.get_ro(disk) and blockdev.get_ro(part)
    backend = HardwareBackend(
        paths, Config(), manager=manager, require_service_result=False, integrity_fn=trusted
    )
    source = info.__class__(
        **{**info.__dict__, "serial": "x", "node": "/dev/sdz", "size_bytes": 16 << 20}
    )
    decision = policy.evaluate_target(info, source, run(backend.target_free_bytes(info)), Config())
    assert not decision.ok and decision.repairable
    fixed, last = run(backend.repair_target(info))
    assert not fixed.partitions[0].dirty, last
    assert blockdev.get_ro(disk) and blockdev.get_ro(part)  # read-only again
    assert not manager.rw_allowed
    free = run(backend.target_free_bytes(fixed))
    assert policy.evaluate_target(fixed, source, free, Config()).ok
