"""Full flow in simulation (SDD 21.1 "Simulation" level, FR-022)."""

import json

import pytest

from fieldimager.audit.log import anchor_path_for
from fieldimager.audit.verify import verify_log
from fieldimager.core.states import Port
from fieldimager.core.states import State as S

from .harness import OPTIONS, SOURCE, TARGET, Harness, run

pytestmark = pytest.mark.req("FR-022")


def complete_logs(h):
    return [verify_log(p, anchor=anchor_path_for(p)) for p in h.session_logs()]


@pytest.mark.req("FR-007", "FR-009", "FR-009A", "FR-011", "FR-012", "FR-023")
def test_happy_path_to_ejected_and_new_session(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.to_ready()
        await h.cmd("start_acquisition")
        assert h.state is S.ACQUIRING
        await h.settle(S.COMPLETED, timeout=10)
        result = h.controller.result
        assert result["outcome"] == "verified"
        assert result["file"].startswith("2026-0412_EV-03_") and result["file"].endswith(".E01")
        assert len(result["sha256"]) == 64 and len(result["md5"]) == 32
        assert result["log"]["events"] > 10

        # The closed session package is on the TARGET (FR-012).
        folder = tmp_path / "sim" / "targets" / "passport" / result["folder"]
        names = sorted(p.name for p in folder.iterdir())
        assert "audit_log.jsonl" in names and "audit_log.sha256" in names
        assert "session_metadata.json" in names and "hashes.txt" in names
        assert "session_report.pdf" in names  # FR-011
        assert (folder / "session_report.pdf").read_bytes().startswith(b"%PDF")
        exported = verify_log(folder / "audit_log.jsonl", anchor=folder / "audit_log.sha256")
        assert exported.complete
        assert exported.final_hash == result["log"]["final_hash"]
        meta = json.loads((folder / "session_metadata.json").read_text())
        assert meta["outcome"] == "completed" and meta["result"]["sha256"] == result["sha256"]

        await h.cmd("eject_target")
        assert h.state is S.EJECTED
        await h.cmd("new_session")
        assert h.state is S.PRECHECK
        assert h.controller.options.case == OPTIONS["case"]  # suggested again (FR-021)
        assert h.controller.options.evidence == ""
        await h.stop()
        reports = complete_logs(h)
        assert len(reports) == 2 and all(r.complete for r in reports)

    run(main())


@pytest.mark.req("FR-019")
def test_removing_media_in_precheck_clears_chk_007_without_retry(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.start()
        await h.plug("SOURCE", "t7")
        await h.plug("TARGET", "passport")

        def port_checks():
            groups = h.controller.snapshot()["checks"]["groups"]
            return [i["status"] for g in groups for i in g["items"] if i["id"] == "CHK-007"]

        assert port_checks() == ["fail", "fail"]
        await h.unplug("SOURCE")
        await h.unplug("TARGET")
        assert port_checks() == ["ok", "ok"]
        # Admin mode opens before the clock is confirmed (the clock may be what needs fixing).
        await h.cmd("admin_login", pin=h.scenario.admin_pin)
        assert h.state is S.ADMIN
        await h.cmd("admin_exit")
        await h.cmd("confirm_clock", confirmed=True)
        assert h.state is S.WAIT_SOURCE
        await h.stop()

    run(main())


@pytest.mark.req("FR-019")
def test_precheck_needs_the_clock_confirmation(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.start()
        assert h.state is S.PRECHECK
        clock = h.controller.snapshot()["checks"]["clock"]
        assert clock["confirmed"] is False
        err = await h.fails("confirm_clock", confirmed=False)
        assert err.code == "INVALID_ARGS"
        await h.cmd("confirm_clock", reported_offset_s=3600)
        assert h.state is S.PRECHECK
        await h.cmd("confirm_clock", confirmed=True)
        assert h.state is S.WAIT_SOURCE
        await h.stop()

    run(main())


@pytest.mark.req("FR-019")
def test_media_present_at_start_blocks_until_removed(tmp_path):
    async def main():
        h = Harness(tmp_path)
        h.sim.plug(None, "t7")  # on an unknown port: ignored, stays read-only
        h.sim.plug(Port.TARGET, "passport")
        await h.start()
        await h.cmd("confirm_clock", confirmed=True)
        assert h.state is S.PRECHECK
        groups = h.controller.snapshot()["checks"]["groups"]
        ports = next(g for g in groups if g["id"] == "ports")
        assert [i["status"] for i in ports["items"]] == ["ok", "ok", "fail"]
        await h.unplug("TARGET", S.WAIT_SOURCE)
        await h.stop()

    run(main())


@pytest.mark.req("FR-006", "FR-006B", "FR-006C", "SR-004A")
def test_rejected_target_stays_read_only_and_can_be_replaced(tmp_path):
    bad = {
        "id": "sandisk",
        "model": "SanDisk Ultra",
        "serial": "4C53",
        "size": 61530439680,
        "free": 58900000000,
        "partitions": [{"name": "sdb1", "fs": "vfat", "label": "BACKUP_2024", "size": 61529391104}],
    }
    good = {
        **SOURCE,
        "id": "passport",
        "serial": "OTHER",
        "free": 10**13,
        "partitions": [{"name": "sdb1", "fs": "ext4", "label": "TargetMedia", "size": 10**12}],
    }

    async def main():
        h = Harness(tmp_path, devices=[SOURCE, bad, good])
        await h.to_wait_source()
        await h.plug("SOURCE", "t7", S.WAIT_TARGET)
        await h.plug("TARGET", "sandisk", S.TARGET_REJECTED)
        target = h.controller.snapshot()["target"]
        assert target["status"] == "rejected"
        failed = {c["id"]: c["value"] for c in target["checks"] if c["status"] == "fail"}
        assert set(failed) == {"TGT_LABEL", "TGT_FS"}
        space = next(c for c in target["checks"] if c["id"] == "TGT_SPACE")
        assert (space["status"], space["value"]) == ("wait", "not checked")
        assert failed["TGT_LABEL"] == "found: BACKUP_2024"
        assert any("TargetMedia" in step for step in target["fix"])
        await h.unplug("TARGET", S.WAIT_TARGET)
        await h.plug("TARGET", "passport", S.ACQUISITION_OPTIONS)
        await h.stop()

    run(main())


@pytest.mark.req("FR-001C", "FR-005", "FR-006")
def test_an_empty_case_is_shown_with_its_reason_on_either_port(tmp_path):
    empty = {"id": "ugreen", "model": "RTL9220", "serial": "0132", "size": 0, "partitions": []}

    async def main():
        h = Harness(tmp_path, devices=[SOURCE, empty])
        await h.to_wait_source()
        # SOURCE: nothing to acquire, so it stays read-only and the screen says why.
        await h.plug("SOURCE", "ugreen")
        assert h.state is S.WAIT_SOURCE
        assert "no capacity" in h.controller.alert["text"]
        await h.unplug("SOURCE")
        # TARGET: rejected with the reason instead of looking undetected.
        await h.plug("SOURCE", "t7", S.WAIT_TARGET)
        await h.plug("TARGET", "ugreen", S.TARGET_REJECTED)
        target = h.controller.snapshot()["target"]
        failed = {c["id"]: c["value"] for c in target["checks"] if c["status"] == "fail"}
        assert failed == {"TGT_MEDIUM": "0 bytes · no drive"}
        assert "no capacity" in target["fix"][0]
        await h.stop()

    run(main())


@pytest.mark.req("SR-006")
def test_same_device_on_both_ports_is_rejected(tmp_path):
    twin = {
        **SOURCE,
        "id": "twin",
        "partitions": [
            {"name": "sdb1", "fs": "exfat", "label": "TargetMedia", "size": 500106813440}
        ],
        "free": 10**13,
    }

    async def main():
        h = Harness(tmp_path, devices=[SOURCE, twin])
        await h.to_wait_source()
        await h.plug("SOURCE", "t7", S.WAIT_TARGET)
        await h.plug("TARGET", "twin", S.TARGET_REJECTED)
        checks = {c["id"]: c["status"] for c in h.controller.snapshot()["target"]["checks"]}
        assert checks["TGT_DISTINCT"] == "fail"
        await h.stop()

    run(main())


def test_target_before_source_waits(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.to_wait_source()
        await h.plug("TARGET", "passport")
        assert h.state is S.WAIT_SOURCE
        assert "source first" in h.controller.alert["text"]
        await h.plug("SOURCE", "t7", S.ACQUISITION_OPTIONS)  # target validated on entry
        await h.stop()

    run(main())


@pytest.mark.req("FR-004", "SR-002")
@pytest.mark.parametrize(
    ("kind", "event"),
    [
        ("rw", "SOURCE_RW_DETECTED"),
        ("mount", "SOURCE_MOUNT_DETECTED"),
        ("holder", "SOURCE_HOLDER_DETECTED"),
        ("identity", "SOURCE_IDENTITY_CHANGED"),
    ],
)
def test_violation_before_acquisition_is_a_protection_fault(tmp_path, kind, event):
    async def main():
        h = Harness(tmp_path)
        await h.to_options()
        await h.cmd("sim_violate", kind=kind)
        assert h.state is S.PROTECTION_FAULT
        fault = h.controller.fault
        assert fault["code"] == event and fault["kind"] == "fault"
        assert h.controller.target.status == "ejected"  # synced and unmounted (R-5)
        err = await h.fails("new_session")
        assert err.code == "INVALID_STATE"  # no "continue"
        await h.cmd("acknowledge_fault")
        assert h.state is S.PROTECTION_FAULT  # waits for the source to be removed
        await h.unplug("SOURCE", S.PRECHECK)
        await h.stop()
        assert all(r.complete for r in complete_logs(h))

    run(main())


@pytest.mark.req("FR-004", "SR-002")
def test_violation_during_acquisition_compromises_the_session(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"time_scale": 2000.0})
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle()
        await h.cmd("sim_violate", kind="mount")
        assert h.state is S.SESSION_COMPROMISED
        fault = h.controller.fault
        labels = [a["label"] for a in fault["actions"]]
        assert "Stopped the acquisition" in labels and "Marked the partial image" in labels
        folder = next((tmp_path / "sim" / "targets" / "passport").iterdir(), None)
        if folder is not None:
            assert not any(p.name.endswith(".SIMULATED.txt") for p in folder.iterdir())
        await h.unplug("SOURCE")
        await h.cmd("acknowledge_fault")
        assert h.state is S.PRECHECK
        await h.stop()

    run(main())


@pytest.mark.req("FR-010A")
def test_abort_keeps_partial_files_and_the_log(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"time_scale": 500.0})
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle()
        await h.cmd("abort")
        assert h.state is S.ABORTED
        assert h.controller.result["outcome"] == "aborted"
        assert h.controller.result["log"]["events"] > 5
        await h.cmd("eject_target")
        assert h.state is S.ABORTED
        await h.cmd("new_session")
        assert h.state is S.PRECHECK
        await h.stop()
        assert all(r.complete for r in complete_logs(h))

    run(main())


@pytest.mark.req("FR-009B")
def test_too_many_unreadable_sectors_is_an_acquisition_error(tmp_path):
    bad_source = {**SOURCE, "bad_sectors": [[1000, 5000]]}

    async def main():
        h = Harness(tmp_path, devices=[bad_source, TARGET])
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle(S.ACQUISITION_ERROR)
        assert h.controller.result["code"] == "READ_ERROR_RANGE"
        await h.stop()

    run(main())


def test_unreadable_sectors_under_the_limit_are_recorded(tmp_path):
    source = {**SOURCE, "bad_sectors": [[1000, 8]]}

    async def main():
        h = Harness(tmp_path, devices=[source, TARGET])
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle(S.COMPLETED, timeout=10)
        assert h.controller.result["bad_sectors"] == 8
        await h.stop()

    run(main())


@pytest.mark.parametrize(("port", "event"), [("TARGET", "WRITE_ERROR"), ("SOURCE", "ACQ_ERROR")])
def test_removing_a_device_during_acquisition_is_an_error(tmp_path, port, event):
    async def main():
        h = Harness(tmp_path, scenario={"time_scale": 500.0})
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle()
        await h.unplug(port, S.ACQUISITION_ERROR)
        assert h.controller.result["code"] == event
        await h.stop()

    run(main())


@pytest.mark.req("FR-009A")
def test_verification_mismatch_is_reported(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"verify_mismatch": True})
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle(S.COMPLETED, timeout=10)
        assert h.controller.result["outcome"] == "mismatch"
        await h.stop()

    run(main())


def test_write_error(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"write_error_at": 0.0})
        await h.to_ready()
        await h.cmd("start_acquisition")
        await h.settle(S.ACQUISITION_ERROR)
        assert h.controller.result["code"] == "WRITE_ERROR"
        await h.stop()

    run(main())


def test_source_removed_before_acquisition_returns_to_wait_source(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.to_ready()
        await h.unplug("SOURCE", S.WAIT_SOURCE)
        assert h.controller.target.status == "ejected"
        await h.stop()

    run(main())


def test_target_eject_from_options_and_replug(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.to_options()
        await h.cmd("eject_target")
        assert h.state is S.WAIT_TARGET
        await h.unplug("TARGET")
        await h.plug("TARGET", "passport", S.ACQUISITION_OPTIONS)
        await h.stop()

    run(main())


def test_options_validation_and_back(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.to_options()
        err = await h.fails("review")
        assert set(err.data["errors"]) == {"case", "evidence", "operator"}
        result = await h.cmd("set_options", format="ZIP", file_name="../etc/passwd", case="A" * 65)
        assert set(result["errors"]) >= {"format", "file_name", "case"}
        await h.cmd(
            "set_options", format="RAW", file_name="", case="C1", evidence="E/1", operator="Op"
        )
        assert h.controller.snapshot()["options"]["file"].startswith("C1_E_1_")
        assert h.controller.snapshot()["options"]["file"].endswith(".dd")
        await h.cmd("review")
        await h.cmd("back")
        assert h.state is S.ACQUISITION_OPTIONS
        err = await h.fails("start_acquisition")
        assert err.code == "INVALID_STATE"
        await h.stop()

    run(main())


def test_commands_are_checked_against_the_state(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.start()
        for name in ("start_acquisition", "abort", "eject_target", "review", "admin_exit"):
            err = await h.fails(name)
            assert err.code == "INVALID_STATE", name
        assert (await h.fails("format_disk")).code == "UNKNOWN_COMMAND"
        assert (await h.fails("confirm_clock", bogus=1)).code == "INVALID_ARGS"
        await h.stop()

    run(main())


@pytest.mark.req("FR-013")
def test_untrusted_software_blocks_everything(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"integrity": "UNTRUSTED", "integrity_file": "/opt/x.py"})
        await h.start()
        assert h.state is S.UNTRUSTED
        snap = h.controller.snapshot()
        assert snap["integrity"]["status"] == "UNTRUSTED"
        assert snap["integrity"]["details"]["path"] == "/opt/x.py"
        assert (await h.fails("confirm_clock", confirmed=True)).code == "INVALID_STATE"
        await h.stop()

    run(main())


@pytest.mark.req("FR-013")
def test_a_broken_device_seal_is_recorded_as_seal_failure(tmp_path):
    from fieldimager.core.model import Check, CheckStatus, IntegrityResult

    async def main():
        h = Harness(tmp_path)

        async def broken_seal():
            check = Check("CHK-002", "Device seal", CheckStatus.FAIL, "changed: device.json")
            return IntegrityResult("UNTRUSTED", "1.0.0", (check,), "seal", {"path": "x"})

        h.sim.integrity = broken_seal
        await h.start()
        assert h.state is S.UNTRUSTED
        await h.stop()
        lines = h.session_logs()[0].read_text().splitlines()
        events = [json.loads(line)["event"] for line in lines]
        assert "INTEGRITY_FAILURE" in events and "SEAL_FAILURE" in events

    run(main())


@pytest.mark.req("FR-001A", "SR-016")
def test_not_calibrated_admin_calibration(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"calibrated": False, "admin_pin": "2468"})
        await h.start()
        assert h.state is S.NOT_CALIBRATED
        for _ in range(5):
            assert (await h.fails("admin_login", pin="0000")).code == "DENIED"
        err = await h.fails("admin_login", pin="2468")
        assert err.code == "LOCKED_OUT" and err.data["locked_s"] > 0
        h.controller.pin.locked_until_ns = 0
        await h.cmd("admin_login", pin="2468")
        assert h.state is S.ADMIN
        await h.cmd("calibrate_begin")
        assert (await h.fails("calibrate_capture")).code == "INVALID_ARGS"  # nothing plugged
        await h.plug("SOURCE", "t7")
        await h.cmd("calibrate_capture")
        await h.plug("TARGET", "passport")
        await h.cmd("calibrate_capture")
        await h.cmd("calibrate_save")
        assert h.controller.admin["calibration"]["step"] == "DONE"
        await h.unplug("SOURCE")
        await h.unplug("TARGET")
        await h.cmd("admin_exit")
        assert h.state is S.PRECHECK
        await h.stop()

    run(main())


@pytest.mark.req("FR-001B")
def test_topology_mismatch(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"topology": "mismatch"})
        await h.start()
        assert h.state is S.TOPOLOGY_MISMATCH
        await h.stop()

    run(main())


def test_sim_commands_are_refused_outside_simulation(tmp_path):
    async def main():
        h = Harness(tmp_path)
        h.controller.sim = None
        await h.start()
        assert (await h.fails("sim_plug", port="SOURCE", device="t7")).code == "DENIED"
        await h.stop()

    run(main())


def test_interrupted_session_is_closed_on_restart(tmp_path):
    async def main():
        h = Harness(tmp_path)
        await h.start()
        first = h.controller.session
        # Simulate a crash: stop the background tasks without closing the log.
        for task in h.controller._tasks:
            task.cancel()
        h2 = Harness(tmp_path)
        await h2.start()
        report = verify_log(first.log.path, anchor=anchor_path_for(first.log.path))
        assert report.complete
        tail = first.log.path.read_text().splitlines()
        assert '"SESSION_INTERRUPTED"' in tail[-2]
        await h2.stop()

    run(main())


@pytest.mark.req("FR-006", "FR-006E")
def test_a_target_pulled_without_eject_can_be_repaired_on_the_device(tmp_path):
    dirty = {
        **TARGET,
        "id": "nvme",
        "serial": "50026B76",
        "partitions": [
            {"name": "sdb1", "fs": "exfat", "label": "TargetMedia", "size": 10**12, "dirty": True}
        ],
    }
    wrong = {
        **dirty,
        "id": "wrong",
        "partitions": [{**dirty["partitions"][0], "label": "Backup"}],
    }

    async def main():
        h = Harness(tmp_path, devices=[SOURCE, dirty, wrong])
        await h.to_wait_source()
        await h.plug("SOURCE", "t7", S.WAIT_TARGET)
        # A dirty volume without the label is not offered a repair.
        await h.plug("TARGET", "wrong", S.TARGET_REJECTED)
        assert not h.controller.snapshot()["target"]["repairable"]
        assert (await h.fails("repair_target")).code == "INVALID_STATE"
        await h.unplug("TARGET", S.WAIT_TARGET)

        await h.plug("TARGET", "nvme", S.TARGET_REJECTED)
        target = h.controller.snapshot()["target"]
        assert target["repairable"]
        assert any("Repair file system" in step for step in target["fix"])
        assert (await h.cmd("repair_target")) == {"repaired": True}
        assert h.state is S.ACQUISITION_OPTIONS
        target = h.controller.snapshot()["target"]
        assert target["status"] == "authorized" and not target["repairable"]
        assert any(t.get("status") == "repairing" for t in h.topics("target") if t)
        await h.stop()
        text = "".join(p.read_text() for p in h.session_logs())
        for name in ("TARGET_FS_DIRTY", "TARGET_REPAIR_STARTED", "TARGET_REPAIRED"):
            assert name in text
        assert text.index("TARGET_REPAIR_STARTED") < text.index("TARGET_RW_GRANTED")

    run(main())
