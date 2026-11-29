# FieldImager — Software Design Document (SDD)

> **Version:** 1.0.0-draft.8
> **Status:** draft for review (supersedes "Portable Imager" v0.1.5)
> **Approach:** Spec-Driven Development
> **Target platform:** Raspberry Pi 5 (16 GB) + Raspberry Pi OS 64-bit (Debian 13 "trixie", the desktop image already installed, run in kiosk mode) + RTK CX101 10.1" 1920×1200 touch display in landscape (HDMI)
> **Intended use:** experimental, academic, educational and technical, **not for court-grade forensics**
> **Repository:** https://github.com/devzeroo/FieldImager
> **Review that produced this version:** [`docs/review/2026-11-29-review-sdd-v0.1.5.md`](review/2026-11-29-review-sdd-v0.1.5.md)
> **Project language:** everything in this repository (UI, docs, code, commits) is written in English.

---

## 0. How to read this document

- **"Must"** marks a mandatory v1.0 requirement. **"May"** marks an option. **"Future"** marks an item outside v1.0.
- Requirements have stable IDs: `FR-` functional, `SR-` security, `NFR-` non-functional, `CHK-` pre-check item, `EV-` audit event. IDs from v0.1.5 were kept; new IDs get new numbers or a suffix.
- Every requirement has acceptance criteria and at least one test with ID `T-<requirement>-NN` (see §21).
- No feature is implemented before it is described and accepted here. Changes come in a PR that edits this file and the history table (§26).

---

## 1. Product vision

**FieldImager** is a portable digital media acquisition appliance built on a Raspberry Pi 5 and operated through a dedicated full-screen touch interface.

The device has two external USB 3 ports, labeled on the enclosure:

- **SOURCE**: always read-only.
- **TARGET**: receives the image. Writing is enabled only when the media is on the physical port calibrated as TARGET, **and** it has exactly one exFAT or ext4 partition labeled **`TargetMedia`**, **and** it passes every other check.

FieldImager produces **RAW** (`.dd`) and **E01** images (through `ewfacquirestream`), computes **SHA-256** (MD5 optional), verifies the written image, and writes a **hash-chained audit log** and a **session report**. Before any operation it verifies its own **signed software baseline (Ed25519)**.

FieldImager does **not** replace a hardware write blocker and does **not** claim forensic certification.

---

## 2. Design principles

| ID | Principle | Summary |
|---|---|---|
| P-1 | Fail-closed | When in doubt, do not write. Any identification, verification or policy failure ends in RO and a block. |
| P-2 | Identity by physical port | SOURCE/TARGET are defined by the calibrated USB topology (`ID_PATH` + sysfs path), never by `/dev/sdX`. |
| P-3 | RO by default | Every USB storage device starts RO in the kernel. Only the validated TARGET gets RW, individually. |
| P-4 | Label as a second barrier | `TargetMedia` never authorizes on its own. On SOURCE it is ignored. |
| P-5 | No automount, no formatting | The system never mounts the SOURCE and never formats or labels any media. |
| P-6 | Privilege separation | The UI has no privileges. A small, auditable root daemon owns devices, state and acquisition. |
| P-7 | Continuous, anchored auditing | Every relevant event goes to a SHA-256-chained JSONL log whose final hash is anchored in the report and on screen. |
| P-8 | Verifiable software | The release is described by a SHA-256 manifest signed with Ed25519; the private key never lives on the device. |
| P-9 | Appliance-first | Boots straight into the application, touch-only, no desktop. |
| P-10 | Developable off the Pi | The whole flow runs in simulation mode on a regular Linux PC. |

---

## 3. v1.0 scope

### 3.1 In scope

1. Installation through `git clone` + `install.sh` (§20).
2. Kiosk: boot straight into the UI with `cage` (Wayland).
3. Pre-start integrity service and re-verification before critical operations.
4. Daemon `fieldimagerd` (root) + UI `fieldimager-ui` (unprivileged user).
5. Port calibration protected by an admin PIN.
6. Topology validation at boot.
7. System pre-check, including power, temperature, clock and forbidden services.
8. RO policy through udev and continuous SOURCE monitoring.
9. TARGET validation and controlled write enablement.
10. RAW acquisition (in-house reader) and E01 (`ewfacquirestream`).
11. SHA-256 mandatory, MD5 optional, computed while reading.
12. Unreadable sector handling.
13. Post-acquisition verification.
14. Chained JSONL log, written internally and copied to the TARGET.
15. PDF report + JSON metadata + `hashes.txt`.
16. Safe TARGET eject and new session.
17. UI in English (default) with an optional pt-BR translation.
18. Simulation mode and automated test suite.

### 3.2 Out of scope (future)

- Pause/resume of an acquisition (v1.1).
- Signing the log/report with a device key (v1.1).
- Segmented RAW; second SOURCE read enabled by default (v1.1).
- Raspberry Pi 5 secure boot and read-only rootfs (v1.2).
- Updates from the UI.
- Disk-to-disk cloning, single-partition images, multi-pass recovery.
- SATA/NVMe without a USB adapter, mobile device acquisition, content analysis, multi-user, cloud.
- Certification as a write blocker.

---

## 4. Threat model and limitations

### 4.1 What FieldImager protects against

| Threat | Mitigation |
|---|---|
| Accidental writes to the SOURCE by the operating system (automount, RAID/LVM assembly, fsck, journal replay) | Kernel RO through udev, packages removed, services masked, SOURCE never mounted. |
| SOURCE/TARGET swapped by operator error | Identity by calibrated physical port + mandatory TARGET label. |
| Writing to the wrong media on TARGET | `TargetMedia` label + TARGET port + identity distinct from SOURCE. |
| Accidental or non-root modification of software files | Signed SHA-256 baseline + root-owned `0644/0755` files + device seal. |
| Modification, removal or reordering of log events | Hash chain + anchoring of the final hash. |

### 4.2 What FieldImager does **not** protect against

- An attacker with root on the device: they can change the verifier, the public key and the kernel. (Future mitigation: secure boot.)
- Commands sent straight to the USB/SATA controller by bridge firmware, or through `SG_IO` by a root process outside the appliance. The `sg` module is blocked, but root can load it.
- Internal behavior of the source device (wear leveling, internal SSD TRIM, firmware).
- Hidden areas (HPA/DCO) behind USB-SATA bridges.
- A forged `TargetMedia` label: it guards against mistakes, it is not a cryptographic identity.

### 4.3 Known limitations

- Protection is implemented in software and by the operating system.
- There is no electrical isolation equivalent to a hardware blocker.
- Privileged kernel components or drivers could, in theory, bypass user-space controls.
- An intact log shows the events the system observed, not that writing was physically impossible.

### 4.4 Notice shown in the product

> **Experimental software-based acquisition appliance. Source protection is implemented by operating-system controls and continuous auditing. This device is not a certified hardware write blocker.**

The notice appears on the boot screen, in the "About" menu and in the footer of every report. The pt-BR translation is:

> *Appliance experimental de aquisição baseado em controles de software. A proteção da mídia de origem é implementada pelo sistema operacional e por monitoramento contínuo. Este dispositivo não é um bloqueador de escrita de hardware certificado.*

### 4.5 Recorded hardware risks (reference device)

| ID | Risk | Status on 2026-11-29 | v1.0 mitigation |
|---|---|---|---|
| R-HW-1 | Power supply without proven 5 A while `usb_max_current_enable=1` is forced | Supply plugged in, model unknown | CHK-012 warns; `HEALTH_WARNING` on undervoltage; recorded in the report. Recommended: official 27 W supply or self-powered disks. |
| R-HW-2 | No active cooling (65.9 °C at idle) | Fan will be installed later | CHK-013 warns; throttling recorded in log and report; on-screen alert from 85 °C. |
| R-HW-3 | RTC without battery | Time is lost without network | Operator confirms date/time every session (CHK-010). |
| R-HW-4 | Desktop installed on the system | Kept by decision | Converted to kiosk and hardened (§12.2, §20.2), verified by the pre-check. |

---

## 5. Reference platform

### 5.1 Hardware

| Item | v1.0 specification | Notes |
|---|---|---|
| SBC | Raspberry Pi 5, 16 GB | 4 and 8 GB should work; 16 GB is the test reference. |
| Power supply | Official 27 W USB-C (5.1 V / 5 A) | **Required for normal operation.** With a smaller supply the firmware limits all USB ports to 600 mA in total (see CHK-012). Forcing `usb_max_current_enable=1` without a 5 A supply removes that limit and can cause undervoltage in the middle of an acquisition. |
| Cooling | Official Active Cooler or equivalent | Long acquisitions throttle the SoC without active cooling. Not yet installed on the reference device (risk R-HW-2, §4.5). |
| System storage | microSD ≥ 32 GB (current reference: 64 GB) or NVMe through an M.2 HAT | With microSD, prefer a high-endurance A2 card. Internal logs live in `/var/lib/fieldimager`. |
| RTC | Pi 5 built-in RTC + rechargeable battery (official ML-2020/ML-2032) | Without a battery the time is lost without network (see CHK-010). |
| Display | RTK CX101, 10.1", 1920×1200 at ~60 Hz, landscape, HDMI-A-1 (active area ≈ 220×130 mm, ≈ 222 ppi). USB touch `0416:c168` ("TSTP CTouch"), libinput, identity matrix | The UI lays out 1280×800 logical pixels and scales its root item by 1.5 (§9.1). The touch controller uses one USB 2 port. |
| External ports | The Pi 5's 2× USB 3 ports (blue), wired to the panel with short extensions | The two USB 3 ports are on different xHCI controllers in the RP1, so each port gets full bandwidth. |
| Internal ports | 2× USB 2 | One is used by the display's touch controller. The other may take a keyboard. Storage on them is ignored and kept RO. |

External panel:

```text
┌──────────────────────────────────────────────────┐
│  ● SOURCE                              TARGET ●  │
│  [ USB 3 ]                            [ USB 3 ]  │
│  READ-ONLY                            READ/WRITE │
└──────────────────────────────────────────────────┘
```

The UI always draws SOURCE on the left and TARGET on the right (§9.1). Calibration, not the drawing, decides which physical connector is which. The reference Pi has no front panel: SOURCE and TARGET are its two blue USB 3 ports, and the TARGET port is marked with a colored sticker or paint, so the on-screen text names the ports by role and never by side.

### 5.1.1 Reference Pi inventory (2026-11-28, read-only survey)

| Item | Measured | Consequence in this SDD |
|---|---|---|
| Board | Pi 5 Model B Rev 1.1, 16 GB | Matches §5.1. |
| OS | Raspberry Pi OS **with desktop** (labwc + lightdm), Debian 13 trixie, arm64, kernel 6.18 | **Decision (2026-11-29): keep the current image.** `install.sh` converts it to kiosk (§20.2); Lite is still supported. |
| Display | RTK CX101, HDMI-A-1, 1920×1200 at 61.5 Hz, landscape | Resolution confirmed; 1.5× scale. |
| Touch | USB `0416:c168` on port `3-2` (USB 2 port of controller `xhci-hcd.1`) | Touch is HID, not storage; the RO rule does not affect it. This port cannot be calibrated as SOURCE/TARGET. |
| Boot | microSD 64 GB, ext4, no NVMe | microSD is the v1.0 reference. |
| Power | `usb_max_current_enable=1` forced in `config.txt`; 5.04 V, no throttling at the time | Does not prove a 5 A supply. CHK-012 flags the forced setting (§11, FR-019). |
| Cooling | No cooler detected; 65.9 °C | Cooler required before long acquisitions (CHK-013). |
| RTC | Works, **no battery** | Operator date/time confirmation every session (CHK-010) is essential. |
| USB | Two controllers (`xhci-hcd.0`, `xhci-hcd.1`), each with one USB 2 bus and one USB 3 bus | Each USB 3 connector shows up on **two** sysfs paths. Calibration records both (FR-001A). |
| Packages present | `udisks2` (active), `gvfs`, `ntfs-3g`, `exfatprogs`, `python3` 3.13 | `udisks2` and `gvfs` are handled per §12.2. |
| Packages absent | `mdadm`, `lvm2`, `ewf-tools`, PySide6, `sg3-utils`, `smartmontools`, `hdparm` | `ewf-tools` and PySide6 will be installed; the others stay forbidden. |

### 5.2 Base software

| Component | v1.0 choice |
|---|---|
| OS | Raspberry Pi OS 64-bit (Debian 13 "trixie"). Reference: the **desktop** image already installed, converted to kiosk by `install.sh` (no `lightdm`, `multi-user.target`, automount disabled). The Lite image is also supported. |
| Kernel | The distribution kernel (reference: 6.18 `rpi-2712`) |
| Kiosk | `cage` (single-application Wayland compositor) started by a systemd unit on `tty1` |
| Language | The distribution's Python 3 (3.13 on trixie) |
| UI | PySide6 (Qt 6) with Qt Quick/QML and Qt Virtual Keyboard, from `apt` |
| Devices | sysfs and `/run/udev/data` read directly (no `pyudev`), `/proc/<pid>/mountinfo` of every mount namespace, `blkid -p`, `BLKROSET`/`BLKROGET` ioctls |
| Cryptography | `python3-cryptography` (Ed25519), `hashlib` (SHA-256/MD5) |
| E01 | `ewf-tools` (`ewfacquirestream`, `ewfverify`, `ewfinfo`) |
| TARGET file systems | `exfatprogs` (kernel exFAT driver), `e2fsprogs` |
| PDF | A small text-only PDF writer in `fieldimager.report` (standard Type 1 fonts, A4). The daemon does not load Qt, so the report needs no extra dependency and is identical in simulation and on the device |

**Dependency rule:** v1.0 does not use `pip`. Every dependency comes from the distribution's `apt`, so versions are tracked by `dpkg` and the device works offline after installation. Exact package names live in `system/packages.txt` and are checked by `install.sh`.

---

## 6. Architecture

### 6.1 Processes

```text
 ┌─────────────────────────── user: fieldimager (unprivileged) ─────┐
 │  fieldimager-ui (PySide6 + QML)                                   │
 │  only displays state and sends commands; never opens devices      │
 └───────────────▲───────────────────────────────┬───────────────────┘
                 │ events (push)                 │ commands
                 │   Unix socket /run/fieldimager/control.sock (§10)
 ┌───────────────┴───────────────────────────────▼───────────────────┐
 │  fieldimagerd (root, systemd)                                     │
 │  ┌──────────────────── Session Controller ──────────────────────┐ │
 │  │ state machine · policies · session · command validation      │ │
 │  └───┬─────────────┬──────────────┬──────────────┬──────────────┘ │
 │      ▼             ▼              ▼              ▼                │
 │  Device        Protection     Imaging        Audit                │
 │  Manager       Engine         Engine         Engine               │
 │  udev/sysfs    RO/RW, mounts  reader, RAW,   chained JSONL,       │
 │  topology      monitoring     E01, verify    report, export       │
 │      └─────────────┴──────┬───────┴──────────────┘                │
 │                           ▼                                       │
 │                 Integrity Service (library)                       │
 │                 manifest + Ed25519 + device seal                  │
 │                 Health Monitor: power, temperature, clock         │
 └───────────────────────────┬───────────────────────────────────────┘
                             ▼
     fieldimager-integrity.service (ExecStartPre, root, runs first)
                             ▼
     Raspberry Pi OS in kiosk mode (udev rules, modprobe.d, masked services)
                             ▼
                      Raspberry Pi 5
```

### 6.2 Modules (Python package `fieldimager`)

| Module | Responsibility | Runs in |
|---|---|---|
| `fieldimager.core` | Types, configuration, errors, clock (wall + monotonic) | both |
| `fieldimager.daemon` | `fieldimagerd` entry point, socket server, Session Controller, state machine | daemon |
| `fieldimager.devices` | udev enumeration, topology, identity, calibration | daemon |
| `fieldimager.protection` | Applying/checking RO, mounts, monitoring, TARGET enablement | daemon |
| `fieldimager.imaging` | SOURCE reader, hashing, RAW sink, `ewfacquirestream` adapter, verification | daemon |
| `fieldimager.audit` | Chained log, event catalog, chain verification | daemon (+ CLI) |
| `fieldimager.report` | PDF report, `session_metadata.json`, `hashes.txt`, session package | daemon |
| `fieldimager.integrity` | Manifest, signature, device seal; pre-start CLI | service + daemon |
| `fieldimager.health` | Power, throttling, temperature, RTC | daemon |
| `fieldimager.sim` | Simulated backend for devices, power and clock | both (SIM mode) |
| `fieldimager.ui` | PySide6 app, Qt models exposed to QML, socket client | UI |
| `fieldimager.ui/qml` | Screens, components and theme | UI |
| `fieldimager.tools` | `fieldimager-admin`, `fieldimager-verify-log`, `release` (keygen, manifest, sign, verify), `deploy` (used by `install.sh`), `ui_preview` | CLI |

Rule: `fieldimager.ui` does **not** import `devices`, `protection` or `imaging`. An import test in CI enforces this.

---

## 7. Configuration and storage

| Path | Owner / mode | Content |
|---|---|---|
| `/opt/fieldimager/` | root, `0755`/`0644` | Installed release (code, QML, tools). |
| `/opt/fieldimager/release/manifest.json` + `.sig` | root, `0644` | Release baseline. |
| `/etc/fieldimager/release-pubkey.pem` | root, `0644` | Ed25519 release public key. |
| `/etc/fieldimager/fieldimager.toml` | root, `0644` | General settings (authorized label, language, limits). Covered by the seal. |
| `/etc/fieldimager/device.json` | root, `0600` | Port calibration and admin PIN hash. Covered by the seal. |
| `/var/lib/fieldimager/seal.json` | root, `0600` | Device seal (§16.4). |
| `/var/lib/fieldimager/sessions/<id>/` | root, `0700` | Internal copy of each session's log and metadata. |
| `/run/fieldimager/` | root, `0750`, group `fieldimager` | Control socket, TARGET mount point, integrity state. |

Default `fieldimager.toml`:

```toml
[target]
authorized_label = "TargetMedia"
allowed_filesystems = ["exfat", "ext4"]
min_free_margin_mib = 64

[monitor]
interval_idle_s = 5
interval_acquiring_s = 2
summary_every_s = 60

[imaging]
block_size_mib = 4
bad_sector_limit = 4096        # unreadable sectors before aborting
e01_segment_size = "2GiB"
e01_compression = "deflate:fast"

[ui]
language = "en"                # or "pt_BR"
scale = "auto"                 # or 1.0 / 1.5
operators = []                 # saved operator names (up to 20)
```

---

## 8. Session state machine

### 8.1 States

| State | Meaning | Screen |
|---|---|---|
| `BOOT` | Daemon starting, reading the integrity service result | S0 |
| `UNTRUSTED` | Baseline or seal invalid. Acquisition blocked. Terminal until reboot/reinstall. | X2 |
| `PRECHECK` | Running CHK-* checks | S1 |
| `TOPOLOGY_MISMATCH` | Calibrated ports not found or ambiguous. Everything RO. | X3 |
| `NOT_CALIBRATED` | Device without `device.json`. Only admin mode is available. | X3 |
| `WAIT_SOURCE` | Pre-check passed, waiting for media on SOURCE | S1 (final state) |
| `VALIDATE_SOURCE` | Reading identity and checking SOURCE protection | S2 |
| `WAIT_TARGET` | SOURCE validated, waiting for TARGET | S2 (final state) |
| `VALIDATE_TARGET` | Re-validating SOURCE and validating TARGET | S3 |
| `TARGET_REJECTED` | TARGET present but rejected (label, file system, space, port). Stays RO. | S3 (variant) |
| `ACQUISITION_OPTIONS` | TARGET mounted RW; operator fills in options | S4 |
| `READY_TO_ACQUIRE` | Options valid; summary for confirmation | S5 |
| `ACQUIRING` | Reading the SOURCE and writing | S6 |
| `VERIFYING` | Verifying the written image | S6 (phase 2) |
| `FINALIZING` | Closing the log, generating the report, copying to TARGET | S6 (phase 3) |
| `COMPLETED` | Session finished, successfully or with a recorded mismatch | S7 |
| `EJECTED` | TARGET unmounted; safe to remove | S7 (final state) |
| `ACQUISITION_ERROR` | Read failures over the limit, write failure, E01 process error | X4 |
| `PROTECTION_FAULT` | RO lost, SOURCE mounted, identity changed, SOURCE on the wrong port | X1 |
| `SESSION_COMPROMISED` | `PROTECTION_FAULT` during or after the start of acquisition | X1 |
| `ABORTED` | Operator aborted | X4 (variant) |
| `ADMIN` | Admin menu (calibration, diagnostics) | A1 |

### 8.2 Transitions

| From | Event / condition | To |
|---|---|---|
| `BOOT` | integrity ok + seal ok | `PRECHECK` |
| `BOOT` | integrity failed or missing | `UNTRUSTED` |
| `BOOT` | `device.json` missing | `NOT_CALIBRATED` |
| `PRECHECK` | all mandatory CHK ok | `WAIT_SOURCE` |
| `PRECHECK` | CHK-008 failed (topology) | `TOPOLOGY_MISMATCH` |
| `PRECHECK` | mandatory CHK failed | stays in `PRECHECK` with a "Retry" button |
| `WAIT_SOURCE` | storage on SOURCE port | `VALIDATE_SOURCE` |
| `WAIT_SOURCE` | storage on TARGET port before SOURCE | stays; notice "Plug the source first". TARGET stays RO. |
| `VALIDATE_SOURCE` | all SOURCE checks ok | `WAIT_TARGET` |
| `VALIDATE_SOURCE` | a check failed | `PROTECTION_FAULT` |
| `WAIT_TARGET` | storage on TARGET port | `VALIDATE_TARGET` |
| `VALIDATE_SOURCE` / `WAIT_TARGET` / `VALIDATE_TARGET` / `TARGET_REJECTED` / `ACQUISITION_OPTIONS` / `READY_TO_ACQUIRE` | SOURCE removed | `WAIT_SOURCE` (event `SOURCE_REMOVED`, no fault; a mounted TARGET is unmounted) |
| `VALIDATE_TARGET` | TARGET approved and mounted | `ACQUISITION_OPTIONS` |
| `VALIDATE_TARGET` | TARGET rejected | `TARGET_REJECTED` |
| `TARGET_REJECTED` | `repair_target` (FR-006E) | `VALIDATE_TARGET` |
| `VALIDATE_TARGET` / `TARGET_REJECTED` / `ACQUISITION_OPTIONS` / `READY_TO_ACQUIRE` | TARGET removed | `WAIT_TARGET` |
| `ACQUISITION_OPTIONS` / `READY_TO_ACQUIRE` | "Eject target" | `WAIT_TARGET` |
| `ACQUISITION_OPTIONS` | valid options, "Review" | `READY_TO_ACQUIRE` |
| `READY_TO_ACQUIRE` | "Back" | `ACQUISITION_OPTIONS` |
| `READY_TO_ACQUIRE` | "Start" (press and hold 1.5 s) + integrity and protection re-validated | `ACQUIRING` |
| `ACQUIRING` | end of read | `VERIFYING` |
| `ACQUIRING` | abort confirmed | `ABORTED` |
| `ACQUIRING` / `VERIFYING` | I/O errors over the limit, TARGET removed, SOURCE removed, E01 process error | `ACQUISITION_ERROR` |
| `VERIFYING` | verification finished (match or mismatch) | `FINALIZING` |
| `FINALIZING` | report and log written | `COMPLETED` |
| `COMPLETED` | "Eject target", or TARGET removed (recorded as an unsafe removal) | `EJECTED` |
| `EJECTED` / `ABORTED` / `ACQUISITION_ERROR` | "New session" | `PRECHECK` |
| any state with SOURCE present, before `ACQUIRING` | protection violation | `PROTECTION_FAULT` |
| `ACQUIRING` / `VERIFYING` / `FINALIZING` / `COMPLETED` | protection violation | `SESSION_COMPROMISED` |
| `PROTECTION_FAULT` / `SESSION_COMPROMISED` | operator acknowledges + SOURCE removed | `PRECHECK` (new session) |
| `PRECHECK`, `WAIT_SOURCE`, `NOT_CALIBRATED`, `TOPOLOGY_MISMATCH` | admin login with PIN | `ADMIN` |
| `ADMIN` | exit | `PRECHECK` |

### 8.3 General rules

- **R-1.** No later step is enabled until the current step's criteria are met.
- **R-2.** Every transition emits `STATE_CHANGED` with previous state, new state and reason.
- **R-3.** State lives **only** in the daemon. If the UI restarts, it reconnects and receives the current state.
- **R-4.** If the daemon restarts during a session, the previous session's log is resumed (its chain is verified first), gets `SESSION_INTERRUPTED` and is closed and anchored; the new daemon starts in `BOOT` with a new session. A partial image is renamed to `*.INCOMPLETE`.
- **R-5.** In `PROTECTION_FAULT` and `SESSION_COMPROMISED`: acquisition is stopped (SIGTERM to the E01 process, reader closed), the TARGET is synced and unmounted, the partial image gets the `.INCOMPLETE` suffix, the log and partial report are written internally and, if possible, to the TARGET. There is no "continue".
- **R-6.** One audit log per session. A session ends at each outcome (`completed`, `verify_mismatch`, `aborted`, `acquisition_error`, `protection_fault`, `compromised`): its log gets `SESSION_CLOSED`, is anchored (§15.3), and the next session's log opens at once with `SESSION_OPENED` naming the previous session. When the TARGET is mounted, the closed log, its anchor, `session_metadata.json` and `hashes.txt` are copied to the session folder on the TARGET (FR-012) and `EXPORT_COPIED` is recorded in the new log.

---

## 9. User interface

### 9.1 Visual language

The reference redesign is [`docs/ui/mockups.html`](ui/mockups.html). Principles:

- **Dark instrument theme**: blue-graphite background, layered surfaces, high contrast (text ≥ 7:1 against the background; states ≥ 4.5:1).
- **Color has a fixed meaning**, never decorative:

| Token | Use |
|---|---|
| `ok` (green) | Check passed, protection active |
| `warn` (amber) | Attention, not blocking (e.g. supply < 5 A) |
| `fault` (red) | Block, protection fault |
| `source` (cyan) | Everything about SOURCE |
| `target` (violet) | Everything about TARGET |
| `action` (blue) | Primary action button |

- **State in shape, not only color**: icon + word + color (e.g. closed padlock + "READ-ONLY").
- **Typography**: IBM Plex Sans for the interface and IBM Plex Mono for hashes, device nodes and paths (package `fonts-ibm-plex`). Tabular numerals.
- **Scale**: layout in 1280×800 logical pixels. The UI scales its root item to the window, so the 1920×1200 display gets a factor of 1.5 without `QT_SCALE_FACTOR`.
- **Touch**: minimum target 56×56 logical px (≈ 9.5 mm on the reference display), at least 12 px between targets. Primary button 72 px tall.
- **Irreversible actions** ("Start acquisition", "Abort") use **press and hold** (1.5 s) with a fill indicator instead of a confirmation dialog.

### 9.2 Fixed screen structure

```text
┌──────────────────────────────────────────────────────────────┐
│ FieldImager  ① System ② Source ③ Target ④ Options ⑤ Acquisition ⑥ Done │ 14:32 ⚡ 🌡 ✓ │  top bar (64)
├──────────────────────────────────────────────────────────────┤
│                                                              │
│                    step content                              │
│                                                              │
│  [Back]                                    [ Primary action ] │
├──────────────────────────────────────────────────────────────┤
│ ● SOURCE  RO 🔒 Samsung T7 500 GB │ Protection checked 1 s ago │ TARGET ● RW exFAT 1.8 TB free │  port rail (88)
└──────────────────────────────────────────────────────────────┘
```

- **Top bar**: brand, steps (done / current / upcoming), clock, power, temperature and integrity indicators. A long press (3 s) on the logo opens the admin login.
- **Port rail** (always visible): SOURCE on the left and TARGET on the right, as on the physical panel. Shows presence, model, capacity, RO/RW state and, in the middle, the protection "heartbeat" (last check, audit chain intact).
- **Primary action** always bottom right; "Back" bottom left.
- **Simulation band**: in simulation mode a striped amber band under the top bar reads "SIMULATION · NOT FOR EVIDENCE"; tapping it opens the simulation controls (plug and unplug media, inject violations, set the temperature).

### 9.3 Screens

| ID | Screen | State(s) | Main content | Primary action |
|---|---|---|---|---|
| S0 | Boot | `BOOT` | Logo, version, integrity check progress, usage notice | — |
| S1 | System check | `PRECHECK`, `WAIT_SOURCE` | Groups: Software, USB protection, Ports, Hardware and clock. Each CHK with icon, name and expandable detail. Date/time confirmation. | "Confirm date and time" / waits for source |
| S2 | Source | `VALIDATE_SOURCE`, `WAIT_TARGET` | Device card (model, serial, capacity, sector size, transport, partitions and file systems read without mounting), list of checks, physical port | waits for target |
| S3 | Target | `VALIDATE_TARGET`, `TARGET_REJECTED`, first view of `ACQUISITION_OPTIONS` | "Source still protected" block + "Target" block: port, label, file system, free vs required space. On rejection, the reason and how to fix it. | "Continue to options"; "Repair file system" when only the dirty flag is wrong (FR-006E) |
| S4 | Options | `ACQUISITION_OPTIONS` | Format (RAW/E01) as large cards, hashes (SHA-256 fixed, MD5 optional), E01 compression, case, evidence, operator (saved list), description, notes, generated file name | "Review" |
| S5 | Review | `READY_TO_ACQUIRE` | Summary: source → target, format, size, estimated time, case fields | "Start acquisition" (hold) |
| S6 | Acquisition | `ACQUIRING`, `VERIFYING`, `FINALIZING` | Large progress, phases (Reading → Verification → Finalizing), bytes, speed (chart), elapsed, ETA, unreadable sectors, partial hash, temperature, recent events | "Abort" (hold) |
| S7 | Complete | `COMPLETED`, `EJECTED` | Result (verified / mismatch), file, size, duration, SHA-256 and MD5 in groups of 4, final log hash, final SOURCE state | "Eject target", then "New session" |
| X1 | Protection fault | `PROTECTION_FAULT`, `SESSION_COMPROMISED` | Full red screen: what was detected, when, what the system already did, what the operator must do | "Acknowledge" (hold) |
| X2 | Untrusted software | `UNTRUSTED` | Reason (signature, mismatching file, seal), diagnostic details, reinstall instruction | — |
| X3 | Ports not recognized | `TOPOLOGY_MISMATCH`, `NOT_CALIBRATED` | Expected vs found mapping, instruction to call the administrator | "Sign in as administrator" |
| X4 | Acquisition stopped | `ACQUISITION_ERROR`, `ABORTED` | Cause, progress reached, partial files, log preserved | "Eject target", "New session" |
| A1 | Administration | `ADMIN` | Port calibration (3-step wizard), software update (FR-026), Wi-Fi (FR-025), diagnostics, export internal log, language, shut down | per step |

Screen notes (M1):

- S3 is shown once for each authorized TARGET before S4, as a UI-only view of `ACQUISITION_OPTIONS` (the daemon has no extra state). "Back" on S4 returns to it.
- S2 and S3 have no "Back": removing the media is the way back, and the daemon follows the removal.
- On S7, "New session" is enabled only after the TARGET is ejected. On X1, after "Acknowledge" the screen waits for the SOURCE to be removed.
- The admin login opens from X3 ("Sign in as administrator"), from the "Admin" button on S1 (`PRECHECK` and `WAIT_SOURCE`, so the clock does not have to be confirmed first) or from a 3 s press on the logo in those states. With media on the SOURCE port, removing it returns to S1 (S2 has no "Back"). The PIN pad shows one dot per digit typed (no placeholders, so it does not suggest a PIN length) and the lockout countdown.

### 9.4 Copy

- Messages say **what happened and what to do**. E.g. "The target does not have the TargetMedia label. Format and label the media on another computer and plug it in again."
- The UI is written in English (source strings). The pt-BR translation lives in a Qt file (`.ts`) and is selected in `fieldimager.toml` or in the admin menu. The PDF report follows the UI language.
- Event codes, states and CHK IDs appear in monospace in the details, always in English, to match the log.

### 9.5 Text input

- Qt Virtual Keyboard with en-US and pt-BR (accents) layouts, opens when a field gets focus.
- Saved operators (up to 20, in `fieldimager.toml`) appear as chips.
- The file name is generated: `<case>_<evidence>_<YYYYMMDD-HHMMSS>` (characters outside `[A-Za-z0-9._-]` become `_`), editable.
- A USB keyboard on the free internal USB 2 port also works.

---

## 10. Internal interface: UI ↔ daemon

### 10.1 Transport

- Unix `SOCK_STREAM` socket at `/run/fieldimager/control.sock`, mode `0660`, group `fieldimager`.
- The daemon checks `SO_PEERCRED`: it only accepts the `fieldimager` user's UID and root.
- JSON messages, one per line (`\n`), UTF-8, 64 KiB maximum.
- Field `v` = protocol version (1). A different version → error `PROTOCOL_VERSION`.

### 10.2 Messages

```json
{"v":1,"type":"cmd","id":17,"cmd":"set_options","args":{"format":"E01","md5":true}}
{"v":1,"type":"result","id":17,"ok":true,"data":{}}
{"v":1,"type":"result","id":18,"ok":false,"error":{"code":"INVALID_STATE","message":"..."}}
{"v":1,"type":"event","topic":"state","data":{"state":"ACQUIRING","since":"..."}}
{"v":1,"type":"event","topic":"progress","data":{"bytes":123,"total":456,"rate_bps":3.1e8}}
```

### 10.3 Commands

| Command | Valid states | Effect |
|---|---|---|
| `hello` | any | Returns version, language, full state snapshot |
| `rerun_precheck` | `PRECHECK` | Runs CHK-* again |
| `confirm_clock` | `PRECHECK` | `{"confirmed":true}` or `{"reported_offset_s":N}`; records `CLOCK_CONFIRMED` |
| `set_options` | `ACQUISITION_OPTIONS` | Validates and stores options; returns per-field errors |
| `review` | `ACQUISITION_OPTIONS` | Moves to `READY_TO_ACQUIRE` |
| `back` | `READY_TO_ACQUIRE` | Returns to `ACQUISITION_OPTIONS` |
| `start_acquisition` | `READY_TO_ACQUIRE` | Re-validates integrity and protection, starts |
| `abort` | `ACQUIRING`, `VERIFYING` | Aborts |
| `acknowledge_fault` | `PROTECTION_FAULT`, `SESSION_COMPROMISED` | Records the acknowledgment |
| `repair_target` | `TARGET_REJECTED` | FR-006E: checker on the dirty `authorized_label` volume, then validation again |
| `eject_target` | `COMPLETED`, `ABORTED`, `ACQUISITION_ERROR`, `ACQUISITION_OPTIONS`, `READY_TO_ACQUIRE` | `sync`, unmount, TARGET back to RO |
| `new_session` | `EJECTED`, `ABORTED`, `ACQUISITION_ERROR`, acknowledged faults | Moves to `PRECHECK` |
| `admin_login` | `PRECHECK`, `WAIT_SOURCE`, `NOT_CALIBRATED`, `TOPOLOGY_MISMATCH` | `{"pin":"..."}`; 5 failures → 5 min lockout |
| `calibrate_begin` / `calibrate_capture` / `calibrate_save` / `calibrate_cancel` | `ADMIN` | Calibration wizard (§11, FR-001A) |
| `export_internal_logs` | `ADMIN` with TARGET mounted | Copies internal logs to the TARGET |
| `clock_zones` | any | Lists the time zones and the current one (FR-024) |
| `set_clock` | `PRECHECK`, `WAIT_SOURCE`, `NOT_CALIBRATED`, `TOPOLOGY_MISMATCH`, `ADMIN`, `EJECTED` | `{"pin","date":"YYYY-MM-DD","time":"HH:MM","timezone":"Area/City"}`; PIN not needed in `ADMIN`; records `CLOCK_SET` (FR-024) |
| `wifi_scan` / `wifi_connect` / `wifi_off` | `ADMIN` | Radio on and scan; `{"ssid","password","security"}`; radio off (FR-025) |
| `update_check` / `update_start` | `ADMIN` | Lists newer releases (and the branch head on DEV builds); `{"target":"vX.Y.Z"\|"dev"}` starts `fieldimager-update` (FR-026) |
| `shutdown` / `reboot` | `WAIT_SOURCE`, `EJECTED`, `ADMIN` | Powers off / reboots (only recorded in simulation) |
| `sim_plug` / `sim_unplug` | any, simulation only | `{"port":"SOURCE\|TARGET\|OTHER","device":"id"}`: plug or remove simulated media; records `SIM_ACTION` |
| `sim_violate` | any, simulation only | `{"kind":"rw\|mount\|holder\|identity"}`: makes the next protection check fail |
| `sim_temperature` | any, simulation only | `{"temp_c":N}`: sets the simulated temperature |

Outside simulation the `sim_*` commands return `DENIED`.

Event topics: `state`, `integrity`, `checks`, `source`, `target`, `options`, `progress`, `result`, `fault`, `protection` (heartbeat), `audit_tail` (latest events), `health`, `alert`, `admin` (also the Wi-Fi and update panels), `clock` (time zone, UTC offset and label), `sim`. The `hello` result is the full snapshot: one key per topic plus `meta` (version, language, backend, simulation flag, TARGET label, saved operators). The UI keeps no other state.

The daemon never trusts data from the UI: paths are always built by the daemon from the TARGET mount point and sanitized names.

---

## 11. Functional requirements

### FR-001 — Physical identification of the SOURCE port

The system must identify media on the physical port configured as SOURCE regardless of the `/dev/sdX` name, using `ID_PATH` and the sysfs path of the parent USB device.

**Acceptance:**
- the port is still SOURCE after a reboot and after changing the plug-in order;
- `/dev/sda` becoming `/dev/sdb` does not change the role;
- the log records the physical port identity and the transient node.

### FR-001A — Physical port calibration

Admin-mode wizard: (1) "Plug any USB stick into the **SOURCE** port" → captures `ID_PATH` and the connector's sysfs paths; (2) the same for **TARGET**; (3) summary and "Save". The result goes to `/etc/fieldimager/device.json` and a new device seal is created.

**Acceptance:**
- requires separate capture of the two ports;
- rejects the same path for both roles;
- each Pi 5 USB 3 connector appears on two paths: one on the USB 3 bus and one on the USB 2 bus of the same controller. Calibration records **both**, using the port's `peer` link in sysfs (`.../usbN-portM/peer`) to find the pair, without requiring the stick to be plugged in twice;
- a device that enumerates on the USB 2 path of a calibrated connector is still recognized as that port, with a reduced-speed note (`PORT_LINK_USB2`, INFO). Evidence is often USB 2 and the examiner cannot choose it, so there is no pop-up: the link speed is shown quietly on S2 (Connection) and next to the speed on S6;
- rejects connectors without a USB 3 peer (USB 2-only ports, such as the touch port) with a warning, unless the admin confirms;
- the mapping survives a reboot;
- every change emits `PORTS_CALIBRATED` with old and new values and requires the admin PIN;
- the calibration stick is treated as SOURCE (RO) during capture.

`device.json` format:

```json
{
  "schema": 1,
  "calibrated_at": "2026-12-02T10:14:03-03:00",
  "ports": {
    "SOURCE": {
      "controller": "xhci-hcd.0",
      "id_path": "platform-xhci-hcd.0-usb-0:1:1.0",
      "sysfs_ports": {
        "usb3": "/sys/devices/platform/axi/1000120000.pcie/1f00200000.usb/xhci-hcd.0/usb2/2-1",
        "usb2": "/sys/devices/platform/axi/1000120000.pcie/1f00200000.usb/xhci-hcd.0/usb1/1-1"
      }
    },
    "TARGET": {
      "controller": "xhci-hcd.1",
      "id_path": "platform-xhci-hcd.1-usb-0:1:1.0",
      "sysfs_ports": {
        "usb3": "/sys/devices/platform/axi/1000120000.pcie/1f00300000.usb/xhci-hcd.1/usb4/4-1",
        "usb2": "/sys/devices/platform/axi/1000120000.pcie/1f00300000.usb/xhci-hcd.1/usb3/3-1"
      }
    }
  },
  "admin_pin": "scrypt$32768$8$1$<salt base64>$<hash base64>",
  "calibrated_at": "2026-11-29T10:00:00-03:00"
}
```

(Illustrative values. The real ones are captured on the device and recorded in §24.)

### FR-001B — Topology validation at boot

During the pre-check, the daemon checks that the sysfs paths of the calibrated ports exist and belong to active xHCI controllers.

**Acceptance:**
- compatible: continue;
- missing, different or ambiguous: `USB_TOPOLOGY_MISMATCH`, state `TOPOLOGY_MISMATCH`, all storage RO, TARGET RW blocked;
- screen X3 shows the expected mapping and what was found;
- event recorded.

### FR-001C — Storage on an uncalibrated port

Storage plugged into any port other than SOURCE or TARGET (e.g. the internal USB 2 ports) stays RO, is not used and emits `UNAUTHORIZED_PORT_DEVICE` (WARNING). The UI shows a discreet notice.

A device that reports a size of 0 (an empty case, a card reader without a card, a drive the case does not detect) is never hidden: it is protected like any other disk and shown with that reason. On SOURCE the daemon stays in `WAIT_SOURCE` and says why; on TARGET it is rejected with `TGT_MEDIUM` (`TARGET_REJECTED`, reason `no_medium`). A medium entering or leaving such a device (size changing to or from 0) is a removal followed by an addition. Calibration only needs the port, so an empty case is enough to calibrate it.

### FR-002 — RO by default

Every `sd*` block device whose parent is USB must be RO in the kernel (disk and partitions) from the udev `add` event until the TARGET is explicitly enabled (FR-006A). Mechanism in §12.

### FR-003 — No automount

No USB storage is mounted automatically. `udisks2` is removed or masked (§12.2); no `fstab`/systemd automount entry refers to USB. Checked by CHK-004.

### FR-004 — Continuous SOURCE checking

SOURCE protection is checked on insertion, on udev events, on changes to `/proc/self/mountinfo`, periodically (5 s outside acquisition, 2 s during), right before starting, during and after acquisition. Items checked in §12.3.

### FR-005 — TARGET identification

The TARGET must be on the calibrated TARGET port and have an identity (§12.4) different from the SOURCE. Whatever is plugged into the TARGET port is shown on S3, read-only, with every reason it cannot be used (no medium, label, file system, dirty, space, same device); it never looks undetected.

### FR-006 — TARGET validation by label

The TARGET must have **exactly one** partition (or a file system without a partition table) whose label equals `authorized_label` byte for byte (default `TargetMedia`), read by `blkid` without mounting.

The label must fit every allowed file system: exFAT stores at most 11 characters and ext4 at most 16 bytes. The configuration loader rejects a label that could never be written to an allowed file system (the v0.1.5 label `DestinoForenseRW` has 16 characters and cannot exist on exFAT).

**Acceptance:** without the right label, the TARGET stays RO and the UI shows the reason and how to fix it. Two or more partitions with the label are also rejected.

### FR-006A — Controlled write enablement

Only after **TARGET port + distinct identity + label + allowed file system + enough space + re-verified integrity** does the daemon:

1. run `blockdev --setrw` on the TARGET disk and the authorized partition;
2. mount the partition at `/run/fieldimager/target` with `rw,nosuid,nodev,noexec,noatime`;
3. record `TARGET_RW_GRANTED`.

Other TARGET partitions stay unmounted.

### FR-006B — TARGET file systems

Accepted: `exfat`, `ext4`. Others (`vfat`, `ntfs`, `btrfs`, etc.) → `TARGET_FS_UNSUPPORTED`, with the message "Use exFAT or ext4".

### FR-006C — Enough space

Free space ≥ SOURCE size + `min_free_margin_mib`, for RAW and E01. Otherwise `TARGET_INSUFFICIENT_SPACE`, showing required and available.

### FR-006D — Safe eject

`eject_target`: `sync`, `umount`, `blockdev --setro` on the TARGET, `TARGET_EJECTED`. The UI shows "Safe to remove the target" only after success. Physically removing a mounted TARGET emits `TARGET_REMOVED_UNSAFE` (ERROR).

### FR-006E — Repair a TARGET that was not safely removed

A TARGET whose only problem is the dirty flag (calibrated port, distinct identity, exactly one `authorized_label` volume, allowed file system) offers **Repair file system** on S3, confirmed with a second tap (`repair_target`, only in `TARGET_REJECTED`). The daemon records `TARGET_REPAIR_STARTED`, makes only the TARGET disk and that volume writable for the checker (`fsck.exfat -y` or `e2fsck -f -y`, never mounted), puts both back to RO, reads the flag again and records `TARGET_REPAIRED` (with the checker's last line) or `TARGET_REPAIR_FAILED`. A repaired TARGET goes through the whole validation again (§13). FieldImager still never formats or labels media.

**Acceptance:** a `TargetMedia` volume pulled out of a PC without "eject" is repaired on the device and authorized; a dirty volume without the label is not offered a repair; a failed repair leaves it RO with the reason.

### FR-007 — RAW acquisition

Bit-for-bit image of the whole SOURCE device to `<name>.dd` on the TARGET, through the pipeline in §14.

### FR-008 — E01 acquisition

E01 image through `ewfacquirestream`, which receives the reader's stream on standard input (§14.4). The integration sits behind the `ImageSink` interface so it can later be replaced by libewf/pyewf.

**Acceptance:**
- E01 selectable on S4;
- process started only after all validations;
- data comes exclusively from the validated SOURCE reader;
- output only under the TARGET mount point;
- progress, errors and completion reflected in the UI and the log;
- `ewfacquirestream` version, effective command line and exit code recorded.

### FR-009 — Hashes

SHA-256 always, MD5 optional, computed over the stream read from the SOURCE during acquisition (single pass).

### FR-009A — Post-acquisition verification

- RAW: re-read the `.dd` file from the TARGET, compute SHA-256 (and MD5 if enabled) and compare.
- E01: `ewfverify` computing SHA-256/MD5 over the data; compare with the read hash and with the hash stored in the E01.
- Result `VERIFIED` (equal) or `MISMATCH` (different). `MISMATCH` deletes nothing; it is highlighted in red on S7 and in the report.
- Future: optional second SOURCE read.

### FR-009B — Unreadable sectors

On a block read error: re-read sector by sector (SOURCE logical sector), up to 2 attempts per sector; sectors that still fail are filled with zeros. Each range is recorded as `READ_ERROR_RANGE` and listed in the report. Above `bad_sector_limit`, `ACQUISITION_ERROR`. Hashes reflect the delivered stream (with zeros), and the report says so explicitly.

### FR-010 — Progress

Bytes processed, total, percentage, instantaneous speed (5 s moving average) and average, elapsed time, ETA, current phase. UI refresh every 500 ms.

### FR-010A — Abort

"Abort" (hold 1.5 s) stops the reader and the E01 process, keeps partial files with the `.INCOMPLETE` suffix, writes the log and a partial report, and moves to `ABORTED`.

### FR-011 — Session report

PDF + JSON per §17, generated in `FINALIZING` and also in `ABORTED`, `ACQUISITION_ERROR` and protection faults.

### FR-012 — Audit export

`audit_log.jsonl` and its `audit_log.sha256` are copied to the TARGET at the end of the session. The internal copy stays in `/var/lib/fieldimager/sessions/<id>/`.

### FR-013 — Software baseline verification

See §16. Before enabling the flow, every file in the manifest must have the expected SHA-256.

### FR-014 — Manifest signature

`manifest.json` signed with Ed25519 (`manifest.sig`). Verified only with `/etc/fieldimager/release-pubkey.pem`. Any change → `UNTRUSTED`.

### FR-015 — Independent pre-check

`fieldimager-integrity.service` (oneshot, root) runs before the daemon and writes its result to `/run/fieldimager/integrity.json`. The daemon has `Requires=` and `After=` on that service and, when starting, checks the result and redoes the verification internally.

### FR-016 — Re-verification before critical operations

Re-verify baseline + seal before: enabling TARGET RW, starting acquisition, generating the final report.

### FR-017 — Baseline recorded in the session

Record version, manifest hash, signature status, number of files checked, mismatches, seal hash, mode (release/dev) and the list of relevant packages with versions (`dpkg-query`).

### FR-018 — Files covered by the baseline

See §16.2.

### FR-019 — System pre-check

The pre-check runs the checks below. **Blocking** prevents continuing; **warning** allows continuing and is recorded.

| ID | Check | Type |
|---|---|---|
| CHK-001 | Integrity service result = `TRUSTED` (or `DEV`) | blocking |
| CHK-002 | Device seal valid | blocking |
| CHK-003 | udev rule `10-fieldimager-ro.rules` loaded and intact | blocking |
| CHK-004 | No automount: `udisks2` removed or masked and inactive, no `.automount`/`.mount` unit for USB | blocking |
| CHK-005 | Forbidden services removed or masked (§12.2) | blocking |
| CHK-006 | `sg` module not loaded and blocked in `modprobe.d` | blocking |
| CHK-007 | No storage on the SOURCE/TARGET ports at start (if present: "Remove the media and tap Retry") | blocking |
| CHK-008 | Calibrated port topology compatible (FR-001B) | blocking |
| CHK-009 | Internal storage writable with ≥ 1 GiB free for logs | blocking |
| CHK-010 | RTC present; date ≥ release build date; operator confirms date/time | blocking (confirmation) |
| CHK-011 | `ewfacquirestream` and `ewfverify` present and at the manifest version | blocking for E01 |
| CHK-012 | 5 A supply detected by the firmware and no undervoltage (`get_throttled`). If `usb_max_current_enable=1` is forced in `config.txt` without a detected 5 A supply, the warning says so explicitly | warning |
| CHK-013 | SoC temperature < 70 °C, no active throttling and Active Cooler fan detected (`cooling_fan`) | warning |
| CHK-014 | Development mode (unsigned build) | permanent warning |
| CHK-015 | Desktop maintenance mode off (`lightdm` disabled, default target `multi-user.target`) | blocking |
| CHK-016 | Wi-Fi radio off outside admin mode (FR-025) | blocking; warning on a DEV build |

### FR-020 — Health monitoring

During acquisition, every 5 s: temperature, `get_throttled` and voltage. Undervoltage or throttling emit `HEALTH_WARNING` in the log and an amber icon in the top bar. Temperature ≥ 85 °C raises an on-screen alert.

### FR-021 — New session

After `EJECTED`, `ABORTED`, `ACQUISITION_ERROR` or an acknowledged fault, "New session" returns to `PRECHECK` with a new `session_id`. Operator and case from the previous session are suggested.

### FR-022 — Simulation mode

With `--sim SCENARIO` (or `FIELDIMAGER_SIM=1`), the daemon uses `fieldimager.sim`: simulated ports, devices, power, temperature and clock, with scriptable scenarios (`sim/scenarios/*.toml`: insertion, removal, RO loss, unreadable sectors, wrong label, write error, untrusted software, missing calibration, topology mismatch). Time runs faster (`time_scale`) so a 500 GB acquisition takes seconds. In M1 the simulated media are descriptions in the scenario file and the hashes are deterministic placeholders, written next to a `.SIMULATED.txt` note on the TARGET; reading an image file as SOURCE, with real hashes, arrives with the read pipeline (M3). The UI does not know it is simulated, except for the "SIMULATION" band and its controls.

### FR-023 — Chained audit log

Every session writes `audit_log.jsonl` as described in §15: one canonical JSON event per line, linked by a SHA-256 chain, opened by `SESSION_OPENED` and closed by `SESSION_CLOSED`, with the final hash anchored in `audit_log.sha256` (§15.3). Unknown event names are refused. If the log cannot be written, the session stops (no acquisition without an audit trail).

**Acceptance:** `fieldimager-verify-log` reports `VERIFIED` (exit 0) for an untouched closed log, `INVALID` (exit 1) when any line is changed, removed, reordered or inserted, or the end is cut off and the anchor or the noted hash no longer matches, and `INCOMPLETE` (exit 3) when the chain is intact but the end is not anchored.

### FR-024 — Date, time and time zone

The top bar shows the time and the UTC offset of the device's time zone (`GMT-3`). Tapping the clock opens a dialog to change the date, the time and the time zone (IANA names from the tzdata on the device, searchable). Outside admin mode the change asks for the admin PIN (wrong PINs count toward the lockout of §9.3). It is allowed only with no session in progress: `PRECHECK`, `WAIT_SOURCE`, `NOT_CALIBRATED`, `TOPOLOGY_MISMATCH`, `ADMIN`, `EJECTED`. The daemon applies it with `timedatectl` (which also writes the RTC) and records `CLOCK_SET` (WARNING) with the time before, the requested local time and both time zones. Setting the time by hand turns network time (NTP) off, so that afterwards the clock only changes through this audited path; changing only the time zone leaves NTP as it is. The UI computes the displayed time from UTC and the daemon's offset, so it does not depend on its own process time zone.

**Acceptance:** wrong PIN → `DENIED` and `ADMIN_LOGIN_FAILED` with `purpose: clock`; invalid date or unknown zone → `INVALID_ARGS`; during a session → `INVALID_STATE`; a change shows the new offset in the top bar and one `CLOCK_SET` in the log.

### FR-025 — Wi-Fi in admin mode only

Acquisition is offline (NFR-010). Wi-Fi exists only to update the device: in admin mode the administrator turns the radio on, scans, picks a network and types its password; the daemon stores it as a system-wide NetworkManager profile written to a `0600` keyfile (the password never appears on a command line or in the log). On a release build the daemon turns the radio off at boot and when admin mode ends, and CHK-016 blocks the pre-check if the radio is on anyway. A DEV build leaves the radio alone (it is maintained over SSH, §20.2) and CHK-016 only warns. Events: `WIFI_RADIO` (on/off and why), `WIFI_CONNECTED` (SSID, result, address; never the password).

**Acceptance:** Wi-Fi commands outside `ADMIN` → `INVALID_STATE`; after "Exit admin" the radio is off (release build); a release build with the radio on fails CHK-016; the log never contains the password.

### FR-026 — Update from the admin screen

"Check for updates" runs `git ls-remote` on the source clone recorded at installation, as its owner and without prompts, and lists release tags newer than the installed version (a pre-release such as `1.0.0.dev0` is older than `v1.0.0`) and, on a DEV build, the newest commit of the installed branch. "Install" asks for a second tap, records `UPDATE_STARTED` and starts `fieldimager-update` in its own systemd unit (`systemd-run --unit fieldimager-update`), so that it survives the reinstall; the screen shows its last lines until the device restarts. PIN and calibration are kept (§20.3). The repository is public, so no login is needed; if GitHub asks for one (a private fork), the check says so instead of hanging, and the README explains how to store a read-only token.

**Acceptance:** without network the check reports it and offers nothing; `update_start` accepts only a target offered by the last check; a second start while one runs → `BUSY`.

---

## 12. SOURCE protection (Linux mechanism)

### 12.1 udev RO rule

`/etc/udev/rules.d/10-fieldimager-ro.rules`:

```udev
# FieldImager: every sd* block device with a USB parent starts read-only.
# Uses SUBSYSTEMS=="usb" (walks the parents) because ID_BUS only exists after 60-persistent-storage.
ACTION=="add|change", SUBSYSTEM=="block", KERNEL=="sd*", SUBSYSTEMS=="usb", \
  RUN+="/usr/sbin/blockdev --setro $devnode", \
  ENV{UDISKS_IGNORE}="1", ENV{UDISKS_AUTO}="0", ENV{FIELDIMAGER_RO}="1"
```

The `10-` prefix makes the rule run before the standard storage rules (`60-`). The daemon **re-applies** `BLKROSET` when it receives the event and checks the result.

### 12.2 System hardening

`install.sh` must:

- **remove**: `mdadm`, `lvm2`, `multipath-tools`, `fwupd`, `smartmontools`, `bcache-tools`, `packagekit`;
- **`udisks2` and `gvfs*`**: remove them when that does not pull out desktop packages. On the desktop image, where `apt` would remove dependents, **mask** `udisks2.service` and the `gvfs` volume monitors, disable `pcmanfm` automount and keep the udev rule with `UDISKS_IGNORE=1`. CHK-004/CHK-005 accept "removed" or "masked and inactive";
- **mask** any remaining units of the packages above;
- create `/etc/modprobe.d/fieldimager.conf` with `blacklist sg` and `install sg /bin/false`;
- make sure no `fstab` entry or mount unit refers to USB devices;
- disable `systemd-gpt-auto-generator` (`systemd.gpt_auto=0` in `cmdline.txt`).

The list is checked by CHK-005 against `system/forbidden-packages.txt`: one package per line, followed by the systemd units it brings (`udisks2 udisks2.service`). A package that is installed, or a unit of it that is not masked, fails the check. When purging a package would remove others the system needs (the desktop image pulls `udisks2` in through its file manager), `install.sh` masks its units instead.

### 12.3 SOURCE checks

On every check (FR-004), for the disk and **each partition**:

1. the device is still on the SOURCE port (sysfs path of the USB parent);
2. `/sys/block/<disk>/ro == 1` and `/sys/block/<disk>/<part>/ro == 1`;
3. `BLKROGET == 1` on the node opened `O_RDONLY` by the daemon;
4. no entry in `/proc/self/mountinfo` with the `major:minor` of the disk or its partitions;
5. identity unchanged (§12.4);
6. no holder in `/sys/block/<disk>/holders` (dm, md, loop).

Any failure → `PROTECTION_FAULT` or `SESSION_COMPROMISED` (§8.3 R-5). The SOURCE is opened only with `O_RDONLY | O_CLOEXEC`, never with `O_RDWR`, `O_WRONLY` or `SG_IO` (SR-001).

### 12.4 Device identity

`identity = { id_path, id_serial_short | "UNKNOWN", vendor, model, size_sectors, logical_sector_size, physical_sector_size }`

A change in any field during the session: `SOURCE_IDENTITY_CHANGED`. "Same device" (SR-006) compares `id_serial_short` (when both are known) + `vendor` + `model` + `size_sectors`; when in doubt, it is treated as the same and rejected.

---

## 13. TARGET

Validation flow, in this order, each step recorded:

1. calibrated TARGET port (`TARGET_DETECTED`);
2. disk RO by the udev rule (checked);
3. identity distinct from SOURCE (SR-006);
4. `blkid -p` on each partition, without mounting: find exactly one with `LABEL=authorized_label` (`TARGET_LABEL_READ`);
5. allowed file system (FR-006B);
6. `fsck` is **not** run during validation; if the file system is marked dirty, reject with `TARGET_FS_DIRTY`, offering Repair (FR-006E) when nothing else is wrong. The flag is read from the superblock without mounting: ext4 `s_state` not clean, `s_errors` or `needs_recovery`; exFAT `VolumeFlags` bit 1 (VolumeDirty);
7. re-verify integrity (FR-016);
8. free space (FR-006C), read before any write is enabled: the partition is mounted read-only at `/run/fieldimager/probe` (`ro,nosuid,nodev,noexec`, plus `noload` for ext4 so no journal is replayed), measured with `statvfs` and unmounted; if insufficient, reject. It is only probed when the label, file system and clean flag passed; otherwise the screen shows it as "not checked" rather than 0 B;
9. `setrw` on the disk and the partition, then mount `rw,nosuid,nodev,noexec,noatime` at `/run/fieldimager/target` (FR-006A); any failure puts both back to RO;
10. create the session directory `FI_<YYYYMMDD-HHMMSS>_<short-session>/` and test writing with a temporary file.

---

## 14. Imaging Engine

### 14.1 Pipeline

```text
 SOURCE (/dev/sdX, O_RDONLY)
        │ reader: 4 MiB blocks, posix_fadvise(SEQUENTIAL)
        ▼
  ┌───────────┐   bounded queue (8 blocks)   ┌──────────────┐
  │  Reader   │ ───────────────────────────▶ │   Hasher     │ SHA-256 (+MD5)
  │  thread   │                              │   thread     │
  └───────────┘                              └──────┬───────┘
     errors → sector-by-sector re-read              │ bounded queue
                                                    ▼
                                             ┌──────────────┐
                                             │  ImageSink   │
                                             │  RawSink     │→ <name>.dd  (fsync every 1 GiB)
                                             │  E01Sink     │→ ewfacquirestream stdin
                                             └──────────────┘
```

- `hashlib` releases the GIL on large blocks; the Pi 5's Cortex-A76 has ARMv8 crypto extensions, so SHA-256 is not the expected bottleneck.
- An `ACQ_CHECKPOINT` log entry every 5% and every 60 s: bytes, partial hash of the current block (not the total), speed, temperature.

### 14.2 `ImageSink` interface

```python
class ImageSink(Protocol):
    def open(self, session: Session, opts: AcquisitionOptions) -> None: ...
    def write(self, block: memoryview) -> None: ...
    def close(self) -> SinkResult: ...        # paths, size, exit code
    def abort(self) -> None: ...
    def verify(self, expected: Hashes) -> VerifyResult: ...
```

### 14.3 RawSink

Writes sequentially to `<name>.dd.part`; at the end it runs `fsync` and renames to `<name>.dd`. On abort/error it renames to `<name>.dd.INCOMPLETE`.

### 14.4 E01Sink

Command line (checked against `ewf-tools` 20140814, the version in Debian trixie):

```text
ewfacquirestream -t <target>/<name> -f encase6 -c <none|fast|best> -S <segment_bytes> \
  -P <logical_sector> -m fixed -M physical -d sha256 \
  -C "<case>" -E "<evidence>" -e "<examiner>" -D "<description>" -N "<notes>" -q
```

- `-B <size>` is **not** passed: with 20140814, a size that is not a multiple of the 32 KiB chunk produces an image that `ewfverify` rejects ("MD5 hash stored: N/A"). The tool reads to the end of `stdin` instead, and the daemon checks the byte count itself.
- Text fields are folded to ASCII before they are passed, because the tool stores header values in a single-byte code page.

- `stdin` receives the reader's stream; `stdout`/`stderr` are captured line by line and recorded (`E01_TOOL_OUTPUT`, sampled).
- Text fields are passed as separate arguments (no shell), limited to 256 characters and without control characters. The exact argument list is recorded in `E01_TOOL_STARTED`.
- Exit code ≠ 0 → `ACQUISITION_ERROR`; the last lines of output and the exit code are recorded in `E01_TOOL_OUTPUT` and `E01_TOOL_EXITED`.
- Verification with `ewfverify -d sha256 <name>.E01`: both the stored and the recomputed SHA-256 must equal the hash computed while reading. RAW verification drops the page cache for the image file and reads it back.

### 14.5 Expected performance

| Scenario | Target (NFR-007) |
|---|---|
| RAW, USB 3 SSD → USB 3 SSD | ≥ 150 MB/s sustained |
| E01 `deflate:fast`, same pair | ≥ 60 MB/s sustained |
| USB 2 stick | limited by the media |

---

## 15. Auditing

### 15.1 Event format

JSON Lines (`audit_log.jsonl`), one event per line:

```json
{"seq":42,"ts":"2026-12-02T13:40:13.512-03:00","mono_ns":91233451200,"session":"01JE…","event":"SOURCE_STATE_CHECK","sev":"INFO","state":"ACQUIRING","port":"SOURCE","dev":"/dev/sda","id_path":"platform-xhci-hcd.0-usb-0:1:1.0","data":{"ro":true,"parts_ro":[true,true],"mounted":false,"holders":0},"prev":"9f2c…","hash":"c1d7…"}
```

- `session`: ULID.
- `sev`: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
- `ts`: ISO 8601 with milliseconds and offset; `mono_ns`: `CLOCK_MONOTONIC`.

### 15.2 Chaining

```text
genesis   = SHA256("FieldImager/audit/v1/" + session)
canon(e)  = JSON of e without the "hash" field, sorted keys, separators (",", ":"), UTF-8, ensure_ascii=false
hash(e_n) = SHA256( hex(prev_n) + canon(e_n) )      with prev_1 = genesis, prev_n = hash(e_{n-1})
```

- `fieldimager-verify-log audit_log.jsonl` verifies the chain, continuous sequence numbers and the reported final hash.
- `CRITICAL` events and state changes are written with an immediate `fsync`; others every 1 s.

### 15.3 Anchoring the end

To detect truncation, the hash of the last event (`SESSION_CLOSED`) is:

1. written to `audit_log.sha256` (together with the SHA-256 of the whole file);
2. printed in the PDF report;
3. shown on S7 in groups of 4 characters, with the first 16 highlighted for note-taking;
4. kept in the session's internal copy.

`audit_log.sha256` keeps the `sha256sum` format, so `sha256sum -c audit_log.sha256` works on any machine (the `#` lines are comments):

```text
# FieldImager audit anchor v1
# session 01JE5K…
# events 1234
# final_hash c1d79f2c…
3b0c4429…  audit_log.jsonl
```

`fieldimager-verify-log` uses the anchor next to the log by default, and `--expect-final <hex>` checks the prefix noted from S7. Exit codes: `0` VERIFIED, `1` INVALID, `2` usage or read error, `3` INCOMPLETE (chain intact, end not anchored or session not closed).

### 15.4 Event catalog (v1.0)

| Group | Events |
|---|---|
| System | `APP_START`, `DAEMON_START`, `UI_CONNECTED`, `UI_DISCONNECTED`, `SHUTDOWN_REQUESTED` |
| Session | `SESSION_OPENED`, `SESSION_CLOSED`, `SESSION_INTERRUPTED`, `STATE_CHANGED` |
| Integrity | `INTEGRITY_RESULT`, `INTEGRITY_REVALIDATED`, `INTEGRITY_FAILURE`, `SEAL_VERIFIED`, `SEAL_FAILURE`, `DEV_MODE_ACTIVE` |
| Pre-check | `PRECHECK_ITEM`, `PRECHECK_RESULT`, `CLOCK_CONFIRMED`, `USB_TOPOLOGY_MISMATCH`, `DESKTOP_MODE_ACTIVE` |
| Devices | `DEVICE_ADDED`, `DEVICE_REMOVED`, `DEVNODE_CHANGED`, `UNAUTHORIZED_PORT_DEVICE`, `SOURCE_REMOVED`, `PORT_LINK_USB2` |
| Protection | `RO_APPLIED`, `SOURCE_STATE_CHECK`, `SOURCE_STATE_SUMMARY`, `MOUNT_EVENT`, `SOURCE_RW_DETECTED`, `SOURCE_MOUNT_DETECTED`, `SOURCE_IDENTITY_CHANGED`, `SOURCE_HOLDER_DETECTED`, `PROTECTION_FAULT`, `FAULT_ACKNOWLEDGED` |
| TARGET | `TARGET_DETECTED`, `TARGET_LABEL_READ`, `TARGET_REJECTED`, `TARGET_FS_UNSUPPORTED`, `TARGET_FS_DIRTY`, `TARGET_REPAIR_STARTED`, `TARGET_REPAIRED`, `TARGET_REPAIR_FAILED`, `TARGET_INSUFFICIENT_SPACE`, `TARGET_RW_GRANTED`, `TARGET_MOUNTED`, `TARGET_EJECTED`, `TARGET_REMOVED_UNSAFE` |
| Acquisition | `ACQ_OPTIONS_SET`, `ACQ_STARTED`, `ACQ_CHECKPOINT`, `READ_ERROR_RANGE`, `WRITE_ERROR`, `E01_TOOL_STARTED`, `E01_TOOL_OUTPUT`, `E01_TOOL_EXITED`, `ACQ_FINISHED`, `ACQ_ABORTED`, `ACQ_ERROR` |
| Verification | `VERIFY_STARTED`, `VERIFY_RESULT` |
| Health | `HEALTH_SAMPLE`, `HEALTH_WARNING` |
| Admin | `ADMIN_LOGIN`, `ADMIN_LOGIN_FAILED`, `ADMIN_LOGOUT`, `PORTS_CALIBRATED`, `CONFIG_CHANGED`, `CLOCK_SET`, `WIFI_RADIO`, `WIFI_CONNECTED`, `UPDATE_CHECKED`, `UPDATE_STARTED` |
| Report | `REPORT_GENERATED`, `EXPORT_COPIED` |
| Simulation | `SIM_ACTION` |

The catalog has a single source of truth in `fieldimager/audit/events.py`; §15.4 is generated from it in CI.

---

## 16. Software integrity

### 16.1 Two levels

| Level | Covers | Signed/sealed by | Changes when |
|---|---|---|---|
| **Release baseline** | Release files and system configuration shipped by the project | Ed25519 release private key, off the device | Every release |
| **Device seal** | `fieldimager.toml`, `device.json`, package binaries (§16.2) | SHA-256 written to `/var/lib/fieldimager/seal.json` by the installer, the calibration wizard or `fieldimager-admin` | Only through installation, calibration or configuration in admin mode, always audited |

### 16.2 Manifest content

```json
{
  "schema": 1,
  "product": "FieldImager",
  "version": "1.0.0",
  "git_commit": "…",
  "created_at": "2026-12-20T18:00:00Z",
  "hash_alg": "sha256",
  "files": [
    {"path": "/opt/fieldimager/fieldimager/daemon/main.py", "sha256": "…", "mode": "0644"},
    {"path": "/etc/udev/rules.d/10-fieldimager-ro.rules", "sha256": "…", "mode": "0644"},
    {"path": "/etc/systemd/system/fieldimagerd.service", "sha256": "…", "mode": "0644"},
    {"path": "/etc/modprobe.d/fieldimager.conf", "sha256": "…", "mode": "0644"},
    {"path": "/etc/fieldimager/release-pubkey.pem", "sha256": "…", "mode": "0644"},
    {"path": "/usr/bin/ewfacquirestream", "sha256": "…", "mode": "0755", "package": "ewf-tools"}
  ],
  "packages": {"ewf-tools": "…", "python3-pyside6.qtquick": "…", "cage": "…"}
}
```

- Covered by the release manifest: all release code and QML, tools, systemd units, udev rule, `modprobe.d`, `tmpfiles.d`, PAM file, `/usr/local/sbin` wrappers and the public key. The table of what goes where is `fieldimager.integrity.layout`, shared by the installer, the manifest tool and the integrity service, so they cannot disagree. Directories owned by FieldImager (`/opt/fieldimager/lib`) are closed: an extra file there is `UNTRUSTED`.
- Package binaries (`ewfacquirestream`, `ewfverify`, `blockdev`, `blkid`, `mount`, `umount`, `fsck.exfat`, `e2fsck`, `cage`, `python3`) are pinned in the **device seal** at installation, not in the release manifest: their hashes depend on the exact Debian build on each device, which a release made off the device cannot know. A changed binary after installation is `UNTRUSTED` until an administrator reseals (`fieldimager-admin`, audited).
- System libraries are **not** hashed; their versions go in `packages` and are **compared and recorded** (difference = warning, not a block), so security `apt upgrade`s do not break the device.

### 16.3 Release process (off the device)

```text
approved tag vX.Y.Z
  → CI/release workstation: staging identical to the device's /opt
  → python3 -m fieldimager.tools.release manifest --version X.Y.Z → release/manifest.json
  → python3 -m fieldimager.tools.release sign --key <offline key> → release/manifest.sig
  → python3 -m fieldimager.tools.release verify (also run by install.sh)
  → commit "release: vX.Y.Z" + signed tag
```

The private key is **never** committed nor copied to the device (SR-009). `release/` only holds the manifest and its signature.

### 16.4 Boot

```text
fieldimager-integrity.service (oneshot)
  1. verifies manifest.sig with release-pubkey.pem
  2. computes SHA-256 and checks mode/owner of every manifest file
  3. checks seal.json against fieldimager.toml and device.json
  4. writes /run/fieldimager/integrity.json: TRUSTED | DEV | UNTRUSTED + details
fieldimagerd.service (Requires/After integrity)
  → reads the result, redoes 1–3 in memory, BOOT → PRECHECK or UNTRUSTED
fieldimager-ui.service (After fieldimagerd)
```

### 16.5 Development mode

`install.sh --dev` installs the current checkout without a signature. The installer writes a local manifest of what it installed (`/var/lib/fieldimager/manifest.local.json`) and the state is `DEV`:

- the integrity badge in the top bar reads "Dev build" (amber), never "Trusted" (no extra banner: Daniel asked to keep only the badge);
- acquisition allowed, but report and log are marked `"build":"DEV"` on every page;
- changes to files after installation are still detected (against the local manifest).

---

## 17. Session report and package

### 17.1 Layout on the TARGET

```text
FI_20261202-134013_01JE5K/
├── <name>.dd                     # or <name>.E01, .E02, …
├── audit_log.jsonl
├── audit_log.sha256
├── session_metadata.json
├── session_report.pdf
├── hashes.txt                    # sha256sum/md5sum format
└── software_baseline/
    ├── manifest.json
    └── manifest.sig
```

### 17.2 Report content

- **Identification:** session, case, evidence, operator, description, start/end, date/time confirmed by the operator, software version and mode, OS and kernel version, device model, baseline and seal status.
- **SOURCE:** physical port, model, serial, capacity (bytes and sectors), sector sizes, transport, initial/final nodes, partitions and file systems detected without mounting, RO state throughout the session, violations (yes/no).
- **TARGET:** physical port, model, serial, capacity, free space before/after, file system and label, validation, directory.
- **Acquisition:** format, compression, segments, E01 command line, size, duration, average speed, unreadable sectors (count and ranges), read hashes.
- **Verification:** method, computed hashes, result.
- **Health:** max temperature, undervoltage/throttling events.
- **Audit:** number of events, final chain hash, log file SHA-256, alerts, conclusion.
- **Footer:** usage notice (§4.4) and page number.

`session_metadata.json` holds the same data in structured form (versioned schema in `docs/schemas/session_metadata.v1.json`).

---

## 18. Operational security requirements

| ID | Requirement |
|---|---|
| SR-001 | The SOURCE is only opened with `O_RDONLY`; never `O_RDWR`/`O_WRONLY`/`SG_IO`. Checked by a static test (flag grep) and integration tests. |
| SR-002 | Acquisition is blocked if any `ro != 1` (disk or partition) at final validation. |
| SR-003 | When SOURCE and TARGET cannot be told apart, refuse. |
| SR-004 | RW enablement applies only to the TARGET disk and the authorized partition; never a global disable. |
| SR-004A | The label alone never authorizes writing. |
| SR-004B | No formatting, partitioning or labeling on the device. |
| SR-005 | Every RO/RW change is recorded. |
| SR-006 | The same media cannot be both SOURCE and TARGET. |
| SR-007 | No operation if the manifest signature is invalid or cannot be verified (except explicit DEV mode). |
| SR-008 | No acquisition if any manifest file differs. |
| SR-009 | Release private key off the device and out of the repository. |
| SR-010 | Installed files are owned by root and not writable by the `fieldimager` user. |
| SR-011 | Integrity re-verification before critical operations (FR-016). |
| SR-012 | The UI runs unprivileged, without `sudo`, without access to `/dev/sd*` (user not in the `disk` group). |
| SR-013 | The daemon validates state and arguments of every command; paths are built by the daemon. |
| SR-014 | No external process is called through a shell; arguments are always a list. |
| SR-015 | No network services exposed by default. SSH disabled after installation, unless `--keep-ssh` (remembered until `--no-ssh`). Wi-Fi only in admin mode, off otherwise (FR-025, CHK-016). |
| SR-016 | Admin PIN with scrypt and a 5 min lockout after 5 failures. |

---

## 19. Non-functional requirements

| ID | Requirement | Measure |
|---|---|---|
| NFR-001 | Touch-first | The whole flow without keyboard/mouse; targets ≥ 56 logical px |
| NFR-002 | Legibility | Text contrast ≥ 7:1; body text ≥ 18 logical px; hashes ≥ 16 px mono |
| NFR-003 | Startup | From boot to S1 in ≤ 45 s with NVMe, ≤ 75 s with microSD (including integrity) |
| NFR-004 | Resilience | Log preserved on error, abort, daemon crash and power loss (critical events with `fsync`) |
| NFR-005 | Determinism | SOURCE/TARGET by topology; safe failure without unambiguous correlation |
| NFR-006 | Observability | Every transition and failure with timestamp, severity and reason |
| NFR-007 | Performance | Targets in §14.5 |
| NFR-008 | Responsiveness | UI responds to touch in ≤ 100 ms during acquisition; the daemon handles commands in ≤ 200 ms |
| NFR-009 | Resolution | Works without clipping at 1280×800 (scale 1.0) and 1920×1200 (scale 1.5) |
| NFR-010 | Offline | Operates without network after installation; network only in admin mode, for updates (FR-025) |
| NFR-011 | Testability | Line coverage ≥ 85% in `audit`, `integrity`, `protection`, `devices`; full flow in simulation in CI |
| NFR-012 | Language | All repository content (code, comments, docs, commits) and the default UI are in English |

---

## 20. Repository, installation and updates

### 20.1 Repository layout

```text
FieldImager/
├── README.md
├── LICENSE                        # to be decided (§24)
├── pyproject.toml                 # metadata, ruff, pytest (no runtime pip deps)
├── docs/
│   ├── SDD.md                     # this document
│   ├── review/                    # spec reviews
│   ├── history/                   # previous versions (Portable Imager 0.1.5)
│   ├── ui/mockups.html            # visual reference
│   ├── adr/                       # one file per ADR
│   ├── schemas/                   # JSON Schemas (manifest, metadata, event)
│   └── traceability.md            # generated: requirement → test
├── src/fieldimager/
│   ├── core/  daemon/  devices/  protection/  imaging/
│   ├── audit/  report/  integrity/  health/  sim/  tools/
│   └── ui/
│       ├── app.py
│       ├── models/
│       ├── qml/  (Main.qml, screens/, components/, theme/Theme.qml)
│       └── i18n/ (fieldimager_pt_BR.ts)
├── system/
│   ├── udev/10-fieldimager-ro.rules
│   ├── systemd/fieldimager-integrity.service
│   ├── systemd/fieldimagerd.service
│   ├── systemd/fieldimager-ui.service
│   ├── modprobe.d/fieldimager.conf
│   ├── packages.txt
│   ├── forbidden-packages.txt
│   └── fieldimager.toml.default
├── release/                       # manifest.json + manifest.sig for tags
├── keys/release-pubkey.pem        # PUBLIC key only
├── scripts/
│   ├── install.sh
│   ├── update.sh                  # installed as /usr/local/sbin/fieldimager-update
│   ├── uninstall.sh
│   └── dev-run.sh                 # runs daemon + UI in simulation mode on a PC
├── sim/scenarios/*.toml
└── tests/
    ├── unit/
    ├── integration/               # loop, scsi_debug (Linux, root, CI)
    ├── sim/                       # full flow in simulation
    └── hardware/                  # manual scripts on the Pi (checklists)
```

### 20.2 Installing on the Pi (via git)

Prerequisites: Raspberry Pi OS 64-bit (trixie), with desktop (like the reference device) or Lite, an admin user created, network only during installation.

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/devzeroo/FieldImager.git
cd FieldImager
git checkout v1.0.0            # always a release tag
sudo ./scripts/install.sh
sudo reboot
```

What `install.sh` does (idempotent; stops at the first error with a clear message):

1. Checks hardware (`/proc/device-tree/model` contains "Raspberry Pi 5"), OS (trixie, arm64) and that a release tag is checked out (or `--dev`).
2. `apt install` from `system/packages.txt`.
3. Verifies `release/manifest.sig` and every file of the checkout with `keys/release-pubkey.pem` (refuses unsigned, except `--dev`).
4. Purges the packages in `system/forbidden-packages.txt`, or masks their units when purging would remove others (§12.2); masks the `gvfs` volume monitors for every user.
5. Creates the `fieldimager` user (no password, no login shell, in `video`/`render`/`input`, not in `disk`/`sudo`/`adm`).
6. Copies the release to `/opt/fieldimager/lib` (root, `0755`/`0644`) and installs the rules, units, `modprobe.d`, `tmpfiles.d`, PAM file, wrappers, public key and default configuration; files left over from an earlier version are removed. The path of the clone is written to `/etc/fieldimager/source` for updates.
7. Converts the desktop image to kiosk: adds `systemd.gpt_auto=0` to `cmdline.txt` (keeping a backup), disables `lightdm` and `getty@tty1`, sets `multi-user.target` as default, reloads udev and unloads `sg`. Desktop packages stay installed; `sudo fieldimager-admin desktop-mode on` temporarily returns to the desktop for maintenance (recorded and flagged by CHK-015). The RTC battery charging line for `config.txt` is printed, not written, because it is only safe with a rechargeable cell.
8. Enables `fieldimager-integrity`, `fieldimagerd` and `fieldimager-ui`.
9. Asks for the admin PIN (twice) when none is set, writes the device seal and runs the integrity service once, showing the result.
10. Disables SSH at the end, unless `--keep-ssh`. `--dev` implies `--keep-ssh`, because a development device is maintained over the network. `--keep-ssh` and `--no-ssh` are remembered in `/etc/fieldimager/keep-ssh`, so a later update (also from the touch screen) keeps the administrator's choice.

Administration after installation (root, every change resealed and written to `/var/lib/fieldimager/admin.log`):

```text
sudo fieldimager-admin status                     # integrity, calibration, services
sudo fieldimager-admin set-pin                    # asks twice
sudo fieldimager-admin desktop-mode on|off|status # CHK-015 while on
sudo fieldimager-admin reset-calibration          # next boot opens the wizard
```

On first boot, without a calibrated `device.json`, the device opens straight into the calibration wizard (after the PIN). The wizard does not watch for new devices: the operator plugs one stick into the port and taps **Capture SOURCE** (then **Capture TARGET** for the other port), and the screen says so. A stick that links at USB 2 speed on a USB 3 port only gets a warning, because both sysfs paths of the connector are recorded (FR-001A).

### 20.3 Updates

```bash
sudo fieldimager-update v1.0.1
```

`git fetch --tags` in the source clone, checkout of the tag, signature verification, reinstall, integrity service check, reboot. Calibration and PIN are kept (the seal is recreated and `CONFIG_CHANGED` is recorded on the next boot). No automatic updates. The same script runs from the admin screen over Wi-Fi (FR-025, FR-026).

### 20.4 Development on a PC

```bash
sudo apt install python3-pyside6.qtquick qml6-module-qtquick-controls …   # or: pip install PySide6-Essentials
./scripts/dev-run.sh                                  # happy path
./scripts/dev-run.sh sim/scenarios/untrusted.toml     # any other scenario
python -m fieldimager.tools.ui_preview --out build/ui-preview   # every screen as PNG
```

`dev-run.sh` starts the daemon and UI in simulation mode, as a regular user, with the socket in `$XDG_RUNTIME_DIR`. `ui_preview` drives the real daemon controller through every flow and renders each screen offscreen from the resulting snapshots.

---

## 21. Test strategy

### 21.1 Levels

| Level | Where | Tools | Covers |
|---|---|---|---|
| Unit | CI (GitHub Actions, x86 and arm64) | `pytest` | hash chain, canonicalization, manifest, Ed25519, state machine (the whole §8.2 table), identity, `mountinfo`/sysfs parsing with fixtures, file names, option validation |
| Simulation | CI | `pytest` + `sim` backend + PySide6 `QtTest` | full flow, failure scenarios, socket protocol, headless UI (`QT_QPA_PLATFORM=offscreen`) |
| Linux integration | CI with root (self-hosted runner or VM) | `loop`, `scsi_debug`, `ewf-tools` | real kernel RO, mounts, holder detection, real RAW/E01, verification |
| Hardware | Real Pi 5, manual with a script | `tests/hardware/*.md` | physical ports, calibration, power, temperature, touch, speed |

### 21.2 Mandatory cases (inherited and new)

- Plug in SOURCE / TARGET; swap ports; TARGET before SOURCE.
- The same stick labeled `TargetMedia` on SOURCE: stays RO and is SOURCE.
- TARGET without label, different label (`targetmedia`, with a space), two partitions with the label, FAT32, NTFS, dirty file system, no space.
- Unplug SOURCE before and during acquisition; unplug TARGET during.
- Mount the SOURCE manually during acquisition → `SESSION_COMPROMISED`.
- Manual `blockdev --setrw` on the SOURCE during acquisition → `SESSION_COMPROMISED`.
- Create a holder (loop/dm) on the SOURCE → fault.
- Unreadable sectors (`scsi_debug` with `medium_error_start`) below and above the limit.
- E01 process killed with SIGKILL.
- Daemon killed during acquisition → session `INTERRUPTED`, files `.INCOMPLETE`.
- Tampered Python file; changed udev rule; different `ewfacquirestream`; manifest changed without re-signing; signature swapped; public key swapped → `UNTRUSTED`.
- `device.json` changed outside admin → `SEAL_FAILURE`.
- Log: change a line, remove an event, reorder, truncate the end (detected through anchoring).
- Reboot keeps calibration; plug order does not swap roles; calibrated port missing → `TOPOLOGY_MISMATCH`.
- Device enumerated on the USB 2 path of a calibrated USB 3 connector → same role + `PORT_LINK_USB2`.
- Desktop maintenance mode left on → CHK-015 blocks.
- UX: the whole flow by touch only at 1280×800 and 1920×1200; error messages understood by an operator with no prior reading (test with 3 people).

### 21.3 Traceability

Every test declares `@pytest.mark.req("FR-006")`. CI generates `docs/traceability.md` and fails if any v1.0 "must" requirement has no test.

---

## 22. v1.0 acceptance criteria

v1.0 is done when, on the reference Pi 5:

1. the device boots straight into the UI, without the desktop;
2. installing from `git clone` + `install.sh` on the reference image works with no manual step other than the PIN;
3. integrity and seal are verified at boot and before critical operations; any tampering blocks;
4. the pre-check reports each CHK correctly;
5. SOURCE and TARGET are recognized by physical port, after a reboot and in any order;
6. the SOURCE stays `ro=1` (disk and partitions) throughout the normal flow;
7. any protection violation is detected within ≤ 2 s during acquisition, recorded and shown on X1;
8. a TARGET without `TargetMedia`, with an unsupported file system or without space stays RO with the reason shown;
9. RAW and E01 images of a 256 GB SSD are created and verified (`VERIFIED`);
10. speed meets the targets in §14.5;
11. simulated unreadable sectors are recorded and listed in the report;
12. the session package (§17.1) is written to the TARGET and the internal copy exists;
13. `fieldimager-verify-log` validates the chain and detects modification/removal/reordering/truncation;
14. the whole flow works by touch only at both NFR-009 resolutions;
15. the full flow passes in simulation in CI, with no gaps in the traceability matrix.

---

## 23. Architecture decisions (ADR)

Each ADR will have its own file in `docs/adr/`. Summary:

| ADR | Decision | Status |
|---|---|---|
| ADR-001 | SOURCE/TARGET defined by calibrated physical topology | Accepted |
| ADR-002 | All USB storage starts RO through udev; only the validated TARGET gets RW | Accepted |
| ADR-003 | Appliance as a Wayland kiosk with `cage`, full screen | Accepted |
| ADR-004 | JSONL log with SHA-256 chain and anchored final hash | Accepted |
| ADR-005 | E01 through `ewfacquirestream` wrapped in `ImageSink` | Accepted |
| ADR-006 | **Raspberry Pi 5 + Raspberry Pi OS 64-bit (trixie)**, current desktop image converted to kiosk, instead of Orange Pi + Ubuntu. Reason: available hardware, long-term support, two USB 3 ports on separate controllers, built-in RTC, documentation and kernel maintained by the foundation. | Accepted |
| ADR-007 | **Privilege separation**: root daemon + unprivileged UI over a Unix socket. Reason: the UI (Qt, QML, virtual keyboard) is the largest code surface and must not touch devices. | Proposed |
| ADR-008 | **In-house reader** feeding RAW and E01. Reason: identical progress, hashing and sector handling for both formats, without depending on `dd`/`ddrescue`. | Proposed |
| ADR-009 | **Qt Quick/QML** instead of Qt Widgets. Reason: GPU acceleration, native touch gestures and animations, clean split between visuals and logic. | Proposed |
| ADR-010 | **Release baseline + device seal** kept separate. Reason: calibration is local and cannot live in a manifest signed off the device. | Proposed |
| ADR-011 | **Dependencies from `apt` only**, no runtime `pip`. Reason: versions tracked by `dpkg`, offline operation, stable baseline. | Proposed |
| ADR-012 | **Installation from a signed git tag** with `install.sh` and an explicit `--dev` mode. | Proposed |
| ADR-013 | **No pause in v1.0**; abort only. | Proposed |
| ADR-014 | **TARGET writes only to files** on exFAT/ext4; no writes to the block device. | Proposed |
| ADR-015 | **English-only project**: code, docs, commits and default UI in English; pt-BR only as a UI translation. | Accepted |

---

## 24. Open questions

- [x] Display: RTK CX101 10.1" 1920×1200 landscape, HDMI, USB touch (measured 2026-11-28).
- [x] OS: keep the current Raspberry Pi OS with desktop, converted to kiosk with `cage` (decided 2026-11-29).
- [x] System storage: microSD 64 GB (NVMe optional in the future).
- [ ] Power supply: model unknown; `usb_max_current_enable=1` forced (risk R-HW-1).
- [ ] Fan/Active Cooler: to be installed later (risk R-HW-2).
- [ ] RTC battery: currently missing. Buy one? (official rechargeable model)
- [ ] Run calibration on the real Pi and record the actual `ID_PATH`/sysfs values here.
- [ ] Validate exact package names on trixie (`system/packages.txt`).
- [ ] Validate `ewfacquirestream` flags for the trixie version (§14.4).
- [ ] Repository license.
- [ ] Where the release private key lives (offline file, token, CI secret).
- [ ] Internal log retention policy (proposed default: keep the last 200 sessions or 2 GiB).
- [x] Language: English everywhere, UI default English, pt-BR optional (decided 2026-11-29).
- [x] E01 tool: `ewfacquirestream`.
- [x] Baseline: SHA-256 + Ed25519, private key off the device, pre-check through systemd.
- [x] Product name: FieldImager.
- [x] Platform: Raspberry Pi 5 16 GB.
- [x] Pause: out of v1.0 (ADR-013).
- [x] Behavior after `SESSION_COMPROMISED`: §8.3 R-5.
- [x] Check frequency: 2 s / 5 s (§7).
- [x] RAW tool: in-house reader (ADR-008).
- [x] Report: PDF through Qt + JSON.

---

## 25. v1.0 delivery plan

| Milestone | Content | Done when |
|---|---|---|
| M0 — Foundation | Repo layout, `pyproject`, CI, `core`, event catalog, Audit Engine, log verifier | Chain tests pass in CI |
| M1 — Simulation + UI | `sim` backend, daemon with state machine, socket protocol, QML UI with every screen over simulated data | Full flow navigable on a PC with `dev-run.sh` |
| M2 — Devices and protection | `devices`, `protection`, udev rule, hardening, tests with `loop`/`scsi_debug` | §21.2 protection cases pass in integration |
| M3 — Acquisition | Reader, hashing, RawSink, E01Sink, verification, unreadable sectors, report | RAW and E01 verified in integration |
| M4 — Integrity and installation | Manifest, signature, seal, integrity service, `install.sh` (including desktop conversion), `update.sh`, dev mode | Clean install on the Pi works; tampering blocks |

Status (draft.7): M0 to M4 are implemented. M2 and M3 are verified in CI on a real Linux kernel with loop devices (RO enforcement, violations, TARGET mount and eject, RAW and E01 with verification, a full session package). Not verifiable in CI and left to M5 on the Pi: exFAT (the CI kernel has no exFAT driver), the trixie package names in `system/packages.txt`, `cage` with PAM on `tty1`, the real USB topology and the power and fan readings.
| M5 — Hardware | Real calibration, health monitor, manual tests, UI tuning on the real display, performance measurement | §22 criteria met; signed `v1.0.0` tag |

---

## 26. Revision history

| Version | Date | Change |
|---|---|---|
| 1.0.0-draft.8 | 2026-11-29 | First calibration on the Pi (M5). §5.1: ports named by role, not by side; the reference Pi marks TARGET with a color. §20.2: the wizard captures on a tap, not on plug; USB 2 link on a USB 3 port is a warning. Daniel's requests after the first boot: FR-024 (time zone in the top bar, clock and zone changed with the PIN, `CLOCK_SET`), FR-025 (Wi-Fi only in admin mode, CHK-016, `WIFI_RADIO`, `WIFI_CONNECTED`; SR-015 and NFR-010 updated), FR-026 (update from the admin screen, `UPDATE_CHECKED`, `UPDATE_STARTED`); `clock` topic and new commands in §10.3. FR-001C/FR-005: 0-byte devices are shown with their reason instead of hidden. §9.3: visible "Admin" button on S1, admin login also from `PRECHECK`. FR-026: the repository is public, so updates need no token. §13: free space of a rejected volume shows "not checked". FR-006E: Repair file system for a `TargetMedia` volume that was not safely removed (`repair_target`, `TARGET_REPAIR_*`, `fsck.exfat`/`e2fsck` in the device seal). FR-001A: USB 2 link is a quiet note on S2 and S6, no pop-up. §16.5: the development banner is dropped; the "Dev build" badge stays. §16.3: first signed release v1.0.0, procedure in `docs/RELEASING.md`. §20.2: `--keep-ssh`/`--no-ssh` remembered for updates. |
| 1.0.0-draft.7 | 2026-11-29 | M2 to M4 implemented. §13: free space is read through a read-only probe mount before write is enabled; dirty flags defined. §14.4: `-B` dropped (ewf-tools 20140814 bug), ASCII header fields, tool output events, verification defined for RAW and E01. §16.2: package binaries pinned in the device seal instead of the release manifest; shared layout table; closed directories. §16.3: `fieldimager.tools.release`. §5.2: PDF writer without Qt, devices read without `pyudev`. §7: `admin_pin` stored as one string. §12.2: `forbidden-packages.txt` format and masking. §20.2: `--dev` implies `--keep-ssh`; `fieldimager-admin` commands. §5.1: root-item scaling. |
| 1.0.0-draft.6 | 2026-11-29 | M1 (simulation + UI). State machine additions found while implementing it (§8.2: removals in `READY_TO_ACQUIRE`, eject before acquisition, TARGET removed after completion, SOURCE removed during acquisition); R-4 resumes the interrupted log; R-6 one log per session with export to the TARGET; full topic list and `meta` in `hello`; `sim_*` commands; simulation band; screen notes in §9.3; root-item scaling instead of `QT_SCALE_FACTOR`; FR-022 describes what the M1 simulation does and does not do. |
| 1.0.0-draft.5 | 2026-11-29 | M0 started. Default TARGET label changed to `TargetMedia` (chosen by Daniel) because exFAT labels hold at most 11 characters (FR-006); added FR-023 (chained audit log) with the exit codes of `fieldimager-verify-log`. |
| 1.0.0-draft.4 | 2026-11-29 | Whole document translated to English (project rule, ADR-015, NFR-012). Added CHK-015 (desktop maintenance mode), `PORT_LINK_USB2` and `DESKTOP_MODE_ACTIVE` events. |
| 1.0.0-draft.3 | 2026-11-29 | Daniel's decisions: UI in English by default (pt-BR optional); keep the current Raspberry Pi OS with desktop, converted to kiosk (`udisks2`/`gvfs` masked when they cannot be removed); hardware risks recorded in §4.5 (power, cooler, RTC, desktop). |
| 1.0.0-draft.2 | 2026-11-29 | Real Pi inventory (§5.1.1): RTK CX101 display confirmed, touch on a USB 2 port, microSD boot, kernel 6.18, desktop installed, calibration with both sysfs paths of each USB 3 connector (FR-001A), CHK-012 flags forced `usb_max_current_enable`, CHK-013 detects the cooler. |
| 1.0.0-draft.1 | 2026-11-29 | Product renamed to **FieldImager**. Platform changed to Raspberry Pi 5 + Raspberry Pi OS (ADR-006). Full review ([review](review/2026-11-29-review-sdd-v0.1.5.md)): threat model; daemon/UI split (ADR-007); concrete udev mechanism and hardening (`sg` module, mdadm, LVM, udisks2); device identity; TARGET writes only to files, exFAT/ext4, space, eject; in-house read pipeline (ADR-008); verification defined; unreadable sectors; log canonicalization and anchoring; event catalog; baseline + seal (ADR-010); pre-check with power, temperature and clock; state machine with transition table; screen contracts and visual redesign; UI↔daemon protocol; repository layout; installation and updates via git; simulation mode; test plan and milestones. |
| 0.1.5 | 2026-09-14 | (Portable Imager) Physical USB port identity through `ID_PATH`/sysfs, calibration, boot validation, `USB_TOPOLOGY_MISMATCH`. |
| 0.1.4 | 2026-09-14 | Software Integrity Service: SHA-256, Ed25519, external private key, pre-check through systemd. |
| 0.1.3 | 2026-09-14 | `ewfacquirestream` as the E01 engine. |
| 0.1.2 | 2026-09-14 | TARGET authorization by the `DestinoForenseRW` label. |
| 0.1.1 | 2026-09-14 | 10.1" 1920×1200 landscape display. |
| 0.1.0 | 2026-09-14 | Initial structure. |
