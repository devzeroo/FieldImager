"""System pre-check items of the device (SDD FR-019: CHK-003 to CHK-006, CHK-009, CHK-011, CHK-015).

Each function returns one ``Check``. They read files and ask ``systemctl`` and
``dpkg-query``; none of them changes anything.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from fieldimager.core.model import Check, CheckStatus
from fieldimager.core.paths import HostPaths

OK, WARN, FAIL = CheckStatus.OK, CheckStatus.WARN, CheckStatus.FAIL
SYSTEMCTL = "/usr/bin/systemctl"
DPKG_QUERY = "/usr/bin/dpkg-query"
RULE = "/etc/udev/rules.d/10-fieldimager-ro.rules"
MODPROBE = "/etc/modprobe.d/fieldimager.conf"
MIN_INTERNAL_FREE = 1 << 30


def run(argv: list[str], timeout: float = 10) -> tuple[int, str]:
    try:
        out = subprocess.run(  # noqa: S603 - fixed binaries, list arguments
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return out.returncode, out.stdout.strip()


class SystemChecks:
    def __init__(self, paths: HostPaths, runner=run) -> None:
        self.paths = paths
        self.run = runner

    # -- helpers -------------------------------------------------------------------------

    def unit_state(self, unit: str) -> tuple[str, str]:
        """``(is-enabled, is-active)``; ``not-found`` when the unit does not exist."""
        _, enabled = self.run([SYSTEMCTL, "is-enabled", unit])
        _, active = self.run([SYSTEMCTL, "is-active", unit])
        return enabled or "not-found", active or "unknown"

    def installed(self, package: str) -> bool:
        code, status = self.run([DPKG_QUERY, "-W", "-f", "${Status}", package])
        return code == 0 and status.endswith("installed") and "not-installed" not in status

    # -- checks --------------------------------------------------------------------------

    def ro_rule(self) -> Check:
        path = self.paths.at(RULE)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return Check("CHK-003", "Read-only rule", FAIL, "missing")
        ok = "blockdev --setro" in text and 'SUBSYSTEMS=="usb"' in text
        return Check("CHK-003", "Read-only rule", OK if ok else FAIL, "loaded" if ok else "changed")

    def automount(self) -> Check:
        enabled, active = self.unit_state("udisks2.service")
        safe = (enabled in ("masked", "not-found", "")) and active != "active"
        fstab_usb = self._fstab_mentions_usb()
        if not safe:
            return Check("CHK-004", "Automount", FAIL, f"udisks2 {enabled}/{active}")
        if fstab_usb:
            return Check("CHK-004", "Automount", FAIL, "USB entry in fstab")
        return Check("CHK-004", "Automount", OK, "absent" if enabled == "not-found" else "masked")

    def _fstab_mentions_usb(self) -> bool:
        try:
            text = self.paths.at("/etc/fstab").read_text(encoding="utf-8")
        except OSError:
            return False
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if line.startswith("/dev/sd") or ("/dev/disk/by-path/" in line and "usb" in line):
                return True
        return False

    def forbidden(self) -> Check:
        """Every forbidden package is removed, or its units are masked and inactive (12.2)."""
        path = self.paths.opt / "system" / "forbidden-packages.txt"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return Check("CHK-005", "Forbidden services", FAIL, "list missing")
        active = []
        for raw in lines:
            words = raw.split("#", 1)[0].split()
            if not words:
                continue
            package, units = words[0], words[1:]
            if not self.installed(package):
                continue
            if not units:
                active.append(package)
                continue
            for unit in units:
                enabled, state = self.unit_state(unit)
                if enabled not in ("masked", "not-found") or state == "active":
                    active.append(unit)
        if active:
            return Check(
                "CHK-005", "Forbidden services", FAIL, f"{len(active)} active: {active[0]}"
            )
        return Check("CHK-005", "Forbidden services", OK, "0 active")

    def sg_module(self) -> Check:
        try:
            modules = (self.paths.proc / "modules").read_text(encoding="utf-8")
        except OSError:
            modules = ""
        loaded = any(line.split(" ", 1)[0] == "sg" for line in modules.splitlines())
        try:
            conf = self.paths.at(MODPROBE).read_text(encoding="utf-8")
        except OSError:
            conf = ""
        blocked = "install sg /bin/false" in conf
        if loaded:
            return Check("CHK-006", "sg module", FAIL, "loaded")
        return Check(
            "CHK-006", "sg module", OK if blocked else FAIL, "blocked" if blocked else "not blocked"
        )

    def internal_storage(self) -> Check:
        var = self.paths.var
        try:
            var.mkdir(parents=True, exist_ok=True)
            probe = var / ".write-test"
            probe.write_bytes(b"ok")
            probe.unlink()
            st = os.statvfs(var)
        except OSError as exc:
            return Check("CHK-009", "Internal storage", FAIL, f"not writable ({exc.strerror})")
        free = st.f_bavail * st.f_frsize
        text = f"{free / 1e9:.1f} GB free"
        return Check("CHK-009", "Internal storage", OK if free >= MIN_INTERNAL_FREE else FAIL, text)

    def e01_tools(self, version: str) -> Check:
        missing = [
            b
            for b in ("/usr/bin/ewfacquirestream", "/usr/bin/ewfverify")
            if not self.paths.at(b).exists()
        ]
        if missing:
            return Check("CHK-011", "E01 tools", FAIL, f"missing {Path(missing[0]).name}")
        return Check("CHK-011", "E01 tools", OK, f"ewf-tools {version or 'present'}")

    def desktop_mode(self) -> Check:
        enabled, _ = self.unit_state("lightdm.service")
        _, default = self.run([SYSTEMCTL, "get-default"])
        on = enabled == "enabled" or default == "graphical.target"
        return Check(
            "CHK-015",
            "Desktop mode",
            FAIL if on else OK,
            "on" if on else "off",
            "Run: sudo fieldimager-admin desktop-mode off" if on else "",
        )

    def rtc(self) -> bool:
        return self.paths.dev.joinpath("rtc0").exists() or self.paths.dev.joinpath("rtc").exists()
