<div align="center">

# FieldImager

### A do-it-yourself forensic acquisition imager for the Raspberry Pi 5

**Two USB ports, two rules: the SOURCE is always read-only, and only a TARGET that earns it gets write access.**

[![CI](https://github.com/devzeroo/FieldImager/actions/workflows/ci.yml/badge.svg)](https://github.com/devzeroo/FieldImager/actions/workflows/ci.yml)
[![Status](https://img.shields.io/badge/status-experimental-F59E0B?style=flat-square)](#read-this-first)
[![Home lab](https://img.shields.io/badge/home%20lab-DIY-8B5CF6?style=flat-square)](#read-this-first)
[![Version](https://img.shields.io/badge/version-1.0.0-0891B2?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Raspberry%20Pi%205-16%20GB-C51A4A?style=flat-square&logo=raspberrypi&logoColor=white)](#hardware)
[![OS](https://img.shields.io/badge/Raspberry%20Pi%20OS-trixie%20arm64-A22846?style=flat-square)](#install-on-the-raspberry-pi-5)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![UI](https://img.shields.io/badge/UI-PySide6%20%2F%20QML-41CD52?style=flat-square&logo=qt&logoColor=white)](src/fieldimager/ui)

**[Watch it](#see-it-in-action)** · **[Hardware](#hardware)** · **[How it works](#how-it-works)** · **[Install](#install-on-the-raspberry-pi-5)** · **[Try it on a PC](#try-it-on-a-pc-no-pi-needed)** · **[Design document](docs/SDD.md)** · **[FAQ](#faq)**

<br>

<img src="docs/media/fieldimager-loop.gif" alt="FieldImager running on the Raspberry Pi 5 touch display: source protected, target authorized, image hashed while it is read, verified at the end" width="800">

</div>

<!--
  Narrated film (86 s). GitHub only plays a video inline when it is uploaded through the web editor:
  edit this file on github.com, drag docs/media/fieldimager-film-web.mp4 (kept outside the repo) into
  the editor, and replace this comment with the https://github.com/user-attachments/assets/... line it inserts.
-->

---

## Read this first

> [!CAUTION]
> **FieldImager is a Home Lab project: a Do It Yourself (DIY) forensic acquisition imager, built in hours as a test of AI-assisted engineering, for learning and experimentation.**
>
> - It is **experimental** and **not forensic-grade**. It has not been validated, certified or tested by any laboratory or standards body.
> - It is **not a hardware write blocker**. Protection of the source media is done in software, by the Linux kernel and operating system controls, plus continuous auditing.
> - **Do not use it in production, in real cases, or on evidence whose integrity matters.** Use a certified write blocker and validated tools for that.
> - It is provided as is, without any warranty. You are responsible for anything you plug into it.

The same notice appears on the boot screen and in the footer of every session report:

> *Experimental software-based acquisition appliance. Source protection is implemented by operating-system controls and continuous auditing. This device is not a certified hardware write blocker.*

---

## What is FieldImager?

FieldImager turns a **Raspberry Pi 5** and a **10.1" touch display** into a small, self-contained disk imaging appliance. It boots straight into a full-screen touch interface (no desktop, no keyboard), walks the operator through one acquisition at a time, and refuses to continue whenever something is not right.

It started as a home lab question: *how far can you get with a Raspberry Pi, the Linux block layer and a strict, auditable design?* The answer is this repository: a fail-closed state machine running as a small root daemon, an unprivileged touch UI, a signed software baseline checked at every boot, and a tamper-evident audit log for every session. The whole thing is written against a [Software Design Document](docs/SDD.md), and every requirement in it is traced to the tests that cover it.

It is also an **AI capability test**. FieldImager began as a simple test case, built in a matter of hours, to see whether an AI coding assistant could take a written spec all the way to a viable forensic acquisition tool running on real hardware. That origin is one more reason to treat it as an experiment and not as a validated tool.

| | |
|---|---|
| 🔒 **SOURCE is always read-only** | Every USB disk starts read-only in the kernel (`udev` + `blockdev --setro`), automount and RAID/LVM assembly are removed, the `sg` module is blocked, and the SOURCE is never mounted. Its RO flags, mounts and holders are re-checked every 2 s during acquisition. |
| 🎯 **TARGET earns write access** | Only media on the **calibrated physical TARGET port**, different from the SOURCE, with exactly one **exFAT or ext4** volume labeled **`TargetMedia`**, cleanly unmounted and with enough free space, gets `setrw` and a `rw,noexec` mount. Anything else stays read-only, with the reason on screen. |
| 💽 **RAW and E01 images** | RAW (`.dd`) through an in-house reader, or E01 (EnCase 6, segmented, compressed) through `ewfacquirestream`. |
| #️⃣ **Hashed while reading, verified after** | SHA-256 always (MD5 optional) is computed as the source is read. At the end the image is read back (RAW) or checked with `ewfverify` (E01) and compared with that hash. Unreadable sectors are retried sector by sector and listed. |
| 🧾 **Tamper-evident audit log** | Every event goes to a SHA-256 **hash-chained JSONL log**. The final hash is anchored in a `sha256sum`-compatible file, printed in the PDF report and shown on screen for note-taking. A standalone verifier detects any changed, removed, reordered or truncated line. |
| 🛡️ **Signed software baseline** | An Ed25519-signed SHA-256 manifest of the release, plus a device seal over the configuration and calibration, is verified **before** the daemon starts and again before critical operations. A mismatch locks the device in `UNTRUSTED`. |
| 📄 **Session package** | Each session leaves the image, the audit log and its anchor, a PDF report, `session_metadata.json`, `hashes.txt` and a copy of the software baseline on the TARGET, plus an internal copy on the Pi. |
| 👆 **Appliance-first touch UI** | PySide6 / Qt Quick in the `cage` kiosk compositor, designed for 1920×1200 and gloves-on targets: press-and-hold to start or abort, on-screen keyboard, the SOURCE and TARGET always visible at the bottom. |
| 🧑‍🔧 **Admin mode behind a PIN** | Port calibration, Wi-Fi (only in admin mode), on-screen software updates, date, time and time zone. Every admin action is logged. |
| 🧪 **Runs on a PC too** | A simulation backend drives the same daemon, state machine and UI on any Linux PC, so you can try the full flow without a Pi. |

---

## See it in action

These screenshots were captured on the real device during the first hardware run (29 November 2026), on the native 1920×1200 display. The source was a 4 GB USB stick, the target a 250 GB NVMe SSD in a USB enclosure, formatted as exFAT and labeled `TargetMedia`.

<table>
  <tr>
    <td width="33%"><a href="docs/media/screens/01-boot-confirm-clock.png"><img src="docs/media/screens/01-boot-confirm-clock.png" alt="Confirm date and time"></a></td>
    <td width="33%"><a href="docs/media/screens/02-not-ready-blocking-checks.png"><img src="docs/media/screens/02-not-ready-blocking-checks.png" alt="System not ready"></a></td>
    <td width="33%"><a href="docs/media/screens/09-system-ready-waiting-source.png"><img src="docs/media/screens/09-system-ready-waiting-source.png" alt="System ready"></a></td>
  </tr>
  <tr>
    <td><b>1. Confirm the clock.</b> The Pi has no RTC battery, so every session starts by confirming date, time and time zone.</td>
    <td><b>2. Pre-check.</b> Sixteen checks (software, USB protection, ports, power, temperature, clock, Wi-Fi). Any blocking failure stops here.</td>
    <td><b>3. System ready.</b> Software verified and protection armed. Plug the source.</td>
  </tr>
  <tr>
    <td><a href="docs/media/screens/10-source-protected.png"><img src="docs/media/screens/10-source-protected.png" alt="Source protected"></a></td>
    <td><a href="docs/media/screens/11-target-authorized.png"><img src="docs/media/screens/11-target-authorized.png" alt="Target authorized"></a></td>
    <td><a href="docs/media/screens/15-options-filled.png"><img src="docs/media/screens/15-options-filled.png" alt="Acquisition options"></a></td>
  </tr>
  <tr>
    <td><b>4. Source protected.</b> Read-only on the disk and on every partition, not mounted, no holders, identity recorded.</td>
    <td><b>5. Target authorized.</b> Right port, different device, <code>TargetMedia</code> label, exFAT, enough space: writing is enabled.</td>
    <td><b>6. Options.</b> RAW or E01, compression, MD5, case, evidence and operator. The file name is generated.</td>
  </tr>
  <tr>
    <td><a href="docs/media/screens/16-review-ready-to-acquire.png"><img src="docs/media/screens/16-review-ready-to-acquire.png" alt="Ready to acquire"></a></td>
    <td><a href="docs/media/screens/18-acquisition-reading-midway.png"><img src="docs/media/screens/18-acquisition-reading-midway.png" alt="Acquisition in progress"></a></td>
    <td><a href="docs/media/screens/20-verification-in-progress.png"><img src="docs/media/screens/20-verification-in-progress.png" alt="Verification"></a></td>
  </tr>
  <tr>
    <td><b>7. Review.</b> Source, target and options on one screen. Hold the button for 1.5 s to start.</td>
    <td><b>8. Reading.</b> Progress, speed, unreadable sectors, live protection checks and the latest audit events.</td>
    <td><b>9. Verifying.</b> The image on the target is checked against the hash computed while reading.</td>
  </tr>
  <tr>
    <td><a href="docs/media/screens/21-complete-image-verified.png"><img src="docs/media/screens/21-complete-image-verified.png" alt="Image written and verified"></a></td>
    <td><a href="docs/media/screens/22-target-ejected.png"><img src="docs/media/screens/22-target-ejected.png" alt="Target ejected"></a></td>
    <td><a href="docs/media/screens/04-admin-mode-wifi-off.png"><img src="docs/media/screens/04-admin-mode-wifi-off.png" alt="Administrator mode"></a></td>
  </tr>
  <tr>
    <td><b>10. Done.</b> SHA-256 and MD5 of the image, plus the final hash of the audit log in groups of four for your notes.</td>
    <td><b>11. Ejected.</b> The target is synced, unmounted and set back to read-only. Start a new session.</td>
    <td><b>Admin mode.</b> Port calibration, Wi-Fi and software update, behind the admin PIN.</td>
  </tr>
</table>

<details>
<summary><b>More screens</b> (PIN pad, Wi-Fi, on-screen keyboard, start and end of reading)</summary>
<br>

| | |
|---|---|
| <img src="docs/media/screens/03-admin-pin-entry.png" alt="Admin PIN entry"> | <img src="docs/media/screens/05-admin-mode-wifi-networks-sim.png" alt="Wi-Fi networks in admin mode (simulation)"> |
| Admin PIN pad (digits are masked; wrong PINs count toward a lockout) | Wi-Fi exists only in admin mode, for updates (simulation render, so no real network names are shown) |
| <img src="docs/media/screens/12-options-default.png" alt="Default options"> | <img src="docs/media/screens/13-options-keyboard-letters.png" alt="On-screen keyboard"> |
| Default options: E01, fast compression, SHA-256 always on | Qt Virtual Keyboard for case, evidence and operator fields |
| <img src="docs/media/screens/17-acquisition-started.png" alt="Acquisition started"> | <img src="docs/media/screens/19-reading-complete-100.png" alt="Reading complete"> |
| Acquisition starting; the audit chain is already counting events | Reading complete, verification next |

</details>

---

## Hardware

FieldImager is built around a Raspberry Pi 5 that lives **inside the back case of a 10.1" touch display**, so the whole imager is one flat unit: the screen on the front, the Pi and its fan behind it, and the two blue USB 3 ports reachable from the side.

| Part | Reference build | Notes |
|---|---|---|
| Single-board computer | **Raspberry Pi 5, 16 GB** | 4 and 8 GB should work; 16 GB is what the project is tested on. |
| Display and enclosure | **RTK CX101, 10.1" IPS, 1920×1200**, HDMI, USB capacitive touch (`0416:c168`) | Its back case is a Raspberry Pi enclosure with mounting points and fan grilles. The UI is laid out at 1280×800 and scaled 1.5×. The touch controller uses one of the Pi's USB 2 ports. |
| Cooling | Fan in the display's back case, **powered by the display** (turned on in the monitor's menu) | Long acquisitions throttle the Pi 5 without active cooling. Because the fan is not on the Pi's fan header, the Pi cannot read its speed, so the "no fan" warning above 50 °C is expected on this build. |
| System storage | **microSD, 64 GB** | A high-endurance A2 card is recommended. NVMe through an M.2 HAT is a possible future option. |
| Operating system | **Raspberry Pi OS 64-bit (Debian 13 "trixie")**, desktop image | The installer converts it to a kiosk (`cage` on `tty1`, no `lightdm`). The Lite image also works. |
| Power | Official **27 W USB-C** supply (5.1 V / 5 A) recommended | With a smaller supply the firmware limits all USB ports to 600 mA in total. The pre-check warns when no 5 A supply is detected. |
| Real-time clock | Pi 5 built-in RTC; **no battery** on the reference unit | Without a battery the time is lost on power-off, which is why every session starts by confirming the clock. |
| Evidence ports | The Pi's **two USB 3 ports** (blue) | They sit on different xHCI controllers, so SOURCE and TARGET each get full bandwidth. The TARGET port is marked with a color sticker. USB 2 ports and hubs are ignored. |

```text
            front                                       back (Pi 5 inside the case)
 ┌──────────────────────────────┐          ┌──────────────────────────────┐
 │                              │          │   ┌──────────────────────┐   │
 │     FieldImager touch UI     │          │   │  fan    Pi 5    fan  │   │
 │       1920 × 1200 IPS        │          │   │  ▒▒     16 GB   ▒▒   │   │
 │                              │          │   └──────────────────────┘   │
 │  SOURCE ▸ read-only          │          │  USB 3 ● SOURCE              │
 │  TARGET ▸ read/write         │          │  USB 3 ● TARGET  (colored)   │
 └──────────────────────────────┘          └──────────────────────────────┘
```

> [!NOTE]
> Photos of the assembled unit will be added here. The roles of the two USB 3 ports are decided by **calibration**, not by their position, so the screen always names them by role.

---

## How it works

### Architecture

The touch UI runs as an unprivileged user and only shows state and sends commands over a Unix socket. Everything that touches devices lives in one small root daemon, `fieldimagerd`, which owns the session state machine. An integrity service runs before it on every boot.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/diagrams/fieldimager-architecture-dark.svg">
  <img src="docs/media/diagrams/fieldimager-architecture-light.svg" width="100%" alt="FieldImager architecture: touch UI over a Unix socket to the root daemon (controller, policy, hardware backend, device manager, SOURCE guard, imaging pipeline, RAW/E01 sinks, TARGET control, report and export), the integrity service, the audit log, the udev RO rule, and the SOURCE and TARGET media">
</picture>

| Module | Responsibility |
|---|---|
| [`core`](src/fieldimager/core) | Types, configuration, errors, clock, the UI ↔ daemon protocol, states |
| [`daemon`](src/fieldimager/daemon) | `fieldimagerd`: socket server, session controller, state machine, policy, pre-check |
| [`devices`](src/fieldimager/devices) | sysfs and udev enumeration, port topology, identity, calibration |
| [`protection`](src/fieldimager/protection) | Applying and checking RO, mounts, holders, TARGET write enablement |
| [`imaging`](src/fieldimager/imaging) | Reader, hashing, `RawSink`, `E01Sink` (`ewfacquirestream`), verification |
| [`audit`](src/fieldimager/audit) | Hash-chained log, event catalog, chain verification |
| [`report`](src/fieldimager/report) | PDF report (a small built-in writer, no Qt), metadata, `hashes.txt` |
| [`integrity`](src/fieldimager/integrity) | Release manifest, Ed25519 signature, device seal, pre-start service |
| [`health`](src/fieldimager/health) | Power, throttling, temperature, RTC |
| [`sim`](src/fieldimager/sim) | Simulated devices, power and clock for development |
| [`ui`](src/fieldimager/ui) | PySide6 app and QML screens; never imports `devices`, `protection` or `imaging` (enforced in CI) |
| [`tools`](src/fieldimager/tools) | `fieldimager-admin`, `fieldimager-verify-log`, release signing, deploy, UI preview |

### A session, step by step

State lives only in the daemon: if the UI restarts, it reconnects and shows the current state. Every transition is written to the audit log with its reason, and no step is enabled until the previous one passes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/diagrams/fieldimager-session-dark.svg">
  <img src="docs/media/diagrams/fieldimager-session-light.svg" width="100%" alt="Session lifecycle: Boot, Pre-check, Media checks, Acquiring, Verifying, Completed; exits to Untrusted, Admin mode, Fault, Rejected, Compromised and Stopped">
</picture>

This view is simplified. The full machine has 22 states (`WAIT_SOURCE`, `VALIDATE_TARGET`, `READY_TO_ACQUIRE`, `FINALIZING`, `EJECTED`…) and a complete transition table in [SDD §8](docs/SDD.md#8-session-state-machine).

### How a TARGET earns write access

The TARGET is validated **while its disk is still read-only**, in a fixed order, and every step is written to the log. Only when all of them pass does the daemon make that one partition writable and mount it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/diagrams/fieldimager-target-gate-dark.svg">
  <img src="docs/media/diagrams/fieldimager-target-gate-light.svg" width="100%" alt="TARGET write gate: right port, TargetMedia label, exFAT or ext4 and clean, enough space, then setrw and mount; any failure rejects the target and keeps it read-only; a dirty volume can be repaired">
</picture>

1. On the calibrated TARGET port, and a different device from the SOURCE.
2. Exactly one partition labeled `TargetMedia`, read with `blkid -p` without mounting (exFAT labels hold at most 11 characters, hence the name).
3. exFAT or ext4, and **clean**. A volume pulled out of a PC without "Eject" keeps a dirty flag; if that is its only problem, FieldImager offers **Repair file system** (`fsck.exfat` / `e2fsck`, never a format), then validates it again from the start.
4. Software integrity re-verified, then free space measured through a **read-only probe mount**: it must hold the whole source plus a margin.
5. `blockdev --setrw` on that disk and partition only, mount `rw,nosuid,nodev,noexec,noatime`, create the session folder and test a write. Any failure puts both back to RO.

### Layers of SOURCE protection

| Layer | What it does |
|---|---|
| Kernel RO by default | A `udev` rule marks **every** USB block device read-only the moment it appears (`blockdev --setro`), before anything else can open it for writing. |
| No automount | `udisks2` and the `gvfs` volume monitors are removed or masked; no `.mount`/`.automount` units for USB. |
| No assembly or probing | Packages such as `mdadm`, `lvm2`, `multipath-tools`, `smartmontools` and `udisks2` are removed or masked; the SCSI generic `sg` module is blocked in `modprobe.d`. |
| Identity by physical port | SOURCE and TARGET are the calibrated USB topology (`ID_PATH` + sysfs path, both USB 2 and USB 3 paths of each connector), never `/dev/sdX`. |
| Never mounted | The SOURCE is read with `O_RDONLY` from the block device and is never mounted. |
| Continuous checks | RO flags of the disk and every partition, mounts in every mount namespace, holders (`dm`, `md`, loop) and identity are re-checked every 2 s during acquisition (5 s when idle). |
| Fail-closed on violation | Any violation stops the acquisition, unmounts the TARGET, marks the partial image `.INCOMPLETE` and records `PROTECTION_FAULT` or `SESSION_COMPROMISED`. There is no "continue". |

### Software integrity at boot

```text
fieldimager-integrity.service (runs first)
  1. verify release/manifest.sig with the Ed25519 public key
  2. hash every file of the release and check its mode and owner
  3. check the device seal (configuration, calibration, admin PIN hash, pinned tool binaries)
  4. write the result: TRUSTED | DEV | UNTRUSTED
fieldimagerd (requires the integrity service)
  → redoes the checks in memory: PRECHECK, or UNTRUSTED (acquisition blocked until reinstall)
fieldimager-ui
```

The private release key never lives on the device. A **development build** (`install.sh --dev`) has no signature: it is marked `DEV` with a "Dev build" badge in the top bar and `"build":"DEV"` on every report page, and still detects changes against a local manifest written at installation.

### Tamper-evident audit log

```text
genesis   = SHA256("FieldImager/audit/v1/" + session)
hash(e_n) = SHA256( hex(prev_n) + canonical_json(e_n without "hash") )
```

One JSON event per line, from a fixed catalog of about 70 event types (`SOURCE_STATE_CHECK`, `TARGET_RW_GRANTED`, `ACQ_CHECKPOINT`, `VERIFY_RESULT`, `CLOCK_SET`…). Critical events and state changes are written with an immediate `fsync`. The final hash is anchored in `audit_log.sha256`, printed in the report and shown on the last screen. If the log cannot be written, the session stops: no acquisition without an audit trail.

### What ends up on the TARGET

```text
FI_20261129-150237_01M8M6/
├── 2026-0002_002_20261129-150157.E01   # or .E02 …, or <name>.dd for RAW
├── audit_log.jsonl                      # hash-chained events of the session
├── audit_log.sha256                     # anchor; works with `sha256sum -c`
├── session_metadata.json                # everything in the report, structured
├── session_report.pdf                   # identification, source, target, hashes, health, audit
├── hashes.txt                           # sha256sum / md5sum format
└── software_baseline/
    ├── manifest.json
    └── manifest.sig
```

---

## Install on the Raspberry Pi 5

> [!WARNING]
> The installer **changes the operating system**: it removes or masks automount, RAID/LVM and other packages, disables the desktop and boots into the kiosk, and (on a release build) turns SSH off. Use a dedicated Pi and microSD card, not one you also use for something else.

**You need:** a Raspberry Pi 5 with Raspberry Pi OS 64-bit (trixie), desktop or Lite, an admin user, and network access during installation.

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/devzeroo/FieldImager.git
cd FieldImager
sudo ./scripts/install.sh --dev      # later, with a signed release: git checkout v1.0.0 && sudo ./scripts/install.sh
sudo reboot
```

Without a signed release tag the device can only be installed as a **development build** (`--dev`); [docs/RELEASING.md](docs/RELEASING.md) explains how a release is signed and installed. The installer is idempotent and stops at the first error with a clear message. It:

1. checks the hardware (Raspberry Pi 5) and the OS (trixie, arm64);
2. installs the dependencies from [`system/packages.txt`](system/packages.txt) with `apt` (nothing comes from PyPI on the device);
3. verifies the release signature (skipped with `--dev`);
4. removes or masks the packages in [`system/forbidden-packages.txt`](system/forbidden-packages.txt);
5. creates the unprivileged `fieldimager` user;
6. copies the release to `/opt/fieldimager` and installs the udev rule, systemd units, `modprobe.d`, `tmpfiles.d`, PAM file and wrappers;
7. converts the desktop image to a kiosk (no `lightdm`, `multi-user.target`, `sg` unloaded);
8. enables `fieldimager-integrity`, `fieldimagerd` and `fieldimager-ui`;
9. asks for the **admin PIN** twice, writes the device seal and runs the integrity check once;
10. disables SSH, unless `--keep-ssh` (implied by `--dev`; `--keep-ssh` is remembered for later updates until `--no-ssh`).

### First boot: calibrate the ports

On first boot, after the PIN, the calibration wizard opens. Plug one USB stick into the port you want as **SOURCE** and tap **Capture SOURCE**, then do the same for **TARGET**. Use the two blue USB 3 ports with nothing else plugged in except the touch controller. Mark the TARGET port with a color so you never mix them up.

### Prepare TARGET media

- Format it as **exFAT** or **ext4** with the label **`TargetMedia`** (exact case; exFAT allows 11 characters at most).
  - Linux: `sudo mkfs.exfat -L TargetMedia /dev/sdX1` or `sudo mkfs.ext4 -L TargetMedia /dev/sdX1`
  - Windows: the "Volume label" field of Format, with exFAT.
- **Always eject it safely** from the computer that prepared it. A volume pulled out while mounted keeps a "dirty" flag and is rejected as "not cleanly unmounted". Tap **Repair file system** on the device, or clear it on a PC: `chkdsk X: /f` on Windows, `sudo fsck.exfat -y /dev/sdX1` or `sudo e2fsck -p /dev/sdX1` on Linux.
- FieldImager ejects the TARGET cleanly at the end of every session, so a disk that only moves between FieldImager devices stays clean.

### Run an acquisition

1. Confirm the date and time, and wait for **System ready**.
2. Plug the **source** into the SOURCE port. Check that it shows as protected.
3. Plug the **target** into the TARGET port. Check that it shows as authorized.
4. Choose RAW or E01, fill in case, evidence and operator, then **Review**.
5. **Hold Start** for 1.5 s. Leave it alone until it reads and verifies.
6. Write down the first characters of the audit hash shown on screen, then tap **Eject target**.

### Check the results on another computer

```bash
cd FI_20261129-150237_01M8M6
sha256sum -c hashes.txt                         # RAW images
ewfverify -d sha256 *.E01                       # E01 images (ewf-tools)
sha256sum -c audit_log.sha256                   # the log file matches its anchor

# Full chain check, no installation needed (Python 3.11+, from a clone of this repo):
PYTHONPATH=src python3 -m fieldimager.tools.verify_log /path/to/audit_log.jsonl
PYTHONPATH=src python3 -m fieldimager.tools.verify_log audit_log.jsonl --expect-final "0245 28b1 b3fc 3a8f"
```

`verify_log` exit codes: `0` verified, `1` invalid (modified, removed, reordered or truncated), `2` usage error, `3` incomplete (chain intact but the end is not anchored).

---

## Administration

**Admin mode** opens from the **Admin** button on the system check screen (or a 3 s press on the logo) and asks for the PIN. From there:

- **Port calibration**: redo the SOURCE and TARGET capture.
- **Wi-Fi**: turn the radio on, scan, connect. Acquisition is offline: on a release build the radio is off outside admin mode, turns off when you exit, and the pre-check blocks if it is on. Passwords never reach the log.
- **Software update**: "Check for updates" asks the source clone's `origin` for newer release tags (and, on a dev build, the newest commit of its branch). "Install" runs `fieldimager-update` in its own systemd unit and restarts the device. PIN and calibration are kept.
- **Date, time and time zone**: tap the clock in the top bar. Outside admin mode it asks for the PIN; it is refused during a session; every change is recorded as `CLOCK_SET`.

From a shell (SSH stays on with `--dev`):

```bash
sudo fieldimager-admin status                       # integrity, calibration, services
sudo fieldimager-admin set-pin                      # asks twice
sudo fieldimager-admin reset-calibration            # the next boot opens the wizard
sudo fieldimager-admin desktop-mode on|off|status   # back to the desktop for maintenance (blocks acquisition)
sudo fieldimager-update --dev                       # pull the branch of the clone and reinstall
sudo fieldimager-update v1.0.1                      # a signed release tag, once there are releases
sudo ./scripts/uninstall.sh [--purge]               # remove FieldImager (--purge also deletes config and logs)
```

The repository is public, so updates need no GitHub login. A fork kept private needs a read-only token stored once for the clone's owner: `git -C ~/FieldImager config credential.helper store`, then `git -C ~/FieldImager fetch origin` and type it once.

<details>
<summary><b>Troubleshooting</b></summary>

| Symptom | What to do |
|---|---|
| Black screen after the first reboot | Over SSH: `journalctl -b -u fieldimager-ui -u fieldimagerd -u fieldimager-integrity --no-pager \| tail -100`. Recover the desktop with `sudo fieldimager-admin desktop-mode on`. |
| Wi-Fi lost after the first boot into kiosk mode | The password was saved only for the desktop user. Plug a USB keyboard, press Ctrl+Alt+F2, sign in and run `sudo nmcli --ask dev wifi connect "<network>"`. Ctrl+Alt+F1 returns to FieldImager. |
| "System not ready", SOURCE or TARGET: remove the media | Ports must be empty when the pre-check runs. Unplug both and tap **Retry**. |
| TARGET rejected: "not cleanly unmounted" | Tap **Repair file system**, or see [Prepare TARGET media](#prepare-target-media). |
| TARGET rejected: label or file system | Use exFAT or ext4 and the exact label `TargetMedia`, with only one volume carrying it. |
| A disk in a USB enclosure shows as "not checked" or no medium | Some enclosures do not expose the drive until it is detected; try another cable, port or enclosure. Disks behind a USB hub are ignored on purpose. |
| "no fan" warning above 50 °C | Expected when the fan is powered by the display rather than the Pi's fan header. Make sure it is turned on in the monitor's menu. |
| USB 2 note on the source | The source linked at USB 2 speed (common for evidence media). It is only a note; the speed is limited by the media. |

</details>

---

## Try it on a PC (no Pi needed)

The simulation backend runs the real daemon, state machine and UI on any Linux PC. It needs Python 3.11+ and PySide6 (`pip install PySide6-Essentials`, or `python3-pyside6.qtquick` and the `qml6-module-*` packages from apt). Nothing needs root.

```bash
git clone https://github.com/devzeroo/FieldImager.git && cd FieldImager
scripts/dev-run.sh                                   # happy path scenario
scripts/dev-run.sh sim/scenarios/untrusted.toml      # or any scenario in sim/scenarios
SIZE=1920x1200 scripts/dev-run.sh                    # the device's native resolution
```

Tap the amber **SIMULATION** band under the top bar to plug and unplug simulated media, inject a protection violation or change the temperature. The admin PIN of each scenario is in its file (default `1234`). Session logs go to `~/.local/state/fieldimager-sim/sessions`.

| Scenario | What it shows |
|---|---|
| [`happy_path`](sim/scenarios/happy_path.toml) | A full acquisition from boot to eject |
| [`auto_demo`](sim/scenarios/auto_demo.toml) | The same flow, driven automatically |
| [`untrusted`](sim/scenarios/untrusted.toml) | A software baseline that fails verification |
| [`not_calibrated`](sim/scenarios/not_calibrated.toml) | A new device with no port calibration |
| [`topology_mismatch`](sim/scenarios/topology_mismatch.toml) | Calibrated ports not found at boot |
| [`weak_power`](sim/scenarios/weak_power.toml) | Undervoltage and power warnings |

To look at every screen without clicking through, render them offscreen from real simulation snapshots:

```bash
PYTHONPATH=src python3 -m fieldimager.tools.ui_preview --out build/ui-preview   # add --scale 1.5 for 1920x1200
```

---

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"      # development and CI only; the device installs nothing from PyPI
ruff check . && ruff format --check .
pytest --cov=fieldimager --traceability docs/traceability.md
```

- **Spec first.** No feature is implemented before it is described in the [SDD](docs/SDD.md). Requirements have stable IDs (`FR-`, `SR-`, `NFR-`, `CHK-`, `EV-`).
- **Traceability.** Every test declares what it covers with `@pytest.mark.req("FR-023")`; unknown IDs fail the run, and [`docs/traceability.md`](docs/traceability.md) is regenerated and checked in CI.
- **Real kernel tests.** CI runs the protection and acquisition paths as root against loop devices: RO enforcement, violations, TARGET mount and eject, RAW and E01 with verification, a full session package.
- **Coverage.** At least 85% overall and in `audit`, `integrity`, `protection` and `devices`.
- **Test levels.** [`tests/unit`](tests/unit), [`tests/sim`](tests/sim) (full flow), [`tests/ui`](tests/ui) (headless QML), [`tests/integration`](tests/integration) (loop devices, root) and the manual [`tests/hardware`](tests/hardware/README.md) script for the Pi.

<details>
<summary><b>Repository layout</b></summary>

```text
FieldImager/
├── docs/
│   ├── SDD.md                 # Software Design Document (the spec)
│   ├── traceability.md        # generated: requirement → tests
│   ├── diagrams/              # archify sources of the README diagrams
│   ├── media/                 # screenshots, diagrams, demo loop
│   ├── review/                # spec reviews
│   ├── history/               # the original "Portable Imager" v0.1.5 spec
│   └── ui/mockups.html        # visual reference of every screen
├── src/fieldimager/           # core, daemon, devices, protection, imaging, audit,
│                              # report, integrity, health, sim, tools, ui (QML)
├── system/                    # udev rule, systemd units, modprobe.d, PAM, packages lists
├── scripts/                   # install.sh, update.sh, uninstall.sh, dev-run.sh
├── sim/scenarios/             # simulation scenarios
├── keys/                      # the release PUBLIC key only
└── tests/                     # unit, sim, ui, integration, hardware
```

</details>

The diagrams in this README were made with [archify](https://github.com/tt-a1i/archify). Their sources are in [`docs/diagrams`](docs/diagrams).

---

## Threat model and limitations

<table>
<tr><th width="50%">FieldImager is designed to protect against</th><th>It does <b>not</b> protect against</th></tr>
<tr><td>

- Accidental writes to the SOURCE by the OS: automount, RAID/LVM assembly, `fsck`, journal replay
- SOURCE and TARGET swapped by operator error
- Writing to the wrong media on the TARGET port
- Accidental or non-root changes to the installed software
- Changed, removed, reordered or truncated log events

</td><td>

- An attacker with root on the device (they can change the verifier, the key and the kernel)
- Commands sent to the drive by USB bridge firmware, or through `SG_IO` by another root process
- The source device's own behavior (wear leveling, SSD TRIM, firmware)
- Hidden areas (HPA/DCO) behind USB-SATA bridges
- A forged `TargetMedia` label (it prevents mistakes, it is not a cryptographic identity)

</td></tr>
</table>

There is no electrical isolation like a hardware blocker, and an intact log shows what the system observed, not that writing was physically impossible. See [SDD §4](docs/SDD.md#4-threat-model-and-limitations).

---

## Status and roadmap

| Milestone | Content | Status |
|---|---|---|
| M0 · Foundation | Repo layout, CI, core, event catalog, audit engine, log verifier | ✅ Done |
| M1 · Simulation + UI | Simulated backend, daemon and state machine, socket protocol, every QML screen | ✅ Done |
| M2 · Devices and protection | Device manager, RO policy, udev rule, hardening, loop-device tests | ✅ Done |
| M3 · Acquisition | Reader, hashing, RAW and E01, verification, unreadable sectors, PDF report | ✅ Done |
| M4 · Integrity and installation | Manifest, signature, seal, integrity service, installer, kiosk, updates | ✅ Done |
| M5 · Hardware | Calibration, health monitor, manual tests, UI tuning and performance on the real Pi | 🚧 In progress |
| v1.0.0 | First signed release tag | ⏳ After M5 |

Already running on the reference Pi: installation, calibration, SOURCE protection, an E01 acquisition verified end to end, Wi-Fi and updates from the admin screen, Repair for a dirty TARGET.

Later (outside v1.0): pause and resume, signing the log and report with a device key, segmented RAW, Raspberry Pi 5 secure boot and a read-only root file system, a pt-BR translation of the UI.

---

## FAQ

<details>
<summary><b>Can I use FieldImager for a real case?</b></summary>

No. It is a home lab, do-it-yourself project. It is not validated, not certified and not a hardware write blocker. Use certified equipment and validated tools for real evidence.
</details>

<details>
<summary><b>Why a label and a port, and not just one of them?</b></summary>

Two independent barriers. The port (calibrated by its physical USB path) stops a mix-up of the two ports; the `TargetMedia` label stops writing to a disk that was not prepared as a target. Neither one authorizes writing on its own, and the label is ignored on the SOURCE port.
</details>

<details>
<summary><b>Why <code>TargetMedia</code>?</b></summary>

exFAT volume labels hold at most 11 characters, and the label must fit every allowed file system. The original spec's `DestinoForenseRW` (16 characters) could never exist on exFAT.
</details>

<details>
<summary><b>Will FieldImager format or fix my disks?</b></summary>

It never formats or labels any media. The only thing it repairs is the dirty flag of a `TargetMedia` volume, on the TARGET port, when that is its only problem, and only after you confirm with a second tap.
</details>

<details>
<summary><b>How fast is it?</b></summary>

The design targets are at least 150 MB/s for RAW and 60 MB/s for E01 (fast compression) between two USB 3 SSDs. They have not been measured yet; that is part of M5. In the first hardware run, a USB 2 stick was read at its own speed, about 8 to 24 MB/s.
</details>

<details>
<summary><b>Do I need the same display?</b></summary>

No. Any display works at 1280×800 or more; the UI scales by 1.0 or 1.5. The RTK CX101 is simply the reference build, chosen because its back case holds the Pi.
</details>

<details>
<summary><b>Why Python, and why no pip on the device?</b></summary>

Every runtime dependency comes from Debian packages, so versions are tracked by `dpkg`, the device works offline after installation, and the integrity check can pin the exact tool binaries in the device seal.
</details>

---

## Documentation

| Document | What is in it |
|---|---|
| [Software Design Document](docs/SDD.md) | The complete spec: requirements, state machine, protection, imaging, auditing, integrity, tests |
| [Traceability matrix](docs/traceability.md) | Every requirement and the tests that cover it (generated) |
| [Hardware test script](tests/hardware/README.md) | The manual M5 checklist for the real Pi |
| [Releasing a signed build](docs/RELEASING.md) | Release key, signing a version, installing it, and what changes on a release build |
| [Reference screens](docs/ui/mockups.html) | Mockups of every screen |
| [Review of spec v0.1.5](docs/review/2026-11-29-review-sdd-v0.1.5.md) | The review that produced v1.0 |
| [Original "Portable Imager" spec v0.1.5](docs/history/Portable_Imager_SDD_v0.1.5.md) | Archived as received, in Portuguese |

---

## Contributing

Issues and pull requests are welcome. Changes to behavior start with the spec: open a PR that edits [`docs/SDD.md`](docs/SDD.md) (and its revision history) together with the code and the tests that cover it. Everything in this repository (code, comments, docs, commit messages) is written in **English**.

## License

A license has not been chosen yet (it is an open question in [SDD §24](docs/SDD.md#24-open-questions)). Until one is added, the code is published for reading and learning, and all rights are reserved by the author.

## Acknowledgements

FieldImager stands on [Raspberry Pi OS](https://www.raspberrypi.com/software/), [libewf / ewf-tools](https://github.com/libyal/libewf), [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/), [cage](https://github.com/cage-kiosk/cage) and the Python `cryptography` package. README diagrams by [archify](https://github.com/tt-a1i/archify).

<div align="center">
<br>
<sub>A home lab project · experimental · not forensic-grade · built to learn</sub>
</div>
