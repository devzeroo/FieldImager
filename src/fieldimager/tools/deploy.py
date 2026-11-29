"""Copy a FieldImager checkout onto the device (used by ``scripts/install.sh``, SDD 20.2).

    python3 -m fieldimager.tools.deploy files --repo .     # release files, units, rules, keys
    python3 -m fieldimager.tools.deploy boot               # cmdline.txt: systemd.gpt_auto=0

Files are written atomically, owned by root, with the modes of the layout
table (``fieldimager.integrity.layout``), which is also what the manifest
checks. Files left over from an older release in the package directory are
removed, because the integrity check refuses unknown files there.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from fieldimager.core.paths import HostPaths
from fieldimager.integrity import layout

CMDLINE = ("/boot/firmware/cmdline.txt", "/boot/cmdline.txt")
CMDLINE_FLAGS = ("systemd.gpt_auto=0",)


def install_file(source: Path, dest: Path, mode: int, chown: bool) -> bool:
    """Copy when the content or mode differs. Returns whether anything changed."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    try:
        same = dest.read_bytes() == data and (dest.stat().st_mode & 0o7777) == mode
    except OSError:
        same = False
    if same:
        return False
    tmp = dest.with_name(f".{dest.name}.fieldimager-tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, mode)
    if chown:
        os.chown(tmp, 0, 0)
    os.replace(tmp, dest)
    return True


def deploy_files(repo: Path, paths: HostPaths) -> tuple[int, int]:
    """Install every layout entry; return ``(changed, removed)``."""
    chown = os.geteuid() == 0 and paths.root == Path("/")
    entries = layout.entries(repo)
    if not entries:
        raise SystemExit(f"{repo} does not look like a FieldImager checkout")
    changed = 0
    wanted: set[str] = set()
    for entry in entries:
        wanted.add(entry.installed)
        if install_file(entry.source, paths.at(entry.installed), entry.mode, chown):
            changed += 1
    removed = 0
    for closed in layout.CLOSED_DIRS:
        base = paths.at(closed)
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*"), reverse=True):
            rel = f"{closed}/{path.relative_to(base).as_posix()}"
            if path.is_dir():
                if path.name == "__pycache__":
                    shutil.rmtree(path)
                elif not any(path.iterdir()):
                    path.rmdir()
            elif rel not in wanted:
                path.unlink()
                removed += 1
    for directory in (paths.etc, paths.var):
        directory.mkdir(parents=True, exist_ok=True)
    os.chmod(paths.var, 0o700)
    config = paths.config
    if not config.exists():
        install_file(repo / "system" / "fieldimager.toml.default", config, 0o644, chown)
        changed += 1
    return changed, removed


def edit_cmdline(paths: HostPaths) -> str:
    """Add the kernel flags FieldImager needs; idempotent. Returns the file changed, or ""."""
    for candidate in CMDLINE:
        path = paths.at(candidate)
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8").strip()
        words = text.split()
        missing = [flag for flag in CMDLINE_FLAGS if flag not in words]
        if not missing:
            return ""
        backup = path.with_name(path.name + ".fieldimager.bak")
        if not backup.exists():
            shutil.copy2(path, backup)
        path.write_text(" ".join(words + missing) + "\n", encoding="utf-8")
        return candidate
    return ""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fieldimager-deploy", description=__doc__.split("\n")[0])
    parser.add_argument("action", choices=("files", "boot"))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--root", type=Path, default=Path("/"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    paths = HostPaths(args.root)
    if args.action == "files":
        changed, removed = deploy_files(args.repo.resolve(), paths)
        print(f"installed: {changed} file(s) changed, {removed} stale file(s) removed")
    else:
        changed_file = edit_cmdline(paths)
        print(f"boot: updated {changed_file}" if changed_file else "boot: nothing to change")
    return 0


if __name__ == "__main__":
    sys.exit(main())
