"""Integrity service (SDD 16.4, FR-013 to FR-017, CHK-001, CHK-002).

``fieldimager-integrity`` runs as a systemd oneshot before the daemon and writes
``/run/fieldimager/integrity.json``. The daemon redoes the same verification in
memory (``evaluate``) at boot and before every critical operation, and only
trusts a result when both agree.

    fieldimager-integrity                 # check, write the result (exit 0 unless it cannot)
    fieldimager-integrity make-local      # DEV install: local manifest of the installed files
    fieldimager-integrity reseal          # recreate the device seal (installation, admin mode)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fieldimager import __version__
from fieldimager.core.model import Check, CheckStatus, IntegrityResult
from fieldimager.core.paths import HostPaths
from fieldimager.integrity import layout
from fieldimager.integrity.manifest import (
    build_manifest,
    check_files,
    check_seal,
    dump,
    verify_signature,
    write_seal,
)

OK, FAIL, WARN = CheckStatus.OK, CheckStatus.FAIL, CheckStatus.WARN


def evaluate(paths: HostPaths) -> IntegrityResult:
    """Signature (or DEV), protected files and device seal. Never raises."""
    try:
        return _evaluate(paths)
    except Exception as exc:  # fail closed on anything unexpected
        return IntegrityResult(
            "UNTRUSTED",
            __version__,
            (Check("CHK-001", "Integrity check", FAIL, "error"),),
            f"The integrity check could not run: {exc}",
        )


def _evaluate(paths: HostPaths) -> IntegrityResult:
    checks: list[Check] = []
    details: dict[str, str] = {}
    release = paths.release_manifest.exists()
    if release:
        data = paths.release_manifest.read_bytes()
        try:
            signature = paths.release_signature.read_text(encoding="ascii")
            public = paths.pubkey.read_bytes()
        except OSError:
            signature, public = "", b""
        signed = bool(public) and verify_signature(data, signature, public)
        checks.append(
            Check(
                "CHK-001",
                "Manifest signature",
                OK if signed else FAIL,
                "Ed25519 valid" if signed else "invalid",
            )
        )
        if not signed:
            return _untrusted(
                checks,
                "The release signature is not valid.",
                {"path": paths.rel(paths.release_manifest)},
            )
        mode = "TRUSTED"
    elif paths.local_manifest.exists():
        data = paths.local_manifest.read_bytes()
        checks.append(Check("CHK-001", "Manifest signature", WARN, "dev build", blocking=False))
        mode = "DEV"
    else:
        checks.append(Check("CHK-001", "Manifest signature", FAIL, "no manifest"))
        return _untrusted(checks, "No software manifest is installed.", {})

    manifest = json.loads(data)
    details["manifest_sha256"] = hashlib.sha256(data).hexdigest()
    details["manifest_version"] = str(manifest.get("version", ""))
    details["mode"] = mode
    files = check_files(paths, manifest)
    total = files.checked
    good = total - len({m["path"] for m in files.mismatches if m["found"] != "extra file"})
    checks.append(
        Check("CHK-001", "Protected files", OK if not files.mismatches else FAIL, f"{good}/{total}")
    )
    if files.mismatches:
        first = files.mismatches[0]
        return _untrusted(
            checks,
            f"A protected file does not match the {'signed release' if release else 'install'}.",
            {**details, **first, "mismatches": str(len(files.mismatches))},
        )

    seal = check_seal(paths)
    seal_hash = _file_hash(paths.seal)
    details["seal_sha256"] = seal_hash
    checks.append(
        Check(
            "CHK-002",
            "Device seal",
            OK if not seal else FAIL,
            "valid" if not seal else f"changed: {Path(seal[0]['path']).name}",
        )
    )
    if seal:
        return _untrusted(
            checks,
            "The device configuration changed outside admin mode.",
            {**details, **seal[0]},
        )
    if mode == "DEV":
        checks.append(Check("CHK-014", "Development mode", WARN, "unsigned", blocking=False))
    return IntegrityResult(
        mode, str(manifest.get("version", __version__)), tuple(checks), "", details
    )


def _untrusted(checks: list[Check], reason: str, details: dict[str, str]) -> IntegrityResult:
    return IntegrityResult("UNTRUSTED", __version__, tuple(checks), reason, details)


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def write_result(paths: HostPaths, result: IntegrityResult) -> None:
    paths.run.mkdir(parents=True, exist_ok=True)
    tmp = paths.integrity_json.with_name("integrity.json.tmp")
    tmp.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, paths.integrity_json)


def read_result(paths: HostPaths) -> dict[str, Any] | None:
    try:
        return json.loads(paths.integrity_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def installed_packages(names: list[str]) -> dict[str, str]:
    """``dpkg-query`` versions of ``names``; missing packages map to ``""``."""
    if not names:
        return {}
    try:
        out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
            ["/usr/bin/dpkg-query", "-W", "-f", "${Package}\t${Version}\n", *names],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return dict.fromkeys(names, "")
    versions = dict.fromkeys(names, "")
    for line in out.stdout.splitlines():
        name, _, version = line.partition("\t")
        if name in versions:
            versions[name] = version
    return versions


def package_names(paths: HostPaths) -> list[str]:
    try:
        text = (paths.opt / "system" / "packages.txt").read_text(encoding="utf-8")
    except OSError:
        return []
    return [
        line.split("#", 1)[0].strip() for line in text.splitlines() if line.split("#", 1)[0].strip()
    ]


def make_local_manifest(paths: HostPaths, repo: Path) -> dict[str, Any]:
    """DEV: hash the installed copies of every layout file (16.5)."""
    files = []
    for entry in layout.entries(repo):
        installed = paths.at(entry.installed)
        if installed.is_file():
            files.append((entry.installed, installed, entry.mode))
    commit = _git_commit(repo)
    manifest = build_manifest(
        files,
        version=__version__,
        git_commit=commit,
        mode="dev",
        packages=installed_packages(package_names(paths)),
    )
    paths.local_manifest.parent.mkdir(parents=True, exist_ok=True)
    paths.local_manifest.write_bytes(dump(manifest))
    os.chmod(paths.local_manifest, 0o644)
    return manifest


def _git_commit(repo: Path) -> str:
    try:
        out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
            ["/usr/bin/git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fieldimager-integrity", description=__doc__.split("\n")[0]
    )
    parser.add_argument(
        "action", nargs="?", default="check", choices=("check", "make-local", "reseal")
    )
    parser.add_argument("--root", type=Path, default=Path("/"), help=argparse.SUPPRESS)
    parser.add_argument("--repo", type=Path, help="source checkout (make-local)")
    parser.add_argument("-q", "--quiet", action="store_true")
    args = parser.parse_args(argv)
    paths = HostPaths(args.root)
    if args.action == "make-local":
        if args.repo is None:
            parser.error("make-local needs --repo")
        manifest = make_local_manifest(paths, args.repo)
        print(f"local manifest: {len(manifest['files'])} files → {paths.local_manifest}")
        return 0
    if args.action == "reseal":
        seal = write_seal(paths)
        print(f"device seal: {len(seal['config'])} config files, {len(seal['binaries'])} binaries")
        return 0
    result = evaluate(paths)
    try:
        write_result(paths, result)
    except OSError as exc:
        print(f"fieldimager-integrity: cannot write the result: {exc}", file=sys.stderr)
        return 1
    if not args.quiet:
        print(f"{result.status}: {result.reason or 'all checks passed'}")
        for check in result.checks:
            print(f"  {check.id} {check.label}: {check.value} ({check.status.value})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
