# Technical review of the "Portable Imager" SDD v0.1.5

> **Date:** 2026-11-29
> **Goal:** list the gaps, risks and improvements in v0.1.5 and define what goes into **FieldImager v1.0**.
> **Outcome:** the decisions in this review were folded into [`docs/SDD.md`](../SDD.md) (v1.0.0-draft series).

---

## 1. Executive summary

v0.1.5 is a good foundation: its principles (fail-closed, identity by physical port, RO by default, label as a second barrier, signed baseline, chained log) are right and well motivated. What it lacks before implementation can start is **concreteness**: many points are written as intent ("must check") without saying *how*, and some mechanisms have technical holes that become rework later if the design does not address them.

The seven most important points of this review:

1. **Separate privileges.** The UI must not run as root, yet in v0.1.5 it is the UI that "applies RO", "mounts the TARGET" and "runs ewfacquirestream". v1 adds a **privileged daemon** (`fieldimagerd`) that owns the state machine and the devices, and an **unprivileged UI** that only displays state and sends commands over a local socket.
2. **`blockdev --setro` does not cover everything.** The kernel RO flag blocks writes through the block layer but does **not** block SCSI commands sent through `SG_IO`/`/dev/sg*`, and it does not stop services such as **mdadm, LVM, udisks2 and fwupd** from acting on the disk at hotplug time. The spec needs an explicit list of removed/masked services and a udev RO rule applied as early as possible.
3. **Define the acquisition pipeline.** Recommendation: one reader (Python, `O_RDONLY`) reads the SOURCE, computes SHA-256/MD5 inline, tracks progress and handles unreadable sectors, then **hands the stream** to the RAW file or to `ewfacquirestream`'s `stdin`. Progress, hashing and error handling are then identical for RAW and E01.
4. **Define "verification".** The spec mentions a "final verification" without saying what it is. In v1: re-read the image written to the TARGET and compare its hash with the hash computed while reading (RAW: re-read the file; E01: `ewfverify`).
5. **Signed baseline vs. local configuration.** Port calibration produces a file specific to each device, which cannot be in the release's signed manifest. v1 separates the **release baseline** (signed off-device) from the **device seal** (hash of the local configuration, recorded and audited).
6. **Installing via git + signed baseline.** Cloning the repository must not mean "run whatever is in the clone". `install.sh` copies a release *tag* to `/opt/fieldimager` (root-owned, read-only) and only enables operational mode if the tag's manifest is signed. Local builds run in **development mode**, with a permanent on-screen warning and a flag in the report.
7. **Pi 5 hardware issues** the spec did not cover: USB power (600 mA limit without a 5 A supply), thermal throttling, clock without network (the RTC needs a battery), and text entry on touch (on-screen keyboard).

---

## 2. Strengths to keep

- Fail-closed as a cross-cutting principle, with named exception states.
- Identity by topology (`ID_PATH`/sysfs) with calibration and validation on every boot.
- The `DestinoForenseRW` label as a *second* barrier, never the only one (SR-004A).
- No formatting on the device (SR-004B): it greatly reduces the room for accidents.
- E01 through `ewfacquirestream` wrapped in an adapter (ADR-005).
- SHA-256 + Ed25519 baseline with the private key off the device.
- JSONL log with a hash chain.
- An honest "Known limitations" section. That is rare and should stay.

---

## 3. Gaps and risks, by severity

Legend: **[C]** critical (blocks v1 or compromises protection), **[H]** high, **[M]** medium, **[L]** low.

### 3.1 SOURCE protection

| # | Sev. | Problem | v1 recommendation |
|---|---|---|---|
| P1 | C | The RO flag (`BLKROSET`) only acts on the block layer. `SG_IO` on `/dev/sdX` and the `/dev/sg*` nodes let a root process send SCSI `WRITE` commands straight to the device. | Do not load the `sg` module (blacklist), no appliance process uses `SG_IO`, and record the limitation. The daemon only ever opens the SOURCE with `O_RDONLY`. |
| P2 | C | Services that react to hotplug can write to the disk before any check: `mdadm` (incremental assembly can update superblocks), LVM autoactivation, `udisks2` (automount), `fwupd`, `smartd`, `multipathd`, `bcache`. | A closed list of packages removed and services masked by `install.sh`, checked by the pre-check (CHK "forbidden services absent"). |
| P3 | H | The udev RO rule has no defined order. If it runs after another rule that opens the device, there is a window. | Rule `10-fieldimager-ro.rules` with `RUN+="blockdev --setro"` for **every** `sd*` with a USB parent, disk and partitions, before any other local rule. The daemon re-applies and checks the flag on every partition (`/sys/block/sdX/sdXN/ro`). |
| P4 | H | "Device identity has not changed" is undefined. | Identity = `ID_PATH` + `ID_SERIAL_SHORT` + size in sectors + logical sector size + model. A change in any field during the session is `SOURCE_IDENTITY_CHANGED` (protection fault). |
| P5 | M | Periodic check frequency is open. | udev events + `poll` on `/proc/self/mountinfo` (instant) and an active check every **2 s** during acquisition and **5 s** otherwise. One summary event per minute to keep the log small. |
| P6 | M | Behavior after `SESSION_COMPROMISED` is open. | Stop acquisition immediately, keep the partial image marked `.INCOMPLETE`, unmount the TARGET, require operator acknowledgment and record in the report that the session was compromised. There is no "continue". |
| P7 | L | HPA/DCO and hidden areas of disks behind USB-SATA bridges are not mentioned. | Record under Limitations; out of v1 scope. |

### 3.2 TARGET

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| T1 | H | It is undefined whether writing goes to the block device or to a file. The label is a *file system* attribute. | v1 writes **only to files**, inside the file system labeled `DestinoForenseRW`. Disk-to-disk cloning is out of scope. The TARGET block device stays RO; only the file system is mounted RW. |
| T2 | H | Accepted file systems are undefined. FAT32 has a 4 GiB file limit. | Accept **exFAT and ext4** in v1. FAT32, NTFS and others are rejected with an explicit reason. |
| T3 | H | "Enough space" is ambiguous for E01 (variable compression). | RAW: free ≥ SOURCE size + 64 MiB. E01: same rule (worst case, incompressible data). No "take the risk" mode. |
| T4 | M | Mounting and ejecting are not described. | Mount at `/run/fieldimager/target` with `rw,nosuid,nodev,noexec,noatime`. End of session: `sync`, unmount, and show "Safe to remove the target". |
| T5 | M | More than one partition with the label, or a label on a partition and a disk without a table. | Exactly **one** partition labeled `DestinoForenseRW`; zero or more than one is rejected. |

### 3.3 Acquisition and hashing

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| A1 | C | RAW tool undecided (`dd`/`ddrescue`/in-house). | **In-house reader** in the Imaging Engine: 4 MiB blocks, `O_RDONLY`, `posix_fadvise(SEQUENTIAL)`. Inline hashing. The same reader feeds `ewfacquirestream` through `stdin`. |
| A2 | C | "Final verification" undefined. | RAW: re-read the file on the TARGET and compare SHA-256. E01: `ewfverify` and comparison with the read hash. Optional: second SOURCE read (off by default; doubles the time). |
| A3 | H | No handling of unreadable sectors. | On a read error: retry sector by sector within the block, fill failing sectors with zeros, record each range as `bad_sectors` in the log and the report. The hash covers the delivered stream (with zeros), as common tools do. Configurable bad-sector limit before aborting. |
| A4 | M | Pause undecided. | **No pause in v1.** "Abort" only, confirmed by holding the button. Pause comes in v1.1. |
| A5 | M | E01 metadata undefined. | Map Case → `-C`, Evidence → `-E`, Examiner → `-e`, Description → `-D`, Notes → `-N`; format `-f encase6`; default compression `-c deflate:fast`; 2 GiB segments (`-S`). |
| A6 | L | Expected speed not recorded. | Reference: USB 3 ports on separate controllers in the Pi 5 (RP1) give ~300–400 MB/s per port; SHA-256 with ARMv8 extensions is not the bottleneck. Performance NFR: ≥ 150 MB/s for RAW with a USB 3 SSD. |

### 3.4 Software integrity and installation

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| I1 | C | Port configuration is local and differs per device, but the spec wants it in the signed baseline. | Separate the **release baseline** (signed off-device) from the **device seal** (`/etc/fieldimager/device.json` + SHA-256 recorded in `/var/lib/fieldimager/seal`, changed only by the calibration flow, always audited). The pre-check validates both. |
| I2 | C | Installing via git without a trust rule. | `install.sh` installs a **tag**, copies it to `/opt/fieldimager` as root, verifies `release/manifest.json` + `manifest.sig` with the public key. Without a valid signature, installation is refused, except with `--dev`. |
| I3 | H | The baseline threat model is not written down. An attacker with root can modify the verifier itself. | State it explicitly: the baseline detects accidental changes and changes by non-root users. It does not protect against a malicious root. Future mitigation: Pi 5 secure boot (key in OTP, irreversible) and a read-only rootfs. |
| I4 | H | What goes into the manifest is open. Hashing every system library is slow and breaks on every `apt upgrade`. | The manifest covers: app code, udev rules, systemd units, `modprobe.d`, public key, `ewfacquirestream`/`ewfverify`. System libraries go in as a **package version list** (`dpkg-query`) recorded in the session, without blocking. |
| I5 | M | Device update mechanism open. | `sudo fieldimager-update vX.Y.Z`: `git fetch`, tag checkout, signature check, reinstall, reboot. No automatic updates. |

### 3.5 Auditing

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| L1 | H | "SHA256(event + H1)" is ambiguous: how is the event serialized? | Canonical JSON (sorted keys, no whitespace, UTF-8, without the `event_hash` field). `event_hash = SHA256(prev_hash_hex ‖ canonical_json)`. Genesis hash = `SHA256("FieldImager/" + session_id)`. |
| L2 | H | A hash chain does **not** detect truncation of the end of the log. | Anchor the final hash in three places: the report, the completion screen (printed in groups of 4 for the operator to note) and an internal copy in `/var/lib/fieldimager/sessions/`. |
| L3 | M | A log kept only on the TARGET is lost if the TARGET fails. | Write the log to internal storage first (with `fsync` per critical event) and copy it to the TARGET at the end. |
| L4 | M | Log HMAC/signature open. | v1: chain + anchoring only. v1.1: per-device Ed25519 key signing `session_manifest.json`. |
| L5 | L | Timestamps without a reliable clock. | See H3. Also record monotonic time in each event. |

### 3.6 Raspberry Pi 5 hardware

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| H1 | H | With a regular supply, the Pi 5 limits all USB ports to 600 mA total. 2.5" HDDs and some SSDs do not spin up or disconnect mid-acquisition. | Require the official 27 W (5 V/5 A) supply. The pre-check reads the firmware current limit and `get_throttled`. Without 5 A: amber warning and a recommendation for a self-powered disk. |
| H2 | H | Long acquisitions heat the SoC; throttling lowers speed. | Require the Active Cooler. Monitor temperature and throttling during acquisition and record them in the log. |
| H3 | H | Without network the clock may be wrong; the Pi 5 has an RTC, but it only keeps time with a battery. | Require an RTC battery. The pre-check shows date/time and asks the operator to confirm; the confirmation and any reported offset go to the log. |
| H4 | H | Ports: the Pi 5 has 2× USB 3 (blue) and 2× USB 2. | SOURCE and TARGET on the **two USB 3** ports, which sit on different xHCI controllers in the RP1 (full bandwidth per port). Storage on USB 2 ports is ignored and kept RO ("unauthorized port"). Internal USB 2 ports can take a keyboard. |
| H5 | M | System storage on a microSD card suffers wear and corruption on power loss. | Recommended: NVMe through the M.2 HAT or a high-endurance SD card. Internal logs in `/var/lib/fieldimager` with `fsync`. |
| H6 | M | Display model and resolution unconfirmed. | UI laid out in logical units (1280×800 base) and scaled with `QT_SCALE_FACTOR`. Works at 1920×1200 (1.5×) and 1280×800 (1.0×). |

### 3.7 Interface

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| U1 | H | Text fields (case, operator, notes) with no keyboard on touch. | Qt Virtual Keyboard, plus: saved operator list, auto-generated file name, last case remembered. A USB keyboard on an internal USB 2 port as an alternative. |
| U2 | H | Widgets vs. QML undecided. | **PySide6 + Qt Quick (QML)**: GPU acceleration on the Pi 5, native gestures and animations, clean split between visuals (QML) and logic (Python). |
| U3 | M | UI language undefined. | UI in English by default, with Qt translation files (`.ts`) and pt-BR as a second language. Event codes in the log stay in English. |
| U4 | M | Missing screens: calibration, UNTRUSTED, topology mismatch, protection fault and safe eject. | Included in the redesign. |
| U5 | M | No way to start a new session or go back. | "New session" button on completion; "Back" on steps 2–4; removing the SOURCE before acquisition returns to step 2 without a fault. |
| U6 | L | Admin access in kiosk mode undefined. | Admin menu through a long press on the logo + PIN (Argon2/scrypt hash in `/etc/fieldimager`). Calibration and diagnostics live there. |

### 3.8 Process and engineering

| # | Sev. | Problem | Recommendation |
|---|---|---|---|
| E1 | H | No way to develop/test off the Pi. | **Simulation mode** (`FIELDIMAGER_SIM=1`): fake devices and file-backed images, the full UI on any PC. Integration tests with `loop` and `scsi_debug` on Linux. |
| E2 | M | Requirements not traceable to tests. | Every FR/SR/NFR with acceptance criteria and a test ID (`T-FR-007-01`). Matrix in `docs/traceability.md` generated by CI. |
| E3 | M | Internal API between modules undefined. | Versioned JSON protocol over a Unix socket between UI and daemon, specified in SDD v1.0 §10. |

---

## 4. Proposed v1.0 scope

**In v1.0**

1. Installation via git (`install.sh`) on Raspberry Pi OS 64-bit (Debian 13 "trixie"), kiosk with `cage`.
2. Integrity service (`ExecStartPre`), signed release baseline + device seal, development mode.
3. Privileged daemon + unprivileged QML UI.
4. Port calibration (admin with PIN) and topology validation at boot.
5. Full pre-check, including power, temperature, clock and forbidden services.
6. RO policy through udev, continuous checking, protection fault.
7. TARGET validation (port + distinct identity + label + exFAT/ext4 + space).
8. RAW (in-house reader) and E01 (`ewfacquirestream`) acquisition, SHA-256 mandatory, MD5 optional.
9. Unreadable sector handling.
10. Post-acquisition verification.
11. Chained, anchored JSONL log with an internal copy.
12. PDF report (generated by Qt itself) + `session_metadata.json` + `hashes.txt`.
13. Safe eject and new session.
14. Simulation mode and test suite.

**v1.1 or later**

- Pause/resume.
- Log signing with a device key.
- Segmented RAW and second SOURCE read on by default.
- Secure boot and read-only rootfs.
- Updates from the UI.
- Disk-to-disk cloning, single-partition images, multi-pass ddrescue.
- Languages other than English/pt-BR.

---

## 5. Questions and answers

| # | Question | Answer (2026-11-29) |
|---|---|---|
| 1 | Display model and resolution? | RTK CX101 10.1" 1920×1200 (measured on the device). |
| 2 | Raspberry Pi OS Lite 64-bit with `cage`? | Keep the Raspberry Pi OS with desktop already installed, converted to kiosk. |
| 3 | UI language? | English by default, pt-BR optional. The whole project is written in English. |
| 4 | System storage: SD or NVMe? | microSD 64 GB (measured). |
| 5 | Official 27 W supply and Active Cooler? | Supply plugged in, model unknown. Fan will be installed later. Both are recorded risks (SDD §4.5). |
| 6 | TARGET file systems: exFAT and ext4 enough? | No answer yet; the SDD keeps exFAT/ext4. |
| 7 | Repository license? | No answer yet; no license for now. `libewf` is LGPL, which does not constrain the choice because it is called as an external process. |
