"""Manifest, Ed25519 signature, device seal and the integrity service (SDD 16, FR-013 to FR-017)."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from fieldimager.core.paths import HostPaths
from fieldimager.integrity import layout
from fieldimager.integrity.manifest import (
    build_manifest,
    check_files,
    check_seal,
    dump,
    generate_keypair,
    sign,
    verify_signature,
    write_seal,
)
from fieldimager.integrity.service import evaluate, main, read_result
from fieldimager.tools import deploy, release

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def keys():
    return generate_keypair()


@pytest.mark.req("FR-014")
def test_signature_round_trip_and_tampering(keys):
    private, public = keys
    data = b'{"files": []}\n'
    sig = sign(data, private)
    assert verify_signature(data, sig, public)
    assert not verify_signature(data + b" ", sig, public)
    other_private, other_public = generate_keypair()
    assert not verify_signature(data, sig, other_public)  # public key swapped
    assert not verify_signature(data, sign(data, other_private), public)  # signature swapped
    assert not verify_signature(data, "not base64!", public)


@pytest.fixture
def device(tmp_path, keys):
    """A FieldImager installed from this checkout into a temporary root, signed release."""
    root = tmp_path / "root"
    paths = HostPaths(root)
    deploy.deploy_files(REPO, paths)
    private, public = keys
    manifest = release.release_manifest(REPO, "1.0.0")
    # The device trusts this test key, not the project's committed one: list the key it has.
    for item in manifest["files"]:
        if item["path"] == "/etc/fieldimager/release-pubkey.pem":
            item["sha256"] = hashlib.sha256(public).hexdigest()
    (paths.opt / "release").mkdir(parents=True, exist_ok=True)
    paths.release_manifest.write_bytes(dump(manifest))
    paths.release_signature.write_text(sign(paths.release_manifest.read_bytes(), private))
    paths.pubkey.write_bytes(public)
    for binary in layout.BINARIES[:2]:
        fake = paths.at(binary)
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_bytes(b"binary " + binary.encode())
    write_seal(paths)
    return paths


@pytest.mark.req("FR-013", "FR-015", "CHK-001", "CHK-002")
def test_signed_install_is_trusted(device):
    result = evaluate(device)
    assert result.status == "TRUSTED", (result.reason, result.details)
    labels = {c.label: c.value for c in result.checks}
    assert labels["Manifest signature"] == "Ed25519 valid"
    assert labels["Device seal"] == "valid"
    assert result.details["manifest_sha256"]
    assert main(["--root", str(device.root), "-q"]) == 0
    assert read_result(device)["status"] == "TRUSTED"


@pytest.mark.req("FR-013", "SR-008")
def test_a_changed_python_file_is_untrusted(device):
    target = device.lib / "fieldimager" / "daemon" / "policy.py"
    target.write_text(target.read_text() + "\n# tampered\n")
    result = evaluate(device)
    assert result.status == "UNTRUSTED"
    assert result.details["path"].endswith("daemon/policy.py")


@pytest.mark.req("FR-013", "FR-018")
def test_changed_udev_rule_and_extra_module_are_untrusted(device):
    rule = device.at("/etc/udev/rules.d/10-fieldimager-ro.rules")
    rule.write_text("# nothing\n")
    assert evaluate(device).status == "UNTRUSTED"
    shutil.copy(REPO / "system/udev/10-fieldimager-ro.rules", rule)
    assert evaluate(device).status == "TRUSTED"
    (device.lib / "fieldimager" / "json.py").write_text("planted = True\n")
    result = evaluate(device)
    assert result.status == "UNTRUSTED" and result.details["found"] == "extra file"


@pytest.mark.req("FR-014", "SR-007")
def test_manifest_changed_without_resigning_is_untrusted(device):
    data = json.loads(device.release_manifest.read_text())
    data["files"] = data["files"][1:]
    device.release_manifest.write_bytes(dump(data))
    result = evaluate(device)
    assert result.status == "UNTRUSTED" and "signature" in result.reason


@pytest.mark.req("FR-014")
def test_swapped_public_key_is_untrusted(device):
    device.pubkey.write_bytes(generate_keypair()[1])
    assert evaluate(device).status == "UNTRUSTED"


@pytest.mark.req("CHK-002")
def test_device_json_changed_outside_admin_breaks_the_seal(device):
    device.device_json.write_text('{"schema": 1}\n')
    result = evaluate(device)
    assert result.status == "UNTRUSTED" and "admin mode" in result.reason
    write_seal(device)  # what admin mode does after a change
    assert evaluate(device).status == "TRUSTED"


@pytest.mark.req("CHK-002")
def test_a_replaced_binary_breaks_the_seal(device):
    device.at(layout.BINARIES[0]).write_bytes(b"other build")
    assert check_seal(device)[0]["path"] == layout.BINARIES[0]
    assert evaluate(device).status == "UNTRUSTED"


@pytest.mark.req("CHK-014", "FR-017")
def test_dev_install_uses_a_local_manifest(tmp_path):
    from fieldimager.integrity.service import make_local_manifest

    paths = HostPaths(tmp_path / "root")
    deploy.deploy_files(REPO, paths)
    make_local_manifest(paths, REPO)
    write_seal(paths)
    result = evaluate(paths)
    assert result.status == "DEV"
    assert any(c.id == "CHK-014" for c in result.checks)
    (paths.lib / "fieldimager" / "__init__.py").write_text("tampered = 1\n")
    assert evaluate(paths).status == "UNTRUSTED"


@pytest.mark.req("FR-013")
def test_no_manifest_at_all_is_untrusted(tmp_path):
    result = evaluate(HostPaths(tmp_path))
    assert result.status == "UNTRUSTED"


@pytest.mark.req("FR-014")
def test_release_tool_verifies_a_checkout(tmp_path, keys):
    repo = tmp_path / "repo"
    shutil.copytree(REPO / "src", repo / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(REPO / "system", repo / "system")
    shutil.copytree(REPO / "scripts", repo / "scripts")
    (repo / "keys").mkdir()
    private, public = keys
    (repo / "keys" / "release-pubkey.pem").write_bytes(public)
    key = tmp_path / "private.pem"
    key.write_bytes(private)
    assert release.main(["manifest", "--repo", str(repo), "--version", "1.0.0"]) == 0
    assert release.main(["sign", "--repo", str(repo), "--key", str(key)]) == 0
    assert release.main(["verify", "--repo", str(repo)]) == 0
    (repo / "src/fieldimager/core/ids.py").write_text("# changed\n")
    assert release.verify_checkout(repo) == [
        "src/fieldimager/core/ids.py differs from the manifest"
    ]


def test_keygen_never_overwrites(tmp_path):
    assert release.main(["keygen", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "release-private.pem").stat().st_mode & 0o777 == 0o600
    assert release.main(["keygen", "--out", str(tmp_path)]) == 1


def test_check_files_reports_mode_changes(tmp_path):
    paths = HostPaths(tmp_path)
    target = tmp_path / "opt/fieldimager/lib/fieldimager/x.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n")
    target.chmod(0o644)
    manifest = build_manifest(
        [("/opt/fieldimager/lib/fieldimager/x.py", target, 0o644)], version="t"
    )
    assert check_files(paths, manifest).mismatches == []
    target.chmod(0o666)
    assert check_files(paths, manifest).mismatches[0]["found"] == "mode 0666"


@pytest.mark.req("SR-010")
def test_deploy_is_idempotent_and_removes_stale_files(tmp_path):
    paths = HostPaths(tmp_path)
    changed, _ = deploy.deploy_files(REPO, paths)
    assert changed > 50
    assert (tmp_path / "etc/fieldimager/fieldimager.toml").exists()
    stale = paths.lib / "fieldimager" / "old_module.py"
    stale.write_text("")
    changed, removed = deploy.deploy_files(REPO, paths)
    assert (changed, removed) == (0, 1) and not stale.exists()
    assert (tmp_path / "usr/local/sbin/fieldimager-admin").stat().st_mode & 0o777 == 0o755


def test_cmdline_gets_gpt_auto_off_once(tmp_path):
    cmdline = tmp_path / "boot/firmware/cmdline.txt"
    cmdline.parent.mkdir(parents=True)
    cmdline.write_text("console=serial0,115200 root=PARTUUID=1 rootwait\n")
    paths = HostPaths(tmp_path)
    assert deploy.edit_cmdline(paths) == "/boot/firmware/cmdline.txt"
    assert cmdline.read_text().strip().endswith("systemd.gpt_auto=0")
    assert deploy.edit_cmdline(paths) == ""
    assert (tmp_path / "boot/firmware/cmdline.txt.fieldimager.bak").exists()


def test_service_cli_make_local_and_reseal(tmp_path, capsys):
    root = tmp_path / "root"
    deploy.deploy_files(REPO, HostPaths(root))
    assert main(["--root", str(root), "make-local", "--repo", str(REPO)]) == 0
    assert main(["--root", str(root), "reseal"]) == 0
    assert main(["--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "local manifest" in out and "DEV" in out
    assert read_result(HostPaths(root))["status"] == "DEV"


def test_unreadable_seal_is_reported(tmp_path):
    paths = HostPaths(tmp_path)
    paths.var.mkdir(parents=True)
    paths.seal.write_text("{broken")
    assert check_seal(paths)[0]["found"] == "unreadable"
