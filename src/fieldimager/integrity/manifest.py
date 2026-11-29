"""Release manifest, Ed25519 signature and device seal (SDD 16, FR-013 to FR-018).

The manifest lists every protected file with its SHA-256 and mode. A release
manifest is signed off the device; its signature is verified with the public
key installed in ``/etc/fieldimager``. A DEV installation (``install.sh --dev``)
writes an unsigned local manifest instead: tampering after installation is
still detected, but the build is flagged DEV everywhere (16.5).

The device seal pins what only admin mode may change (``fieldimager.toml``,
``device.json``) and the hashes of the package binaries the daemon runs.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fieldimager.core.paths import HostPaths
from fieldimager.integrity import layout

SCHEMA = 1
PRODUCT = "FieldImager"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_manifest(
    files: list[tuple[str, Path, int]],
    *,
    version: str,
    git_commit: str = "",
    mode: str = "release",
    packages: dict[str, str] | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """``files`` holds ``(installed path, file to hash, mode)``."""
    return {
        "schema": SCHEMA,
        "product": PRODUCT,
        "version": version,
        "git_commit": git_commit,
        "created_at": created_at or now_utc(),
        "mode": mode,
        "hash_alg": "sha256",
        "files": [
            {"path": installed, "sha256": sha256_file(source), "mode": f"{file_mode:04o}"}
            for installed, source, file_mode in sorted(files)
        ],
        "packages": dict(sorted((packages or {}).items())),
        "binaries": list(layout.BINARIES),
    }


def dump(manifest: dict[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")


# -- signatures -----------------------------------------------------------------------------


def sign(data: bytes, private_pem: bytes) -> str:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    key = load_pem_private_key(private_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("the release key must be Ed25519")
    return base64.b64encode(key.sign(data)).decode("ascii") + "\n"


def verify_signature(data: bytes, signature_text: str, public_pem: bytes) -> bool:
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
    except ImportError:  # pragma: no cover - python3-cryptography is a required package
        return False
    try:
        key = load_pem_public_key(public_pem)
        signature = base64.b64decode(signature_text.strip(), validate=True)
    except (ValueError, TypeError):
        return False
    if not isinstance(key, Ed25519PublicKey):
        return False
    try:
        key.verify(signature, data)
    except InvalidSignature:
        return False
    return True


def generate_keypair() -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private, public


# -- file checks ----------------------------------------------------------------------------


@dataclass
class FileReport:
    checked: int = 0
    mismatches: list[dict[str, str]] = field(default_factory=list)

    def add(self, path: str, expected: str, found: str) -> None:
        self.mismatches.append({"path": path, "expected": expected, "found": found})


def check_files(paths: HostPaths, manifest: dict[str, Any]) -> FileReport:
    """SHA-256, mode and ownership of every listed file; extra files in closed directories."""
    report = FileReport()
    listed: set[str] = set()
    for item in manifest.get("files", []):
        installed = str(item.get("path", ""))
        listed.add(installed)
        report.checked += 1
        local = paths.at(installed)
        try:
            st = local.lstat()
        except OSError:
            report.add(installed, item.get("sha256", ""), "missing")
            continue
        if not stat.S_ISREG(st.st_mode):
            report.add(installed, "regular file", "not a regular file")
            continue
        found = sha256_file(local)
        if found != item.get("sha256"):
            report.add(installed, str(item.get("sha256")), found)
            continue
        want_mode = int(str(item.get("mode", "0644")), 8)
        if stat.S_IMODE(st.st_mode) != want_mode:
            report.add(installed, f"mode {want_mode:04o}", f"mode {stat.S_IMODE(st.st_mode):04o}")
        elif paths.root == Path("/") and st.st_uid != 0:
            report.add(installed, "owner root", f"owner uid {st.st_uid}")  # SR-010
    for closed in layout.CLOSED_DIRS:
        base = paths.at(closed)
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            rel = path.relative_to(base)
            if path.is_dir() or layout._skipped(rel):
                continue
            installed = f"{closed}/{rel.as_posix()}"
            if installed not in listed:
                report.add(installed, "not in the manifest", "extra file")
    return report


# -- device seal ----------------------------------------------------------------------------


def _hash_or_none(path: Path) -> str | None:
    try:
        return sha256_file(path)
    except FileNotFoundError:
        return None


def make_seal(paths: HostPaths, binaries: tuple[str, ...] = layout.BINARIES) -> dict[str, Any]:
    pinned = {}
    for binary in binaries:
        real = paths.at(binary)
        if real.exists():
            pinned[binary] = sha256_file(real.resolve())
    return {
        "schema": SCHEMA,
        "created_at": now_utc(),
        "config": {path: _hash_or_none(paths.at(path)) for path in layout.SEALED_CONFIG},
        "binaries": pinned,
    }


def write_seal(paths: HostPaths) -> dict[str, Any]:
    seal = make_seal(paths)
    paths.seal.parent.mkdir(parents=True, exist_ok=True)
    tmp = paths.seal.with_name(paths.seal.name + ".tmp")
    tmp.write_bytes(dump(seal))
    os.chmod(tmp, 0o644)
    os.replace(tmp, paths.seal)
    return seal


def check_seal(paths: HostPaths) -> list[dict[str, str]]:
    """Differences between the seal and the current files; a missing seal is one difference."""
    try:
        seal = json.loads(paths.seal.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [{"path": paths.rel(paths.seal), "expected": "present", "found": "missing"}]
    except (OSError, json.JSONDecodeError):
        return [{"path": paths.rel(paths.seal), "expected": "valid JSON", "found": "unreadable"}]
    problems = []
    for path, expected in (seal.get("config") or {}).items():
        found = _hash_or_none(paths.at(path))
        if found != expected:
            problems.append({"path": path, "expected": str(expected), "found": str(found)})
    for path, expected in (seal.get("binaries") or {}).items():
        real = paths.at(path)
        found = sha256_file(real.resolve()) if real.exists() else None
        if found != expected:
            problems.append({"path": path, "expected": str(expected), "found": str(found)})
    return problems
