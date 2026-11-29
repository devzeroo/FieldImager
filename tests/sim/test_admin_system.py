"""Clock, Wi-Fi and update from the touch screen, in simulation (FR-024, FR-025, FR-026)."""

import json

import pytest

from fieldimager.core.states import State as S

from .harness import Harness, run

PIN = "2468"
WIFI_PASSWORD = "x" * 8  # the simulated network accepts any 8+ characters


def logged(h, name):
    out = []
    for path in h.session_logs():
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            if record.get("event") == name:
                out.append(record)
    return out


def check(h, check_id):
    groups = h.controller.snapshot()["checks"]["groups"]
    return next(i for g in groups for i in g["items"] if i["id"] == check_id)


@pytest.mark.req("FR-024")
def test_the_clock_shows_its_zone_and_changes_only_with_the_pin(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"admin_pin": PIN})
        await h.start()
        clock = h.controller.snapshot()["clock"]
        assert clock["timezone"] == "America/Sao_Paulo" and clock["label"] == "GMT-3"
        assert "America/Sao_Paulo" in (await h.cmd("clock_zones"))["zones"]

        err = await h.fails("set_clock", pin="0000", timezone="Europe/Lisbon")
        assert err.code == "DENIED" and h.controller.pin.failures == 1
        assert logged(h, "ADMIN_LOGIN_FAILED")[-1]["data"]["purpose"] == "clock"
        bad = await h.fails("set_clock", pin=PIN, date="2026-13-01", time="10:00")
        assert bad.code == "INVALID_ARGS"
        assert (await h.fails("set_clock", pin=PIN, timezone="Mars/Olympus")).code == (
            "INVALID_ARGS"
        )

        out = await h.cmd(
            "set_clock", pin=PIN, date="2026-11-29", time="10:30", timezone="Asia/Kolkata"
        )
        assert out["clock"]["timezone"] == "Asia/Kolkata" and out["clock"]["label"] == "GMT+5:30"
        event = logged(h, "CLOCK_SET")[-1]
        assert event["data"]["timezone_before"] == "America/Sao_Paulo"
        assert event["data"]["timezone_after"] == "Asia/Kolkata"
        assert event["data"]["requested"] == "2026-11-29T10:30:00+05:30"
        assert event["sev"] == "WARNING"
        assert ("clock", out["clock"]) in h.events
        await h.stop()

    run(main())


@pytest.mark.req("FR-024")
def test_the_clock_cannot_change_during_a_session(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"admin_pin": PIN})
        await h.to_options()
        err = await h.fails("set_clock", pin=PIN, timezone="UTC")
        assert err.code == "INVALID_STATE"
        assert logged(h, "CLOCK_SET") == []
        await h.stop()

    run(main())


@pytest.mark.req("FR-025", "SR-015")
def test_wifi_only_in_admin_mode_and_off_after_exit(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"admin_pin": PIN})
        await h.to_wait_source()
        assert check(h, "CHK-016")["status"] == "ok"
        assert (await h.fails("wifi_scan")).code == "INVALID_STATE"

        await h.cmd("admin_login", pin=PIN)
        assert h.state is S.ADMIN
        found = (await h.cmd("wifi_scan"))["wifi"]
        assert found["radio"] is True and found["networks"][0]["ssid"] == "Lab-5G"
        assert (await h.fails("wifi_connect", ssid="Lab-5G", password=WIFI_PASSWORD[:5])).code == (
            "INVALID_ARGS"
        )
        wifi = (await h.cmd("wifi_connect", ssid="Lab-5G", password=WIFI_PASSWORD))["wifi"]
        assert wifi["ssid"] == "Lab-5G" and wifi["ip"]
        connected = logged(h, "WIFI_CONNECTED")[-1]
        assert connected["data"] == {"ssid": "Lab-5G", "ok": True, "ip": wifi["ip"]}
        assert WIFI_PASSWORD not in "".join(p.read_text() for p in h.session_logs())

        await h.cmd("admin_exit")
        assert h.sim.system.radio is False
        assert logged(h, "WIFI_RADIO")[-1]["data"] == {"on": False, "reason": "admin exit"}
        assert h.controller.snapshot()["admin"]["wifi"] is None
        await h.stop()

    run(main())


@pytest.mark.req("FR-025", "FR-019")
def test_a_radio_left_on_blocks_a_release_build_and_warns_on_a_dev_build(tmp_path):
    async def main():
        for integrity, status, blocking in (("TRUSTED", "fail", True), ("DEV", "warn", False)):
            h = Harness(tmp_path / integrity, scenario={"integrity": integrity})
            h.sim.system.radio = True
            await h.start()
            # A release build turns the radio off at boot; turn it on again behind its back.
            assert h.sim.system.radio is (integrity == "DEV")
            h.sim.system.radio = True
            await h.cmd("rerun_precheck")
            item = check(h, "CHK-016")
            assert item["status"] == status and item["blocking"] is blocking
            await h.stop()

    run(main())


@pytest.mark.req("FR-026")
def test_update_from_the_admin_screen(tmp_path):
    async def main():
        h = Harness(tmp_path, scenario={"admin_pin": PIN})
        await h.to_wait_source()
        await h.cmd("admin_login", pin=PIN)
        offline = (await h.cmd("update_check"))["update"]
        assert "Wi-Fi" in offline["error"] and offline["available"] == []
        assert (await h.fails("update_start", target="v1.0.1")).code == "INVALID_ARGS"

        await h.cmd("wifi_scan")
        await h.cmd("wifi_connect", ssid="Guest")
        update = (await h.cmd("update_check"))["update"]
        assert update["available"] == ["v1.0.1"]  # v1.0.0 is the installed version
        assert (await h.fails("update_start", target="dev")).code == "INVALID_ARGS"
        out = (await h.cmd("update_start", target="v1.0.1"))["update"]
        assert out["running"] is True and h.sim.system.update_target == "v1.0.1"
        started = logged(h, "UPDATE_STARTED")[-1]["data"]
        assert started["to"] == "v1.0.1"
        assert (await h.fails("update_start", target="v1.0.1")).code == "BUSY"
        await h.stop()

    run(main())
