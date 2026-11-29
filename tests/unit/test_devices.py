"""Device Manager, sysfs topology, identity and calibration on a fake Pi 5 tree (FR-001, FR-002)."""

from __future__ import annotations

import json

import pytest

from fieldimager.core.errors import ConfigError
from fieldimager.core.states import Port
from fieldimager.devices import blkid
from fieldimager.devices.calibration import (
    DeviceFile,
    PortSpec,
    load_device_file,
    parse_device_file,
    save_device_file,
)
from fieldimager.devices.manager import DeviceManager
from fieldimager.devices.sysfs import (
    identity,
    peer_device_path,
    port_exists,
    read_disk,
    root_port_dir,
    scan_disks,
)
from tests.unit.fakesys import FakeSys


@pytest.fixture
def fake(tmp_path):
    return FakeSys(tmp_path)


def calibrated(fake: FakeSys) -> DeviceFile:
    return DeviceFile(
        {
            Port.SOURCE: PortSpec(
                "xhci-hcd.0",
                "src",
                fake.usb_device("xhci-hcd.0", "usb2", "1"),
                fake.usb_device("xhci-hcd.0", "usb1", "1"),
            ),
            Port.TARGET: PortSpec(
                "xhci-hcd.1",
                "tgt",
                fake.usb_device("xhci-hcd.1", "usb4", "1"),
                fake.usb_device("xhci-hcd.1", "usb3", "1"),
            ),
        }
    )


def manager(fake: FakeSys, device_file: DeviceFile | None = None, labels=None):
    calls: list[tuple[str, bool]] = []
    labels = labels or {}

    def prober(node: str) -> dict[str, str]:
        name = node.rsplit("/", 1)[-1]
        return labels.get(name, {})

    mgr = DeviceManager(
        fake.paths,
        device_file if device_file is not None else calibrated(fake),
        prober=prober,
        set_ro=lambda node, ro: calls.append((node.rsplit("/", 1)[-1], ro)),
    )
    return mgr, calls


@pytest.mark.req("FR-001")
def test_usb_place_and_identity_come_from_sysfs_and_udev(fake):
    fake.plug("sda", serial="S6WX", vendor="Samsung", model="Portable SSD T7")
    disk = read_disk(fake.paths, "sda")
    assert disk.usb.device.endswith("/xhci-hcd.0/usb2/2-1")
    assert disk.usb.root_port and disk.usb.bus == "usb2" and disk.usb.controller == "xhci-hcd.0"
    assert disk.usb.link == "USB 3 · 5 Gbps"
    assert [p.name for p in disk.partitions] == ["sda1"]
    assert disk.logical_sector == 512 and disk.physical_sector == 4096
    ident = identity(fake.paths, disk)
    assert ident.serial == "S6WX" and ident.model == "Portable SSD T7"
    assert ident.id_path.startswith("platform-xhci-hcd.0-usb-0:1:1.0")


@pytest.mark.req("FR-001")
def test_identity_falls_back_to_sysfs_without_udev(fake):
    fake.plug("sda", udev=False, serial="ABC", vendor="Kingston", model="DataTraveler")
    ident = identity(fake.paths, read_disk(fake.paths, "sda"))
    assert (ident.serial, ident.vendor, ident.model) == ("ABC", "Kingston", "DataTraveler")


@pytest.mark.req("FR-001A")
def test_peer_paths_pair_the_two_buses_of_a_connector(fake):
    usb3 = fake.usb_device("xhci-hcd.0", "usb2", "1")
    usb2 = fake.usb_device("xhci-hcd.0", "usb1", "1")
    assert peer_device_path(fake.paths, usb3) == usb2
    assert peer_device_path(fake.paths, usb2) == usb3
    # the touch port 3-2 has no USB 3 peer
    assert peer_device_path(fake.paths, fake.usb_device("xhci-hcd.1", "usb3", "2")) == ""
    assert root_port_dir(fake.paths, usb3).name == "usb2-port1"
    assert port_exists(fake.paths, usb3)


@pytest.mark.req("FR-001", "FR-002")
def test_manager_sets_ro_first_and_reports_after_a_second_scan(fake):
    mgr, calls = manager(fake)
    fake.plug("sda")
    assert mgr.scan_once() == []
    assert calls == [("sda", True), ("sda1", True)]  # protected before anything else
    events = mgr.scan_once()
    assert [(e.kind, e.port) for e in events] == [("added", Port.SOURCE)]
    assert mgr.present(Port.SOURCE).node == "/dev/sda"
    fake.unplug("sda")
    assert [(e.kind, e.port) for e in mgr.scan_once()] == [("removed", Port.SOURCE)]
    assert mgr.present(Port.SOURCE) is None


@pytest.mark.req("FR-001")
def test_roles_follow_the_physical_port_not_the_node_name(fake):
    mgr, _ = manager(fake)
    fake.plug("sda", "xhci-hcd.1", "usb4", "1", serial="T")  # TARGET plugged first
    fake.plug("sdb", "xhci-hcd.0", "usb2", "1", serial="S")
    mgr.scan_once()
    mgr.scan_once()
    assert mgr.present(Port.TARGET).node == "/dev/sda"
    assert mgr.present(Port.SOURCE).node == "/dev/sdb"


@pytest.mark.req("FR-001A")
def test_usb2_link_on_a_calibrated_connector_keeps_its_role(fake):
    mgr, _ = manager(fake)
    fake.plug("sda", "xhci-hcd.0", "usb1", "1")  # a USB 2 stick enumerates on the USB 2 bus
    mgr.scan_once()
    (event,) = mgr.scan_once()
    assert event.port is Port.SOURCE
    assert event.device.link.startswith("USB 2")


@pytest.mark.req("FR-001C")
def test_storage_elsewhere_is_other_and_still_protected(fake):
    mgr, calls = manager(fake)
    fake.plug("sda", "xhci-hcd.1", "usb3", "2")  # internal USB 2 port
    fake.plug("sdb", "xhci-hcd.0", "usb2", "1.3")  # behind a hub on the SOURCE connector
    mgr.scan_once()
    events = mgr.scan_once()
    assert {e.port for e in events} == {None}
    assert ("sda", True) in calls and ("sdb", True) in calls


@pytest.mark.req("FR-002")
def test_not_calibrated_means_every_device_is_other(fake):
    mgr, _ = manager(fake, DeviceFile({}))
    fake.plug("sda")
    mgr.scan_once()
    assert [e.port for e in mgr.scan_once()] == [None]


@pytest.mark.req("FR-006")
def test_labels_and_file_systems_come_from_the_prober(fake):
    labels = {"sda1": {"ID_FS_TYPE": "exfat", "LABEL": "TargetMedia"}}
    mgr, _ = manager(fake, labels=labels)
    fake.plug("sda", "xhci-hcd.1", "usb4", "1")
    mgr.scan_once()
    (event,) = mgr.scan_once()
    part = event.device.partitions[0]
    assert (part.fs, part.label, part.dirty) == ("exfat", "TargetMedia", False)


@pytest.mark.req("FR-002")
def test_authorized_target_partitions_are_not_set_ro_again(fake):
    mgr, calls = manager(fake)
    fake.plug("sda", "xhci-hcd.1", "usb4", "1", partitions=(1 << 30,))
    mgr.scan_once()
    mgr.scan_once()
    mgr.rw_allowed = {"/dev/sda", "/dev/sda1"}
    calls.clear()
    # a partition rescan adds sda2: only the new one is protected
    block = (fake.root / "sys/block/sda").resolve()
    part = block / "sda2"
    part.mkdir()
    for name, value in (("dev", "8:2"), ("size", "100"), ("ro", "0"), ("partition", "2")):
        (part / name).write_text(value + "\n")
    mgr.scan_once()
    assert calls == [("sda2", True)]


@pytest.mark.req("FR-001C", "FR-005")
def test_empty_disks_are_kept_and_a_medium_change_is_a_removal(fake):
    # An empty case or card reader reports 0 bytes: it is shown (and protected), not hidden.
    fake.plug("sda", size=0, partitions=())
    assert [(d.name, d.size_bytes) for d in scan_disks(fake.paths)] == [("sda", 0)]
    mgr, calls = manager(fake)
    mgr.scan_once()
    added = mgr.scan_once()
    assert [(e.kind, e.port, e.device.size_bytes) for e in added] == [("added", Port.SOURCE, 0)]
    assert ("sda", True) in calls
    # A card goes in: the 0-byte device is removed and the medium is added.
    (fake.root / "sys/block/sda").resolve().joinpath("size").write_text(f"{(8 << 30) // 512}\n")
    removed = mgr.scan_once()
    assert [(e.kind, e.device.size_bytes) for e in removed] == [("removed", 0)]
    again = mgr.scan_once()
    assert [(e.kind, e.device.size_bytes) for e in again] == [("added", 8 << 30)]


# -- calibration file ---------------------------------------------------------------------


@pytest.mark.req("FR-001A")
def test_device_file_round_trip(tmp_path, fake):
    device = DeviceFile(calibrated(fake).ports, "scrypt$x", "2026-11-29T10:00:00-03:00")
    path = tmp_path / "etc" / "device.json"
    save_device_file(path, device)
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    loaded = load_device_file(path)
    assert loaded == device and loaded.calibrated
    data = json.loads(path.read_text())
    assert data["ports"]["SOURCE"]["sysfs_ports"]["usb3"].endswith("/usb2/2-1")
    assert load_device_file(tmp_path / "missing.json") == DeviceFile({})


@pytest.mark.req("FR-001A")
@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"schema": 2}',
        '{"schema": 1, "ports": {"OTHER": {}}}',
        '{"schema": 1, "ports": {"SOURCE": {"sysfs_ports": {}}}}',
        '{"schema": 1, "admin_pin": 5}',
        '{"schema": 1, "ports": {"SOURCE": {"sysfs_ports": {"usb3": "/a"}},'
        ' "TARGET": {"sysfs_ports": {"usb3": "/a"}}}}',
    ],
)
def test_broken_device_files_are_rejected(text):
    with pytest.raises(ConfigError):
        parse_device_file(text)


# -- blkid and dirty flags ----------------------------------------------------------------


@pytest.mark.req("FR-006")
def test_blkid_label_is_decoded_byte_for_byte():
    out = b"ID_FS_LABEL=Target_Media\nID_FS_LABEL_ENC=Target\\x20Media\nID_FS_TYPE=exfat\n"
    props = blkid.parse_udev(out)
    assert props["LABEL"] == "Target Media" and props["ID_FS_TYPE"] == "exfat"
    assert blkid.decode_label(b"Caf\\xc3\\xa9") == "Café"


@pytest.mark.req("FR-006")
def test_ext4_and_exfat_dirty_flags():
    import struct

    sb = bytearray(1024)
    struct.pack_into("<HH", sb, 0x38, 0xEF53, 0x0001)
    assert not blkid.ext4_dirty(bytes(sb))
    struct.pack_into("<I", sb, 0x60, 0x0004)  # needs_recovery
    assert blkid.ext4_dirty(bytes(sb))
    struct.pack_into("<HH", sb, 0x38, 0xEF53, 0x0000)
    struct.pack_into("<I", sb, 0x60, 0)
    assert blkid.ext4_dirty(bytes(sb))
    boot = bytearray(512)
    boot[3:11] = b"EXFAT   "
    assert not blkid.exfat_dirty(bytes(boot))
    struct.pack_into("<H", boot, 106, 0x0002)
    assert blkid.exfat_dirty(bytes(boot))
    assert not blkid.exfat_dirty(b"short")


@pytest.mark.req("FR-006", "FR-006E")
def test_dirty_target_is_rejected_with_a_fix():
    from fieldimager.core.config import Config
    from fieldimager.core.model import DeviceInfo, Partition
    from fieldimager.daemon import policy

    source = DeviceInfo("/dev/sda", "p", "Src", "S1", 10**9)
    target = DeviceInfo(
        "/dev/sdb",
        "q",
        "Tgt",
        "T1",
        10**11,
        partitions=(Partition("sdb1", 10**11, "exfat", "TargetMedia", dirty=True),),
    )
    decision = policy.evaluate_target(target, source, 0, Config())  # a dirty volume is not probed
    assert not decision.ok
    assert ("TARGET_FS_DIRTY", {"partition": "sdb1", "fs": "exfat"}) in decision.events
    assert any("another computer" in step for step in decision.fix)
    # Its free space was not measured: no "0 B < required" and no advice to use bigger media.
    space = next(c for c in decision.checks if c.id == "TGT_SPACE")
    assert (space.status, space.value) == (policy.WAIT, "not checked")
    assert not any("free" in step for step in decision.fix)
    assert not any(e == "TARGET_INSUFFICIENT_SPACE" for e, _ in decision.events)
    # Nothing else is wrong, so it can be repaired on the device (FR-006E) ...
    assert decision.repairable and any("Repair file system" in step for step in decision.fix)
    # ... but not when the label is missing too.
    unlabeled = DeviceInfo(
        "/dev/sdb",
        "q",
        "Tgt",
        "T1",
        10**11,
        partitions=(Partition("sdb1", 10**11, "exfat", "Backup", dirty=True),),
    )
    other = policy.evaluate_target(unlabeled, source, 0, Config())
    assert not other.repairable and not any("Repair file system" in s for s in other.fix)
