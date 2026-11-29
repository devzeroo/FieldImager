"""``fieldimager-admin``: device administration from a root shell (SDD 20.2, CHK-015).

    sudo fieldimager-admin status
    sudo fieldimager-admin set-pin
    sudo fieldimager-admin desktop-mode on|off|status
    sudo fieldimager-admin reset-calibration

Every change rewrites the device seal, so the integrity check keeps passing,
and is appended to ``/var/lib/fieldimager/admin.log``.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from fieldimager.core.errors import ConfigError
from fieldimager.core.paths import HostPaths
from fieldimager.core.pin import MAX_LEN, MIN_LEN, hash_pin, valid_format
from fieldimager.devices.calibration import DeviceFile, load_device_file, save_device_file
from fieldimager.integrity.manifest import write_seal
from fieldimager.integrity.service import evaluate

SYSTEMCTL = "/usr/bin/systemctl"


def systemctl(*args: str) -> int:
    return subprocess.run([SYSTEMCTL, *args], check=False).returncode  # noqa: S603


def systemctl_out(*args: str) -> str:
    out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
        [SYSTEMCTL, *args], capture_output=True, text=True, check=False
    )
    return out.stdout.strip()


def note(paths: HostPaths, text: str) -> None:
    paths.var.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    with open(paths.var / "admin.log", "a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {text}\n")


def read_pin(stdin: bool) -> str:
    if stdin:
        lines = sys.stdin.read().split()
        if len(lines) < 2 or lines[0] != lines[1]:
            raise SystemExit("set-pin --stdin expects the PIN twice")
        return lines[0]
    for _ in range(3):
        first = getpass.getpass(f"New admin PIN ({MIN_LEN} to {MAX_LEN} digits): ")
        if not valid_format(first):
            print("Use digits only.")
            continue
        if getpass.getpass("Repeat the PIN: ") == first:
            return first
        print("The PINs do not match.")
    raise SystemExit("PIN not changed")


def cmd_set_pin(paths: HostPaths, stdin: bool, restart: bool) -> int:
    device = load_device_file(paths.device_json)
    pin = read_pin(stdin)
    save_device_file(
        paths.device_json, DeviceFile(device.ports, hash_pin(pin), device.calibrated_at)
    )
    write_seal(paths)
    note(paths, "admin PIN changed; seal recreated")
    print("Admin PIN saved.")
    if restart:
        systemctl("try-restart", "fieldimagerd.service")
    return 0


def cmd_reset_calibration(paths: HostPaths) -> int:
    device = load_device_file(paths.device_json)
    save_device_file(paths.device_json, DeviceFile({}, device.admin_pin))
    write_seal(paths)
    note(paths, "port calibration removed; seal recreated")
    systemctl("try-restart", "fieldimagerd.service")
    print("Calibration removed. The device opens the calibration wizard after the PIN.")
    return 0


def cmd_desktop(paths: HostPaths, action: str) -> int:
    if action == "status":
        enabled = systemctl_out("is-enabled", "lightdm.service")
        default = systemctl_out("get-default")
        print(f"lightdm: {enabled or 'not installed'}; default target: {default}")
        return 0
    if action == "on":
        note(paths, "desktop maintenance mode ON")
        systemctl("stop", "fieldimager-ui.service")
        systemctl("set-default", "graphical.target")
        systemctl("enable", "lightdm.service")
        systemctl("start", "lightdm.service")
        print("Desktop maintenance mode is ON. The pre-check blocks acquisition (CHK-015).")
        print("Turn it off with: sudo fieldimager-admin desktop-mode off")
        return 0
    note(paths, "desktop maintenance mode OFF")
    systemctl("disable", "lightdm.service")
    systemctl("set-default", "multi-user.target")
    systemctl("stop", "lightdm.service")
    systemctl("start", "fieldimager-ui.service")
    print("Desktop maintenance mode is OFF.")
    return 0


def cmd_status(paths: HostPaths) -> int:
    try:
        device = load_device_file(paths.device_json)
    except ConfigError as exc:
        print(f"device.json: {exc}")
        device = DeviceFile({})
    result = evaluate(paths)
    print(f"Integrity: {result.status} {result.reason}".rstrip())
    for check in result.checks:
        print(f"  {check.id} {check.label}: {check.value}")
    print(f"Admin PIN: {'set' if device.admin_pin else 'NOT SET (sudo fieldimager-admin set-pin)'}")
    if device.calibrated:
        print(f"Calibrated: {device.calibrated_at}")
        for port, spec in sorted(device.ports.items()):
            print(f"  {port.value}: {spec.controller} usb3={spec.usb3} usb2={spec.usb2}")
    else:
        print("Calibrated: no (the wizard opens after the admin PIN)")
    for unit in ("fieldimager-integrity", "fieldimagerd", "fieldimager-ui"):
        print(f"{unit}: {systemctl_out('is-active', unit + '.service') or 'unknown'}")
    integrity_json = paths.integrity_json
    if integrity_json.exists():
        boot = json.loads(integrity_json.read_text(encoding="utf-8"))
        print(f"Integrity at boot: {boot.get('status')} {boot.get('reason', '')}".rstrip())
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fieldimager-admin", description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=Path("/"), help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="integrity, PIN, calibration and services")
    pin = sub.add_parser("set-pin", help="set the admin PIN")
    pin.add_argument("--stdin", action="store_true", help="read the PIN twice from stdin")
    pin.add_argument("--no-restart", action="store_true", help="do not restart the daemon")
    desk = sub.add_parser("desktop-mode", help="desktop maintenance mode")
    desk.add_argument("mode", choices=("on", "off", "status"))
    sub.add_parser("reset-calibration", help="forget the SOURCE/TARGET ports")
    args = parser.parse_args(argv)
    if os.geteuid() != 0 and args.root == Path("/"):
        print("fieldimager-admin: run it with sudo", file=sys.stderr)
        return 2
    paths = HostPaths(args.root)
    if args.action == "status":
        return cmd_status(paths)
    if args.action == "set-pin":
        return cmd_set_pin(paths, args.stdin, not args.no_restart)
    if args.action == "desktop-mode":
        return cmd_desktop(paths, args.mode)
    return cmd_reset_calibration(paths)


if __name__ == "__main__":
    sys.exit(main())
