# FieldImager

Experimental, portable digital media acquisition appliance (not for court-grade forensics) built on a **Raspberry Pi 5** with a dedicated touch interface.

- **SOURCE** port is always read-only; the **TARGET** port is enabled for writing only on the calibrated physical port and with the `TargetMedia` label.
- **RAW** and **E01** images, **SHA-256** (MD5 optional), post-acquisition verification.
- Hash-chained JSONL audit log and session report.
- Signed software baseline (Ed25519) verified at boot.

> This device is not a certified hardware write blocker.

## Documentation

- [Software Design Document (SDD v1.0)](docs/SDD.md)
- [Review of spec v0.1.5](docs/review/2026-11-29-review-sdd-v0.1.5.md)
- [Reference screens](docs/ui/mockups.html)
- [Original "Portable Imager" spec v0.1.5](docs/history/Portable_Imager_SDD_v0.1.5.md) (archived as received, in Portuguese)

## Status

Milestones **M0 to M4** are implemented (SDD §25): the audit log, the daemon and its state machine, the touch UI, real device handling and SOURCE protection, RAW and E01 acquisition with verification and the PDF report, the signed software baseline, and the installer that turns the Pi into a kiosk. CI runs the protection and acquisition paths against a real Linux kernel with loop devices. **M5** (testing on the real Pi: calibration, exFAT media, display, performance) is next; follow [`tests/hardware/README.md`](tests/hardware/README.md).

There is no signed release yet, so the Pi can only be installed as a **development build** (`--dev`), which shows a permanent DEV banner and marks every report.

## Install on the Raspberry Pi 5

Raspberry Pi OS 64-bit (trixie), desktop or Lite, with network access during installation.

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/devzeroo/FieldImager.git
cd FieldImager
sudo ./scripts/install.sh --dev      # a signed tag later: git checkout v1.0.0 && sudo ./scripts/install.sh
sudo reboot
```

The installer asks for the admin PIN, disables the desktop and boots straight into the FieldImager screen. With `--dev`, SSH stays on. On first boot the calibration wizard asks for one USB stick in the SOURCE port, then one in the TARGET port. TARGET media must be exFAT or ext4 with the label `TargetMedia`.

- Back to the desktop for maintenance: `sudo fieldimager-admin desktop-mode on` (and `off` to return to kiosk mode).
- Update the development build: `sudo fieldimager-update --dev` (pulls the branch of the clone and reinstalls).
- Remove FieldImager: `sudo ./scripts/uninstall.sh` (add `--purge` to delete the configuration and logs too).
- Date, time and time zone: tap the clock in the top bar (admin PIN). Changes are in the audit log.
- Lost Wi-Fi after the first boot into kiosk mode? A password saved only for the desktop user is not available any more. Plug a USB keyboard, press Ctrl+Alt+F2, sign in, and run `sudo nmcli --ask dev wifi connect "<network>"`; Ctrl+Alt+F1 returns to the FieldImager screen.

### Preparing TARGET media

- Format it as exFAT or ext4 with the label `TargetMedia` (exFAT allows at most 11 characters).
- **Always eject it safely** before unplugging it from the computer that prepared it ("Eject" on Windows or macOS, `umount` on Linux). A volume pulled out while mounted keeps a "dirty" flag, and FieldImager rejects it as "not cleanly unmounted".
- To clear that flag: on Windows, `chkdsk X: /f` (X is the drive letter) and then "Eject"; on Linux, `sudo fsck.exfat -y /dev/sdX1` or `sudo e2fsck -p /dev/sdX1` with the volume unmounted.
- FieldImager itself unmounts the TARGET cleanly at the end of a session ("Eject"), so a disk that only goes between FieldImager devices stays clean.

### Update from the admin screen

Admin mode has a Wi-Fi panel and a "Software update" panel (SDD FR-025, FR-026). Wi-Fi is only on in admin mode on a release build and turns off when you exit. "Check for updates" asks the source clone's `origin` for newer releases (and, on a development build, the newest commit of its branch); "Install" runs `fieldimager-update` and restarts the device.

The repository is public, so the device needs no GitHub login, only an internet connection. A fork kept private needs a read-only token stored once for the clone's owner (`git -C ~/FieldImager config credential.helper store`, then `git -C ~/FieldImager fetch origin` and type it once).

## Try it on a PC

Needs Python 3.11+ and PySide6 (`pip install PySide6-Essentials`, or `python3-pyside6.qtquick` and the `qml6-module-*` packages from apt). Nothing needs root.

```bash
scripts/dev-run.sh                                   # happy path scenario
scripts/dev-run.sh sim/scenarios/untrusted.toml      # or any scenario in sim/scenarios
SIZE=1920x1200 scripts/dev-run.sh                    # the device's native resolution
```

Tap the amber **SIMULATION** band under the top bar to plug and unplug simulated media, inject a protection violation or change the temperature. The admin PIN of each scenario is in its file (default `1234`); open the admin login with the **Admin** button on the system check screen, from the "ports not calibrated" screen, or with a 3 s press on the logo. Session logs go to `~/.local/state/fieldimager-sim/sessions`.

To look at every screen without clicking through, render them offscreen from real simulation snapshots:

```bash
PYTHONPATH=src python3 -m fieldimager.tools.ui_preview --out build/ui-preview   # add --scale 1.5 for 1920x1200
```

## Development

Python 3.11 or newer. The device installs nothing from PyPI; the development tools below are for a PC and CI only.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"      # includes PySide6-Essentials for the UI tests
ruff check . && ruff format --check .
pytest --cov=fieldimager --traceability docs/traceability.md
```

Every test declares the SDD requirements it covers with `@pytest.mark.req("FR-023")`; unknown IDs fail the run, and [`docs/traceability.md`](docs/traceability.md) is regenerated by the command above (CI checks that it is up to date).

### Verifying an audit log

`fieldimager-verify-log` checks a session's `audit_log.jsonl` on any machine with Python 3.11+, without installing FieldImager:

```bash
PYTHONPATH=src python3 -m fieldimager.tools.verify_log /path/to/FI_.../audit_log.jsonl
PYTHONPATH=src python3 -m fieldimager.tools.verify_log audit_log.jsonl --expect-final "c1d7 9f2c 0a1b 3e44"
```

It reads `audit_log.sha256` next to the log when present. Exit codes: `0` verified, `1` invalid (modified), `2` usage error, `3` incomplete (chain intact but the end is not anchored). See SDD §15 and FR-023.

## Language

Everything in this repository (code, comments, docs, commit messages) is written in English. The UI defaults to English, with an optional pt-BR translation.
