"""Release signing, run off the device (SDD 16.3, SR-009).

    python3 -m fieldimager.tools.release keygen --out ~/fieldimager-keys
    python3 -m fieldimager.tools.release manifest --repo . --version 1.0.0
    python3 -m fieldimager.tools.release sign --key ~/fieldimager-keys/release-private.pem
    python3 -m fieldimager.tools.release verify --repo .

``manifest`` writes ``release/manifest.json`` from the checkout, ``sign`` writes
``release/manifest.sig``. The private key never goes into the repository or
onto the device; only ``keys/release-pubkey.pem`` is committed.
``install.sh`` runs ``verify`` before installing a tag.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from fieldimager.integrity import layout
from fieldimager.integrity.manifest import (
    build_manifest,
    dump,
    generate_keypair,
    sha256_file,
    sign,
    verify_signature,
)


def release_manifest(repo: Path, version: str) -> dict:
    files = [
        (e.installed, e.source, e.mode)
        for e in layout.entries(repo)
        if not e.installed.startswith("/opt/fieldimager/release/")
    ]
    names = [
        line.split("#", 1)[0].strip()
        for line in (repo / "system" / "packages.txt").read_text(encoding="utf-8").splitlines()
        if line.split("#", 1)[0].strip()
    ]
    return build_manifest(
        files,
        version=version,
        git_commit=_git(repo, "rev-parse", "HEAD"),
        packages=dict.fromkeys(names, ""),
    )


def verify_checkout(repo: Path) -> list[str]:
    """Problems that stop installing this checkout as a release (empty list: fine)."""
    manifest_path = repo / "release" / "manifest.json"
    signature = repo / "release" / "manifest.sig"
    pubkey = repo / "keys" / "release-pubkey.pem"
    for path in (manifest_path, signature, pubkey):
        if not path.is_file():
            return [f"missing {path.relative_to(repo)}"]
    data = manifest_path.read_bytes()
    if not verify_signature(data, signature.read_text(encoding="ascii"), pubkey.read_bytes()):
        return ["release/manifest.sig does not match release/manifest.json and the public key"]
    manifest = json.loads(data)
    by_path = {item["path"]: item for item in manifest.get("files", [])}
    problems = []
    for entry in layout.entries(repo):
        item = by_path.pop(entry.installed, None)
        if item is None:
            problems.append(f"{entry.source.relative_to(repo)} is not in the manifest")
        elif item["sha256"] != sha256_file(entry.source):
            problems.append(f"{entry.source.relative_to(repo)} differs from the manifest")
    problems += [f"{path} is in the manifest but not in the checkout" for path in by_path]
    return problems


def _git(repo: Path, *args: str) -> str:
    try:
        out = subprocess.run(  # noqa: S603 - fixed binary, list arguments
            ["/usr/bin/git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fieldimager-release", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="action", required=True)
    keygen = sub.add_parser("keygen", help="create an Ed25519 key pair")
    keygen.add_argument("--out", type=Path, required=True)
    man = sub.add_parser("manifest", help="write release/manifest.json")
    man.add_argument("--repo", type=Path, default=Path.cwd())
    man.add_argument("--version", required=True)
    sig = sub.add_parser("sign", help="write release/manifest.sig")
    sig.add_argument("--repo", type=Path, default=Path.cwd())
    sig.add_argument("--key", type=Path, required=True)
    ver = sub.add_parser("verify", help="check the checkout against its signed manifest")
    ver.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)

    if args.action == "keygen":
        args.out.mkdir(parents=True, exist_ok=True)
        private_path = args.out / "release-private.pem"
        if private_path.exists():
            print(f"{private_path} already exists; not overwriting", file=sys.stderr)
            return 1
        private, public = generate_keypair()
        fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(private)
        (args.out / "release-pubkey.pem").write_bytes(public)
        print(f"private key: {private_path} (keep it offline, never commit it)")
        print(f"public key:  {args.out / 'release-pubkey.pem'} (copy to keys/ in the repository)")
        return 0
    repo = args.repo.resolve()
    if args.action == "manifest":
        manifest = release_manifest(repo, args.version)
        out = repo / "release" / "manifest.json"
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(dump(manifest))
        print(f"{out}: {len(manifest['files'])} files")
        return 0
    if args.action == "sign":
        data = (repo / "release" / "manifest.json").read_bytes()
        (repo / "release" / "manifest.sig").write_text(sign(data, args.key.read_bytes()))
        print("release/manifest.sig written")
        return 0
    problems = verify_checkout(repo)
    for problem in problems:
        print(f"fieldimager-release: {problem}", file=sys.stderr)
    if not problems:
        print("release signature and files verified")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
