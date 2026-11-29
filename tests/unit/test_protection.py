"""SOURCE checks and mount detection on a fake tree (SDD 12.3, FR-004)."""

from __future__ import annotations

import os

import pytest

from fieldimager.devices.sysfs import identity, read_disk
from fieldimager.protection.mounts import all_mounts, parse_mountinfo
from fieldimager.protection.source import check_source
from tests.unit.fakesys import FakeSys

MOUNTINFO = (
    "22 1 259:2 / / rw,relatime shared:1 - ext4 /dev/mmcblk0p2 rw\n"
    "36 22 8:1 / /media/usb\\040stick rw,relatime shared:2 - exfat /dev/sda1 rw\n"
    "broken line\n"
)


def test_mountinfo_parsing():
    entries = parse_mountinfo(MOUNTINFO)
    assert [(e.devnum, e.mount_point, e.fs) for e in entries] == [
        ("259:2", "/", "ext4"),
        ("8:1", "/media/usb stick", "exfat"),
    ]


@pytest.mark.req("FR-004")
def test_mounts_of_other_namespaces_are_seen(tmp_path):
    proc = tmp_path / "proc"
    for pid, ns, text in (
        ("self", "mnt:[1]", "22 1 259:2 / / rw - ext4 /dev/root rw\n"),
        ("1", "mnt:[1]", "22 1 259:2 / / rw - ext4 /dev/root rw\n"),
        ("4242", "mnt:[2]", "40 1 8:17 / /hidden rw - ext4 /dev/sdb1 rw\n"),
    ):
        (proc / pid / "ns").mkdir(parents=True)
        os.symlink(ns, proc / pid / "ns" / "mnt")
        (proc / pid / "mountinfo").write_text(text)
    assert {m.devnum for m in all_mounts(proc)} == {"259:2", "8:17"}


@pytest.fixture
def source(tmp_path):
    fake = FakeSys(tmp_path)
    fake.plug("sda", ro=True, partitions=(1 << 30, 2 << 30))
    disk = read_disk(fake.paths, "sda")
    return fake, disk, identity(fake.paths, disk)


def check(fake, disk, ident, on_port=True, ioctl=True):
    return check_source(fake.paths, disk, ident, lambda d: on_port, lambda node: ioctl)


@pytest.mark.req("FR-004", "SR-002")
def test_protected_source_passes(source):
    fake, disk, ident = source
    state = check(fake, disk, ident)
    assert state.ok and state.parts_ro == (True, True)


@pytest.mark.req("FR-004", "SR-002")
def test_each_violation_is_detected(source):
    fake, disk, ident = source
    fake.set_ro("sda2", False)
    assert check(fake, disk, ident).violation()[0] == "SOURCE_RW_DETECTED"
    fake.set_ro("sda2", True)
    assert check(fake, disk, ident, ioctl=False).violation()[0] == "SOURCE_RW_DETECTED"
    fake.mount("8:2")
    assert check(fake, disk, ident).violation()[0] == "SOURCE_MOUNT_DETECTED"
    (fake.root / "proc/self/mountinfo").write_text("")
    holder = (fake.root / "sys/block/sda").resolve() / "sda1" / "holders" / "dm-0"
    holder.mkdir()
    assert check(fake, disk, ident).violation()[0] == "SOURCE_HOLDER_DETECTED"
    holder.rmdir()
    assert check(fake, disk, ident, on_port=False).violation()[0] == "UNAUTHORIZED_PORT_DEVICE"
    size = (fake.root / "sys/block/sda").resolve() / "size"
    size.write_text("12\n")
    assert check(fake, disk, ident).violation()[0] == "SOURCE_IDENTITY_CHANGED"


@pytest.mark.req("FR-004")
def test_a_vanished_source_fails_closed(source):
    fake, disk, ident = source
    fake.unplug("sda")
    state = check(fake, disk, ident)
    assert not state.ok and not state.on_source_port


@pytest.mark.req("FR-006A", "FR-006D")
def test_failed_mount_puts_the_target_back_to_read_only(tmp_path, monkeypatch):
    from fieldimager.protection import target

    calls = []

    def failing_run(argv, timeout=60):
        calls.append(argv[0])
        raise target.TargetError("mount: wrong fs type")

    monkeypatch.setattr(target, "_run", failing_run)
    flags = []
    with pytest.raises(target.TargetError, match="wrong fs type"):
        target.grant_and_mount(
            "/dev/sdb", "/dev/sdb1", "exfat", tmp_path / "t", lambda n, ro: flags.append((n, ro))
        )
    assert flags == [
        ("/dev/sdb", False),
        ("/dev/sdb1", False),
        ("/dev/sdb1", True),
        ("/dev/sdb", True),
    ]
    assert calls == [target.MOUNT]


def test_target_commands_report_their_error(tmp_path):
    from fieldimager.protection import target

    with pytest.raises(target.TargetError):
        target._run([str(tmp_path / "missing-binary")])
    with pytest.raises(target.TargetError):
        target._run(["/bin/sh", "-c", "exit 3"])
    assert not target.is_mount_point(tmp_path / "nowhere")


@pytest.mark.req("FR-006E", "SR-004")
def test_repair_opens_only_the_target_for_the_checker(monkeypatch):
    import subprocess

    from fieldimager.protection import target

    runs = []

    def fake_run(argv, **kwargs):
        runs.append(argv)
        code = 1 if argv[0].endswith("fsck.exfat") else 8
        return subprocess.CompletedProcess(argv, code, "fixed: 1 error\n", "")

    monkeypatch.setattr(target.subprocess, "run", fake_run)
    flags = []
    last = target.repair("/dev/sdb", "/dev/sdb1", "exfat", lambda n, ro: flags.append((n, ro)))
    assert last == "fixed: 1 error"
    assert runs == [["/usr/sbin/fsck.exfat", "-y", "/dev/sdb1"]]
    assert flags == [
        ("/dev/sdb", False),
        ("/dev/sdb1", False),
        ("/dev/sdb1", True),
        ("/dev/sdb", True),
    ]
    flags.clear()
    with pytest.raises(target.TargetError, match="exit 8"):
        target.repair("/dev/sdb", "/dev/sdb", "ext4", lambda n, ro: flags.append((n, ro)))
    assert runs[-1] == ["/usr/sbin/e2fsck", "-f", "-y", "/dev/sdb"]
    assert flags == [("/dev/sdb", False), ("/dev/sdb", True)]  # back to RO on failure too
    with pytest.raises(target.TargetError, match="no checker"):
        target.repair("/dev/sdb", "/dev/sdb1", "vfat", lambda n, ro: None)
