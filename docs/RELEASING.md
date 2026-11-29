# Releasing a signed build

A release build verifies, at every boot, that each installed file matches a manifest signed with the project's Ed25519 release key (SDD 16.3, FR-014). A development build (`install.sh --dev`) has no signature and shows the amber **Dev build** badge. "Release" here means signed and tamper-evident. It does not make FieldImager a validated forensic tool (see "Read this first" in the README).

## Roles of the keys

| Key | Where it lives | Who sees it |
|---|---|---|
| `release-private.pem` | One maintainer workstation, plus an offline backup (USB stick in a safe). Never in the repository, never on a FieldImager device (SR-009). | The maintainer only |
| `keys/release-pubkey.pem` | Committed to the repository; installed as `/etc/fieldimager/release-pubkey.pem` | Everyone |

Losing the private key means devices cannot take new releases until each one is reinstalled with a new public key. A leaked private key lets anyone sign software the devices will trust: generate a new pair, release, and reinstall every device.

## Once: create the key pair

On the maintainer workstation, with Python 3.11+, the `cryptography` package (`pip install cryptography`; on Debian `python3-cryptography`) and a checkout of the repository:

```bash
PYTHONPATH=src python3 -m fieldimager.tools.release keygen --out ~/fieldimager-keys
```

Windows PowerShell:

```powershell
$env:PYTHONPATH = "src"; python -m fieldimager.tools.release keygen --out $HOME\fieldimager-keys
```

The private key is written without a passphrase: keep it in a folder only you can read, and copy it to an encrypted offline backup. Copy `release-pubkey.pem` to `keys/` and commit it.

## Each release

1. On `main`, with every change merged and CI green, set the version in `pyproject.toml` and `src/fieldimager/__init__.py` (for example `1.0.1`), and commit.
2. Write the manifest from that commit (any machine):

   ```bash
   PYTHONPATH=src python3 -m fieldimager.tools.release manifest --repo . --version 1.0.1
   ```

3. Sign it on the maintainer workstation (the only step that needs the private key):

   ```bash
   PYTHONPATH=src python3 -m fieldimager.tools.release sign --key ~/fieldimager-keys/release-private.pem
   PYTHONPATH=src python3 -m fieldimager.tools.release verify --repo .
   ```

   `manifest.sig` is a public value (a signature, not a secret): it can be sent in a pull request like any other file.
4. Commit `release/manifest.json` and `release/manifest.sig`, merge, and tag that commit: `git tag v1.0.1 && git push origin v1.0.1`. Nothing else may change between the manifest and the tag, or `verify` fails on the device.

## Install or update a device

- **From the touch screen:** Admin → Software update → Check for updates lists the new tag; Install reinstalls and restarts. Calibration and the PIN are kept.
- **From a shell:** `sudo fieldimager-update v1.0.1`.
- **First install:** `git checkout v1.0.1 && sudo ./scripts/install.sh` (add `--keep-ssh` to keep remote maintenance).
- **From a development build to the first release, keeping SSH:** the development build's updater does not remember SSH, so run it once from a shell: `git -C ~/FieldImager fetch --tags origin && git -C ~/FieldImager checkout v1.0.0 && sudo ~/FieldImager/scripts/install.sh --keep-ssh --no-pin && sudo reboot`.

`install.sh` refuses a checkout whose files do not match the signed manifest.

Releases 1.0.0 and 1.0.1 cannot be installed from the touch screen: their installer could not read the clone when started by the screen update (which runs as root without `sudo`), and stopped with "not on a release tag". Install those from a shell with `sudo fieldimager-update vX.Y.Z`. From 1.0.2 on, the touch screen works, also on a device that runs 1.0.0 or 1.0.1, because the update runs the installer of the release it installs.

## What changes on a release build

- The top bar shows **Trusted** instead of Dev build; reports and logs no longer say `DEV`.
- Wi-Fi is turned off at boot and when admin mode exits; acquisition is blocked while it is on (CHK-016).
- SSH is turned off unless the installer was run with `--keep-ssh`. That choice is remembered (`/etc/fieldimager/keep-ssh`), so updates from the touch screen keep it; `sudo ./scripts/install.sh --no-ssh` turns SSH off for good.
- Any change to an installed file, or to a sealed package binary, makes the device **Untrusted** until it is reinstalled from a signed release (or resealed by an administrator).
- Updates offer only signed release tags; the development branch is no longer listed.
