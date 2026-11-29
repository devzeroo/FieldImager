"""Clock, Wi-Fi and update commands of the device, with a fake command runner (FR-024 to FR-026)."""

import asyncio
import os
import stat
from pathlib import Path

import pytest

from fieldimager.core.paths import HostPaths
from fieldimager.daemon import system as sysmod
from fieldimager.daemon.system import (
    HostSystem,
    SystemActionError,
    newer_tags,
    offset_label,
    parse_local,
    split_terse,
    wifi_keyfile,
    zones,
)

SECRET = "".join(["pa ss", "\\", "w;rd"])  # a space, a backslash and a semicolon


class Runner:
    """Records every command and answers from a table of (argv prefix → result)."""

    def __init__(self, answers=None):
        self.calls: list[list[str]] = []
        self.answers = answers or {}

    def __call__(self, argv, timeout=30, env=None):
        self.calls.append(list(argv))
        for prefix, result in self.answers.items():
            if tuple(argv[: len(prefix)]) == prefix:
                return result
        return 0, "", ""


@pytest.mark.req("FR-024")
def test_time_zone_helpers():
    assert offset_label(-10800) == "GMT-3"
    assert offset_label(19800) == "GMT+5:30"
    assert offset_label(0) == "GMT"
    names = zones()
    assert "America/Sao_Paulo" in names and "UTC" in names
    assert not any(n.startswith("Etc/") for n in names)
    when = parse_local("2026-11-29", "13:45", "America/Sao_Paulo")
    assert when.isoformat() == "2026-11-29T13:45:00-03:00"
    for args in (
        ("29/11/2026", "13:45", "UTC"),
        ("2026-11-29", "25:00", "UTC"),
        ("2026-11-29", "13:45", "Nowhere/City"),
        ("1999-01-01", "00:00", "UTC"),
    ):
        with pytest.raises(ValueError):
            parse_local(*args)


@pytest.mark.req("FR-024")
def test_set_clock_sets_the_zone_turns_ntp_off_and_sets_the_time(tmp_path, monkeypatch):
    monkeypatch.setattr(sysmod.time, "tzset", lambda: None)
    runner = Runner({(sysmod.TIMEDATECTL, "show"): (0, "yes", "")})
    host = HostSystem(HostPaths(tmp_path), runner)
    when = parse_local("2026-11-29", "10:30", "America/Sao_Paulo")
    done = asyncio.run(host.set_clock(when, "America/Sao_Paulo"))
    verbs = [c[1] for c in runner.calls]
    assert verbs == ["set-timezone", "show", "set-ntp", "set-time"]
    assert runner.calls[2] == [sysmod.TIMEDATECTL, "set-ntp", "false"]
    assert done["ntp"] == "disabled" and done["timezone"] == "America/Sao_Paulo"

    runner = Runner({(sysmod.TIMEDATECTL, "set-timezone"): (1, "", "Invalid time zone")})
    with pytest.raises(SystemActionError, match="Invalid time zone"):
        asyncio.run(HostSystem(HostPaths(tmp_path), runner).set_clock(None, "Bad/Zone"))


@pytest.mark.req("FR-024")
def test_the_zone_name_comes_from_the_localtime_link(tmp_path):
    (tmp_path / "etc").mkdir()
    os.symlink("/usr/share/zoneinfo/America/Sao_Paulo", tmp_path / "etc" / "localtime")
    info = HostSystem(HostPaths(tmp_path), Runner()).clock_info()
    assert info["timezone"] == "America/Sao_Paulo" and info["skew_s"] == 0


@pytest.mark.req("FR-025")
def test_nmcli_terse_lines_and_scan():
    assert split_terse(r"*:My\:Net:80:WPA2") == ["*", "My:Net", "80", "WPA2"]
    assert split_terse(r" :back\\slash:5:") == [" ", "back\\slash", "5", ""]
    out = "\n".join(
        [r" :Lab:40:WPA2", r"*:Lab:82:WPA2", r" ::30:WPA2", r" :Guest:55:--", r" :Café\:2:10:WPA3"]
    )
    runner = Runner({(sysmod.NMCLI, "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY"): (0, out, "")})
    nets = asyncio.run(HostSystem(HostPaths(Path("/")), runner).wifi_scan())
    assert [n["ssid"] for n in nets] == ["Lab", "Guest", "Café:2"]  # connected first, no hidden
    assert nets[0] == {"ssid": "Lab", "signal": 82, "security": "WPA2", "in_use": True}
    assert nets[1]["security"] == ""


@pytest.mark.req("FR-025", "SR-015")
def test_the_password_goes_to_a_private_keyfile_not_to_a_command_line(tmp_path):
    (tmp_path / sysmod.NM_CONNECTIONS.lstrip("/")).mkdir(parents=True)
    (tmp_path / sysmod.NMCLI.lstrip("/")).parent.mkdir(parents=True)
    (tmp_path / sysmod.NMCLI.lstrip("/")).write_text("")
    runner = Runner(
        {
            (sysmod.NMCLI, "-t", "-f", "WIFI", "radio"): (0, "enabled", ""),
            (sysmod.NMCLI, "-t", "-f", "DEVICE,TYPE"): (0, "eth0:ethernet\nwlan0:wifi", ""),
            (sysmod.NMCLI, "-t", "-f", "GENERAL.CONNECTION,IP4.ADDRESS"): (
                0,
                "GENERAL.CONNECTION:FieldImager Lab\nIP4.ADDRESS[1]:192.0.2.18/24",
                "",
            ),
        }
    )
    status = asyncio.run(
        HostSystem(HostPaths(tmp_path), runner).wifi_connect("Lab", SECRET, "WPA2")
    )
    assert status.ssid == "FieldImager Lab" and status.ip == "192.0.2.18"
    assert not any(SECRET in " ".join(c) for c in runner.calls)
    files = list((tmp_path / sysmod.NM_CONNECTIONS.lstrip("/")).iterdir())
    assert len(files) == 1 and stat.S_IMODE(files[0].stat().st_mode) == 0o600
    text = files[0].read_text()
    assert "ssid=76;97;98;" in text and "key-mgmt=wpa-psk" in text
    assert "psk=pa ss\\\\w;rd" in text


@pytest.mark.req("FR-025")
def test_keyfile_security_kinds():
    assert "key-mgmt=sae" in wifi_keyfile("n", "12345678", "WPA3", "id", "u")
    assert "key-mgmt=wpa-psk" in wifi_keyfile("n", "12345678", "WPA2 WPA3", "id", "u")
    assert "[wifi-security]" not in wifi_keyfile("n", "", "", "id", "u")
    assert "psk=\\s lead" in wifi_keyfile("n", "  lead", "WPA2", "id", "u")
    with pytest.raises(ValueError):
        wifi_keyfile("n", "line\nbreak", "WPA2", "id", "u")


@pytest.mark.req("FR-026")
def test_update_check_lists_newer_releases_and_the_branch_head(tmp_path):
    clone = tmp_path / "home" / "FieldImager"
    (clone / ".git").mkdir(parents=True)
    (tmp_path / "etc" / "fieldimager").mkdir(parents=True)
    (tmp_path / "etc" / "fieldimager" / "source").write_text(f"{clone}\n")
    remote = "\n".join(
        [
            "aaaaaaaaaa\trefs/heads/main",
            "bbbbbbbbbb\trefs/tags/v0.9.0",
            "cccccccccc\trefs/tags/v1.0.0",
            "dddddddddd\trefs/tags/v1.0.0^{}",
            "ffffffffff\trefs/tags/v1.0.1",
            "9999999999\trefs/tags/v1.0.2",
            "8888888888\trefs/tags/v1.0.3",
            "eeeeeeeeee\trefs/tags/not-a-release",
        ]
    )
    owner = clone.owner()
    git = (sysmod.SUDO, "-u", owner, sysmod.GIT, "-C", str(clone))
    runner = Runner(
        {
            (*git, "rev-parse", "--abbrev-ref"): (0, "main", ""),
            (*git, "rev-parse", "HEAD"): (0, "caf0153ffff", ""),
            (*git, "ls-remote"): (0, remote, ""),
        }
    )
    info = asyncio.run(HostSystem(HostPaths(tmp_path), runner).update_check(dev=True))
    assert info.error == ""
    assert info.tags == ["v1.0.3"] and info.local == "caf0153" and info.remote == "aaaaaaa"
    assert info.available == ["v1.0.3", "dev"]  # v1.0.2 is the installed version

    denied = Runner(
        {(*git, "ls-remote"): (128, "", "fatal: could not read Username for 'https://github.com'")}
    )
    info = asyncio.run(HostSystem(HostPaths(tmp_path), denied).update_check(dev=False))
    assert "login" in info.error and info.available == []


@pytest.mark.req("FR-026")
def test_release_ordering():
    assert newer_tags(["v0.9.0", "v1.0.0", "v1.0.1", "v1.1.0"], "1.0.0.dev0") == [
        "v1.0.0",
        "v1.0.1",
        "v1.1.0",
    ]
    assert newer_tags(["v1.0.0", "v1.0.1"], "1.0.0") == ["v1.0.1"]
    assert newer_tags(["1.2.0", "v2"], "1.0.0") == []


@pytest.mark.req("FR-026")
def test_update_runs_in_its_own_unit(tmp_path):
    runner = Runner()
    asyncio.run(HostSystem(HostPaths(tmp_path), runner).update_start("v1.0.1"))
    assert runner.calls == [
        [
            sysmod.SYSTEMD_RUN,
            "--unit=fieldimager-update",
            "--collect",
            "--property=Type=exec",
            sysmod.UPDATE,
            "v1.0.1",
        ]
    ]
