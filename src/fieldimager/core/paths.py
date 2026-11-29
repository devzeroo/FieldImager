"""Well-known paths shared by the daemon, the UI and the tools (SDD 7, 10.1, 16)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEVICE_SOCKET = Path("/run/fieldimager/control.sock")


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/fieldimager-{os.getuid()}"  # noqa: S108
    return Path(base) / "fieldimager"


def default_socket(sim: bool) -> Path:
    """Socket path: ``FIELDIMAGER_SOCKET``, else the device path, else a per-user path in SIM."""
    override = os.environ.get("FIELDIMAGER_SOCKET")
    if override:
        return Path(override)
    return runtime_dir() / "control.sock" if sim else DEVICE_SOCKET


@dataclass(frozen=True)
class HostPaths:
    """Every file the hardware backend reads or writes, relative to ``root``.

    On the device ``root`` is ``/``. Tests point it at a temporary tree that
    holds a fake ``/sys``, ``/proc`` and ``/etc``.
    """

    root: Path = Path("/")
    #: Integration tests on a real kernel keep ``/sys`` and ``/dev`` but move these.
    run_dir: Path | None = None
    var_dir: Path | None = None
    etc_dir: Path | None = None

    def at(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def rel(self, path: Path) -> str:
        """The absolute device path of ``path`` (strips ``root``)."""
        return "/" + str(Path(path).relative_to(self.root)).lstrip("/")

    # -- kernel ------------------------------------------------------------------------
    @property
    def sys(self) -> Path:
        return self.at("/sys")

    @property
    def proc(self) -> Path:
        return self.at("/proc")

    @property
    def dev(self) -> Path:
        return self.at("/dev")

    @property
    def udev_data(self) -> Path:
        return self.at("/run/udev/data")

    # -- configuration (sealed) ----------------------------------------------------------
    @property
    def etc(self) -> Path:
        return self.etc_dir or self.at("/etc/fieldimager")

    @property
    def config(self) -> Path:
        return self.etc / "fieldimager.toml"

    @property
    def device_json(self) -> Path:
        return self.etc / "device.json"

    @property
    def pubkey(self) -> Path:
        return self.etc / "release-pubkey.pem"

    # -- release -------------------------------------------------------------------------
    @property
    def opt(self) -> Path:
        return self.at("/opt/fieldimager")

    @property
    def lib(self) -> Path:
        return self.opt / "lib"

    @property
    def release_manifest(self) -> Path:
        return self.opt / "release" / "manifest.json"

    @property
    def release_signature(self) -> Path:
        return self.opt / "release" / "manifest.sig"

    # -- internal storage ----------------------------------------------------------------
    @property
    def var(self) -> Path:
        return self.var_dir or self.at("/var/lib/fieldimager")

    @property
    def local_manifest(self) -> Path:
        return self.var / "manifest.local.json"

    @property
    def seal(self) -> Path:
        return self.var / "seal.json"

    # -- runtime -------------------------------------------------------------------------
    @property
    def run(self) -> Path:
        return self.run_dir or self.at("/run/fieldimager")

    @property
    def integrity_json(self) -> Path:
        return self.run / "integrity.json"

    @property
    def target_mount(self) -> Path:
        return self.run / "target"

    @property
    def probe_mount(self) -> Path:
        return self.run / "probe"
