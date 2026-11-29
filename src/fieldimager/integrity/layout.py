"""Where each repository file is installed on the device (SDD 16.2, 20.2).

The same table drives ``tools/deploy`` (installation), ``tools/release``
(release manifest built from the git tree) and the DEV local manifest, so the
three can never disagree about which files are protected.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

OPT = "/opt/fieldimager"
LIB = f"{OPT}/lib"

#: Single files: repository path → installed path, mode.
SYSTEM_FILES: tuple[tuple[str, str, int], ...] = (
    ("system/udev/10-fieldimager-ro.rules", "/etc/udev/rules.d/10-fieldimager-ro.rules", 0o644),
    ("system/modprobe.d/fieldimager.conf", "/etc/modprobe.d/fieldimager.conf", 0o644),
    ("system/tmpfiles.d/fieldimager.conf", "/etc/tmpfiles.d/fieldimager.conf", 0o644),
    ("system/pam.d/fieldimager-ui", "/etc/pam.d/fieldimager-ui", 0o644),
    (
        "system/systemd/fieldimager-integrity.service",
        "/etc/systemd/system/fieldimager-integrity.service",
        0o644,
    ),
    ("system/systemd/fieldimagerd.service", "/etc/systemd/system/fieldimagerd.service", 0o644),
    ("system/systemd/fieldimager-ui.service", "/etc/systemd/system/fieldimager-ui.service", 0o644),
    ("system/bin/fieldimager-admin", "/usr/local/sbin/fieldimager-admin", 0o755),
    ("system/bin/fieldimager-update", "/usr/local/sbin/fieldimager-update", 0o755),
    ("system/bin/fieldimager-verify-log", "/usr/local/bin/fieldimager-verify-log", 0o755),
    ("system/packages.txt", f"{OPT}/system/packages.txt", 0o644),
    ("system/forbidden-packages.txt", f"{OPT}/system/forbidden-packages.txt", 0o644),
    ("system/fieldimager.toml.default", f"{OPT}/system/fieldimager.toml.default", 0o644),
    ("scripts/install.sh", f"{OPT}/scripts/install.sh", 0o755),
    ("scripts/update.sh", f"{OPT}/scripts/update.sh", 0o755),
    ("scripts/uninstall.sh", f"{OPT}/scripts/uninstall.sh", 0o755),
    ("keys/release-pubkey.pem", "/etc/fieldimager/release-pubkey.pem", 0o644),
)

#: Directory trees copied whole (Python package and QML).
TREES: tuple[tuple[str, str], ...] = (("src/fieldimager", f"{LIB}/fieldimager"),)

#: Directories that must hold only manifest files (extra files mean tampering).
CLOSED_DIRS: tuple[str, ...] = (f"{LIB}/fieldimager",)

#: Package binaries the daemon runs. Their hashes depend on the Debian build, so they
#: are pinned in the device seal at installation instead of the release manifest.
BINARIES: tuple[str, ...] = (
    "/usr/bin/ewfacquirestream",
    "/usr/bin/ewfverify",
    "/usr/sbin/blockdev",
    "/usr/sbin/blkid",
    "/usr/bin/mount",
    "/usr/bin/umount",
    "/usr/sbin/fsck.exfat",
    "/usr/sbin/e2fsck",
    "/usr/bin/cage",
    "/usr/bin/python3",
)

#: Sealed configuration: changes only through admin mode (SDD 16.1).
SEALED_CONFIG: tuple[str, ...] = (
    "/etc/fieldimager/fieldimager.toml",
    "/etc/fieldimager/device.json",
)

SKIP_PARTS = {"__pycache__"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


@dataclass(frozen=True)
class Entry:
    source: Path  # file in the repository
    installed: str  # absolute path on the device
    mode: int


def entries(repo: Path) -> list[Entry]:
    """Every file of an installation from ``repo``; missing optional files are skipped."""
    found: list[Entry] = []
    for source, installed, mode in SYSTEM_FILES:
        path = repo / source
        if path.is_file():
            found.append(Entry(path, installed, mode))
    for source, installed in TREES:
        base = repo / source
        for path in sorted(base.rglob("*")):
            if not path.is_file() or _skipped(path.relative_to(base)):
                continue
            rel = path.relative_to(base).as_posix()
            found.append(Entry(path, f"{installed}/{rel}", 0o644))
    return found


def _skipped(rel: Path) -> bool:
    return bool(SKIP_PARTS & set(rel.parts)) or rel.suffix in SKIP_SUFFIXES
