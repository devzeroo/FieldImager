"""Clock, Wi-Fi and software update of the device (SDD FR-024, FR-025, FR-026).

``SystemControl`` is what the Session Controller needs to change the machine outside an
acquisition: the date, time and time zone, the Wi-Fi radio (admin mode only) and the
software update. ``HostSystem`` drives ``timedatectl``, ``nmcli``, ``git`` and
``systemd-run`` on the device; ``FakeSystem`` keeps the same state in memory for the
simulation and the tests. Decisions (who may do what, and when) stay in the controller.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fieldimager import __version__
from fieldimager.core.paths import HostPaths

TIMEDATECTL = "/usr/bin/timedatectl"
NMCLI = "/usr/bin/nmcli"
GIT = "/usr/bin/git"
SUDO = "/usr/bin/sudo"
SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
JOURNALCTL = "/usr/bin/journalctl"
UPDATE = "/usr/local/sbin/fieldimager-update"
UPDATE_UNIT = "fieldimager-update"
NM_CONNECTIONS = "/etc/NetworkManager/system-connections"
RELEASE_TAG = re.compile(r"^v\d+\.\d+\.\d+$")

Runner = Callable[..., tuple[int, str, str]]


def run(
    argv: list[str], timeout: float = 30, env: dict[str, str] | None = None
) -> tuple[int, str, str]:
    """Run a fixed binary with list arguments: ``(exit code, stdout, stderr)``."""
    try:
        out = subprocess.run(  # noqa: S603 - fixed binaries, list arguments
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env={**os.environ, **(env or {})},
        )
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    except OSError as exc:
        return 127, "", str(exc)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


class SystemActionError(Exception):
    """A system action failed; the message is shown to the operator."""


# == time zone helpers ====================================================================


def zones() -> list[str]:
    """Region/City time zones plus UTC, sorted (from the tzdata on the machine)."""
    names = {
        z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/"))
    }
    return sorted(names | {"UTC"})


def offset_label(offset_s: int) -> str:
    """``-10800`` → ``GMT-3``; ``19800`` → ``GMT+5:30``; ``0`` → ``GMT``."""
    if offset_s == 0:
        return "GMT"
    sign = "+" if offset_s > 0 else "-"
    hours, rest = divmod(abs(offset_s), 3600)
    minutes = rest // 60
    return f"GMT{sign}{hours}" + (f":{minutes:02d}" if minutes else "")


def parse_local(date: str, clock: str, zone: str) -> datetime:
    """``("2026-11-29", "13:45", "America/Sao_Paulo")`` → an aware datetime. Raises ValueError."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or "") or not re.fullmatch(
        r"\d{2}:\d{2}(:\d{2})?", clock or ""
    ):
        raise ValueError("date must be YYYY-MM-DD and time HH:MM")
    try:
        tz = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"unknown time zone {zone!r}") from None
    naive = datetime.fromisoformat(f"{date}T{clock}")
    if not 2020 <= naive.year <= 2099:
        raise ValueError("the year must be between 2020 and 2099")
    return naive.replace(tzinfo=tz)


# == nmcli helpers ========================================================================


def split_terse(line: str) -> list[str]:
    """Split one ``nmcli -t`` line: fields are ``:``-separated, ``\\:`` and ``\\\\`` escaped."""
    fields, cur, escaped = [], [], False
    for ch in line:
        if escaped:
            cur.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def _keyfile_escape(value: str) -> str:
    """Escape a GKeyFile string value (NetworkManager keyfile)."""
    out = value.replace("\\", "\\\\").replace("\t", "\\t")
    if out.startswith(" "):
        out = "\\s" + out[1:]
    return out


def wifi_keyfile(ssid: str, password: str, security: str, conn_id: str, conn_uuid: str) -> str:
    """A NetworkManager keyfile for a WPA-Personal (or open) network, stored system-wide.

    The SSID is written as a byte list so that any character survives; the password
    never appears on a command line (``/proc/*/cmdline`` is readable by every user).
    """
    if any(ord(c) < 32 for c in ssid + password):
        raise ValueError("control characters are not allowed")
    ssid_bytes = "".join(f"{b};" for b in ssid.encode("utf-8"))
    lines = [
        "[connection]",
        f"id={_keyfile_escape(conn_id)}",
        f"uuid={conn_uuid}",
        "type=wifi",
        "autoconnect=true",
        "",
        "[wifi]",
        "mode=infrastructure",
        f"ssid={ssid_bytes}",
        "",
    ]
    if password:
        sae_only = "WPA3" in security and "WPA2" not in security and "WPA1" not in security
        lines += [
            "[wifi-security]",
            f"key-mgmt={'sae' if sae_only else 'wpa-psk'}",
            f"psk={_keyfile_escape(password)}",
            "",
        ]
    lines += ["[ipv4]", "method=auto", "", "[ipv6]", "method=auto", ""]
    return "\n".join(lines)


# == the interface ========================================================================


@dataclass
class WifiStatus:
    available: bool  # a Wi-Fi device and NetworkManager exist
    radio: bool
    ssid: str = ""
    ip: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"available": self.available, "radio": self.radio, "ssid": self.ssid, "ip": self.ip}


@dataclass
class UpdateInfo:
    current: str
    dev: bool
    branch: str = ""
    local: str = ""
    remote: str = ""
    tags: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def available(self) -> list[str]:
        """What ``update_start`` accepts: newer release tags, and ``dev`` when behind."""
        out = list(self.tags)
        if self.dev and self.remote and self.remote != self.local:
            out.append("dev")
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "current": self.current,
            "dev": self.dev,
            "branch": self.branch,
            "local": self.local,
            "remote": self.remote,
            "tags": list(self.tags),
            "available": self.available,
            "error": self.error,
        }


class SystemControl(Protocol):
    simulated: bool

    def clock_info(self) -> dict[str, Any]: ...

    async def set_clock(self, when: datetime | None, zone: str | None) -> dict[str, Any]: ...

    async def wifi_status(self) -> WifiStatus: ...

    async def wifi_radio(self, on: bool) -> None: ...

    async def wifi_scan(self) -> list[dict[str, Any]]: ...

    async def wifi_connect(self, ssid: str, password: str, security: str) -> WifiStatus: ...

    async def update_check(self, dev: bool) -> UpdateInfo: ...

    async def update_start(self, target: str) -> None: ...

    async def update_status(self) -> dict[str, Any]: ...


def _version_key(tag: str) -> tuple[int, ...]:
    return tuple(int(p) for p in tag.lstrip("v").split("."))


def newer_tags(tags: list[str], current: str) -> list[str]:
    """Release tags newer than ``current``; ``1.0.0.dev0`` is older than ``v1.0.0``."""
    base = re.match(r"^(\d+)\.(\d+)\.(\d+)(.*)$", current)
    if base:
        final = 0 if base.group(4) else 1  # a pre-release sorts before its release
        cur = (*(int(x) for x in base.groups()[:3]), final)
    else:
        cur = (0, 0, 0, 0)
    found = sorted({t for t in tags if RELEASE_TAG.match(t)}, key=_version_key)
    return [t for t in found if (*_version_key(t), 1) > cur]


# == the device ===========================================================================


class HostSystem:
    """The real machine: ``timedatectl``, ``nmcli``, ``git`` and ``systemd-run``."""

    simulated = False

    def __init__(self, paths: HostPaths, runner: Runner = run) -> None:
        self.paths = paths
        self.run = runner

    # -- clock -----------------------------------------------------------------------------

    def zone_name(self) -> str:
        try:
            target = os.readlink(self.paths.at("/etc/localtime"))
        except OSError:
            return "UTC"
        marker = "zoneinfo/"
        return target.split(marker, 1)[1] if marker in target else "UTC"

    def clock_info(self) -> dict[str, Any]:
        offset = datetime.now().astimezone().utcoffset() or timedelta(0)
        seconds = int(offset.total_seconds())
        return {
            "timezone": self.zone_name(),
            "offset_s": seconds,
            "label": offset_label(seconds),
            "skew_s": 0,
        }

    async def set_clock(self, when: datetime | None, zone: str | None) -> dict[str, Any]:
        return await asyncio.to_thread(self._set_clock, when, zone)

    def _set_clock(self, when: datetime | None, zone: str | None) -> dict[str, Any]:
        done: dict[str, Any] = {}
        if zone:
            code, _, err = self.run([TIMEDATECTL, "set-timezone", zone])
            if code != 0:
                raise SystemActionError(f"Could not set the time zone: {err or code}")
            os.environ.pop("TZ", None)
            time.tzset()
            done["timezone"] = zone
        if when is not None:
            # A time typed by the administrator wins over network time: NTP is turned off
            # so that the clock only changes through this audited path (FR-024).
            code, out, _ = self.run([TIMEDATECTL, "show", "-p", "NTP", "--value"])
            if code == 0 and out == "yes":
                self.run([TIMEDATECTL, "set-ntp", "false"])
                done["ntp"] = "disabled"
            local = when.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            code, _, err = self.run([TIMEDATECTL, "set-time", local])
            if code != 0:
                raise SystemActionError(f"Could not set the time: {err or code}")
            done["time"] = local
        return done

    # -- Wi-Fi -----------------------------------------------------------------------------

    def _wifi_device(self) -> str:
        code, out, _ = self.run([NMCLI, "-t", "-f", "DEVICE,TYPE", "device"])
        if code != 0:
            return ""
        for line in out.splitlines():
            parts = split_terse(line)
            if len(parts) >= 2 and parts[1] == "wifi":
                return parts[0]
        return ""

    async def wifi_status(self) -> WifiStatus:
        return await asyncio.to_thread(self._wifi_status)

    def _wifi_status(self) -> WifiStatus:
        if not self.paths.at(NMCLI).exists():
            return WifiStatus(False, False)
        code, out, _ = self.run([NMCLI, "-t", "-f", "WIFI", "radio"])
        radio = code == 0 and out.strip() == "enabled"
        dev = self._wifi_device()
        if not dev:
            return WifiStatus(False, radio)
        status = WifiStatus(True, radio)
        if radio:
            code, out, _ = self.run(
                [NMCLI, "-t", "-f", "GENERAL.CONNECTION,IP4.ADDRESS", "device", "show", dev]
            )
            for line in out.splitlines() if code == 0 else []:
                key, _, value = line.partition(":")
                if key == "GENERAL.CONNECTION" and value != "--":
                    status.ssid = value
                elif key.startswith("IP4.ADDRESS") and not status.ip:
                    status.ip = value.split("/")[0]
        return status

    async def wifi_radio(self, on: bool) -> None:
        code, _, err = await asyncio.to_thread(
            self.run, [NMCLI, "radio", "wifi", "on" if on else "off"]
        )
        if code != 0:
            raise SystemActionError(f"Could not turn Wi-Fi {'on' if on else 'off'}: {err or code}")

    async def wifi_scan(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._wifi_scan)

    def _wifi_scan(self) -> list[dict[str, Any]]:
        code, out, err = self.run(
            [
                NMCLI,
                "-t",
                "-f",
                "IN-USE,SSID,SIGNAL,SECURITY",
                "device",
                "wifi",
                "list",
                "--rescan",
                "yes",
            ],
            timeout=40,
        )
        if code != 0:
            raise SystemActionError(f"Could not scan for networks: {err or code}")
        best: dict[str, dict[str, Any]] = {}
        for line in out.splitlines():
            parts = split_terse(line)
            if len(parts) < 4 or not parts[1]:
                continue
            in_use, ssid, signal, security = parts[0], parts[1], parts[2], parts[3]
            try:
                strength = int(signal)
            except ValueError:
                strength = 0
            item = {
                "ssid": ssid,
                "signal": strength,
                "security": "" if security in ("", "--") else security,
                "in_use": in_use.strip() == "*",
            }
            if ssid not in best or strength > best[ssid]["signal"]:
                best[ssid] = item
        return sorted(best.values(), key=lambda n: (-int(n["in_use"]), -n["signal"]))

    async def wifi_connect(self, ssid: str, password: str, security: str) -> WifiStatus:
        return await asyncio.to_thread(self._wifi_connect, ssid, password, security)

    def _wifi_connect(self, ssid: str, password: str, security: str) -> WifiStatus:
        conn_id = f"FieldImager {ssid}"
        directory = self.paths.at(NM_CONNECTIONS)
        name = "fieldimager-" + re.sub(r"[^A-Za-z0-9_-]", "_", ssid)[:40] + ".nmconnection"
        path = directory / name
        text = wifi_keyfile(ssid, password, security, conn_id, str(uuid.uuid4()))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        self.run([NMCLI, "connection", "load", str(path)])
        code, _, err = self.run([NMCLI, "--wait", "30", "connection", "up", "id", conn_id], 45)
        if code != 0:
            with contextlib.suppress(OSError):
                path.unlink()
            self.run([NMCLI, "connection", "reload"])
            raise SystemActionError(f"Could not connect to {ssid}: {err or code}")
        return self._wifi_status()

    # -- update ----------------------------------------------------------------------------

    def _source(self) -> tuple[Path, str]:
        try:
            repo = Path(self.paths.at("/etc/fieldimager/source").read_text().strip())
        except OSError:
            raise SystemActionError(
                "The source clone used at installation is not recorded."
            ) from None
        if not (repo / ".git").is_dir():
            raise SystemActionError(f"The source clone {repo} is missing.")
        return repo, repo.owner()

    def _git(self, repo: Path, owner: str, *args: str, timeout: float = 60) -> tuple[int, str, str]:
        return self.run(
            [SUDO, "-u", owner, GIT, "-C", str(repo), *args],
            timeout,
            {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false"},
        )

    async def update_check(self, dev: bool) -> UpdateInfo:
        return await asyncio.to_thread(self._update_check, dev)

    def _update_check(self, dev: bool) -> UpdateInfo:
        info = UpdateInfo(current=__version__, dev=dev)
        repo, owner = self._source()
        _, info.branch, _ = self._git(repo, owner, "rev-parse", "--abbrev-ref", "HEAD")
        _, local, _ = self._git(repo, owner, "rev-parse", "HEAD")
        info.local = local[:7]
        code, out, err = self._git(repo, owner, "ls-remote", "--tags", "--heads", "origin")
        if code != 0:
            info.error = _git_error(err)
            return info
        tags = []
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            if ref.startswith("refs/tags/") and not ref.endswith("^{}"):
                tags.append(ref.removeprefix("refs/tags/"))
            elif info.branch and ref == f"refs/heads/{info.branch}":
                info.remote = sha[:7]
        info.tags = newer_tags(tags, __version__)
        return info

    async def update_start(self, target: str) -> None:
        args = ["--dev"] if target == "dev" else [target]
        code, _, err = await asyncio.to_thread(
            self.run,
            [
                SYSTEMD_RUN,
                f"--unit={UPDATE_UNIT}",
                "--collect",
                "--property=Type=exec",
                UPDATE,
                *args,
            ],
        )
        if code != 0:
            raise SystemActionError(f"Could not start the update: {err or code}")

    async def update_status(self) -> dict[str, Any]:
        def status() -> dict[str, Any]:
            _, active, _ = self.run([SYSTEMCTL, "is-active", UPDATE_UNIT])
            _, lines, _ = self.run(
                [JOURNALCTL, "-u", UPDATE_UNIT, "-n", "6", "-o", "cat", "--no-pager"]
            )
            return {"active": active, "lines": lines.splitlines()[-6:]}

        return await asyncio.to_thread(status)


def _git_error(stderr: str) -> str:
    text = stderr.lower()
    if "could not read username" in text or "authentication" in text or "terminal prompts" in text:
        return (
            "GitHub asked for a login: check the clone's origin URL, or store a read-only "
            "token for a private fork (README, 'Update from the admin screen')."
        )
    if "could not resolve host" in text or "unable to access" in text:
        return "No internet connection. Connect to a Wi-Fi network first."
    return stderr.splitlines()[-1] if stderr else "git failed"


# == simulation ===========================================================================


class FakeSystem:
    """In-memory clock offset, Wi-Fi and update, for the simulation and the tests."""

    simulated = True

    def __init__(self, zone: str = "America/Sao_Paulo") -> None:
        self.zone = zone
        self.skew_s = 0.0
        self.radio = False
        self.ssid = ""
        self.saved: dict[str, str] = {}
        self.networks = [
            {"ssid": "Lab-5G", "signal": 82, "security": "WPA2", "in_use": False},
            {"ssid": "Guest", "signal": 40, "security": "", "in_use": False},
        ]
        self.tags = ["v1.0.0", "v1.0.1", "v1.0.2", "v1.0.3"]
        self.update_target = ""

    def clock_info(self) -> dict[str, Any]:
        now = datetime.now(ZoneInfo(self.zone)) + timedelta(seconds=self.skew_s)
        offset = int((now.utcoffset() or timedelta(0)).total_seconds())
        return {
            "timezone": self.zone,
            "offset_s": offset,
            "label": offset_label(offset),
            "skew_s": self.skew_s,
        }

    async def set_clock(self, when: datetime | None, zone: str | None) -> dict[str, Any]:
        done: dict[str, Any] = {}
        if zone:
            self.zone = zone
            done["timezone"] = zone
        if when is not None:
            self.skew_s = round((when - datetime.now(when.tzinfo)).total_seconds())
            done["time"] = when.isoformat(timespec="seconds")
        return done

    async def wifi_status(self) -> WifiStatus:
        return WifiStatus(
            True,
            self.radio,
            self.ssid if self.radio else "",
            "192.168.0.50" if self.radio and self.ssid else "",
        )

    async def wifi_radio(self, on: bool) -> None:
        self.radio = on
        if on and not self.ssid and self.saved:
            self.ssid = next(iter(self.saved))

    async def wifi_scan(self) -> list[dict[str, Any]]:
        if not self.radio:
            raise SystemActionError("Wi-Fi is off.")
        return [{**n, "in_use": n["ssid"] == self.ssid} for n in self.networks]

    async def wifi_connect(self, ssid: str, password: str, security: str) -> WifiStatus:
        net = next((n for n in self.networks if n["ssid"] == ssid), None)
        if net is None:
            raise SystemActionError(f"Could not connect to {ssid}: network not found")
        if net["security"] and len(password) < 8:
            raise SystemActionError(f"Could not connect to {ssid}: wrong password")
        self.saved[ssid] = password
        self.ssid = ssid
        return await self.wifi_status()

    async def update_check(self, dev: bool) -> UpdateInfo:
        if not (self.radio and self.ssid):
            return UpdateInfo(
                __version__, dev, error="No internet connection. Connect to a Wi-Fi network first."
            )
        return UpdateInfo(
            __version__,
            dev,
            branch="main",
            local="caf0153",
            remote="d80aa5c",
            tags=newer_tags(self.tags, __version__),
        )

    async def update_start(self, target: str) -> None:
        self.update_target = target

    async def update_status(self) -> dict[str, Any]:
        return {
            "active": "inactive",
            "lines": [f"Simulation: would update to {self.update_target}"],
        }
