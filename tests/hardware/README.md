# M5 hardware test script (SDD §21.1, §21.2, §22)

Manual tests on the reference Raspberry Pi 5. Run them in order: later steps rely on the
calibration and media prepared in earlier ones. Write the result of every step in the table
at the end (copy it into the PR or issue that reports the run).

Commands below run on the Pi over SSH (a `--dev` install keeps SSH on) unless the step says
**touch**, which means on the display only.

## What to bring

| Item | Used for |
|---|---|
| 2 USB sticks you can erase (any size) | calibration, then SOURCE tests |
| 1 USB 3 SSD or fast stick, formatted on a PC as **exFAT** with label `TargetMedia` | TARGET |
| 1 stick formatted as **ext4** with label `TargetMedia` (optional) | ext4 TARGET |
| 1 stick formatted as **FAT32** labeled `TargetMedia`, and one labeled `targetmedia` | wrong file system / wrong label |
| A small source with known content (a 4 to 16 GB stick filled with files) | RAW and E01 |
| A 256 GB SSD (criterion 9), optional for the first run | full-size acquisition and speed |
| A PC with Python 3.11+ | checking the session package |

Format a TARGET on Linux with `sudo mkfs.exfat -L TargetMedia /dev/sdX1` (or
`sudo mkfs.ext4 -L TargetMedia /dev/sdX1`). On Windows, the label field of "Format" works
for exFAT.

## 0. Before installing

Write down the values the installer does not record, so a problem can be told apart from
the starting state:

```bash
cat /proc/device-tree/model; uname -r; . /etc/os-release; echo "$PRETTY_NAME"
vcgencmd get_throttled; vcgencmd measure_temp
lsblk -o NAME,TRAN,SIZE,RO,MOUNTPOINTS
```

## 1. Installation (criteria 1, 2)

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/devzeroo/FieldImager.git     # private repository: use a token
cd FieldImager && git checkout <branch under test>
sudo ./scripts/install.sh --dev 2>&1 | tee ~/fieldimager-install.log
```

| # | Check | Expected |
|---|---|---|
| 1.1 | Installer output | Reaches `10/10`, asks for the PIN twice, ends with `DEV` from the integrity check |
| 1.2 | Any package missing in step 2 | **Record the exact apt error.** The PySide6 and QML package names in `system/packages.txt` are not yet verified on trixie |
| 1.3 | `sudo fieldimager-admin status` | Integrity `DEV`, PIN set, not calibrated, three services enabled |
| 1.4 | `sudo reboot` | No desktop. FieldImager screen on the display, DEV banner, then the calibration wizard after the PIN |
| 1.5 | If the screen stays black | `journalctl -b -u fieldimager-ui -u fieldimagerd -u fieldimager-integrity --no-pager \| tail -100`; recover with `sudo fieldimager-admin desktop-mode on` |

## 2. Calibration (FR-001A, criterion 5)

**touch**: follow the wizard. It asks for a stick in the SOURCE port, then in the TARGET port.
Use the two blue USB 3 ports, one stick each, with nothing else plugged into USB except the
touch controller.

| # | Check | Expected |
|---|---|---|
| 2.1 | Wizard | Shows the port and its link speed (`USB 3 · 5 Gbps`) for each stick, then saves |
| 2.2 | `sudo cat /etc/fieldimager/device.json` | Both ports with `usb3` and `usb2` sysfs paths |
| 2.3 | Plug a stick into a USB 2 (black) port during the wizard | Rejected: a USB 2-only port cannot be calibrated |
| 2.4 | Reboot with both sticks in place, then swap them | Roles follow the physical port, not the plug order |
| 2.5 | Unplug everything and reboot | Pre-check passes (calibrated ports are present even when empty) |

## 3. Pre-check (FR-019, criterion 4)

| # | Check | Expected |
|---|---|---|
| 3.1 | Pre-check screen after boot | Every CHK listed. Note any that fail and their text |
| 3.2 | Power (CHK about the supply) | Shows whether a 5 A supply was negotiated. With another supply it warns |
| 3.3 | No cooler fitted | Temperature and fan check warns once the Pi is warm (expected until the fan is fitted) |
| 3.4 | `sudo fieldimager-admin desktop-mode on`, reboot | CHK-015 blocks acquisition. `desktop-mode off` and reboot clears it |

## 4. SOURCE protection (FR-002 to FR-004, SR-002, criteria 6, 7)

Plug the known-content stick into SOURCE.

```bash
lsblk -o NAME,RO,MOUNTPOINTS /dev/sda      # use the SOURCE node
sudo blockdev --getro /dev/sda /dev/sda1
```

| # | Check | Expected |
|---|---|---|
| 4.1 | `RO` column and `--getro` | `1` on the disk and every partition, nothing mounted |
| 4.2 | Stick labeled `TargetMedia` on SOURCE | Still SOURCE, still RO |
| 4.3 | During an acquisition: `sudo blockdev --setrw /dev/sda` | Within 2 s: `SESSION_COMPROMISED`, screen X1 |
| 4.4 | During an acquisition: `sudo mount -o ro /dev/sda1 /mnt` | Within 2 s: `SESSION_COMPROMISED`. Then `sudo umount /mnt` |
| 4.5 | Unplug SOURCE during an acquisition | Session fails, files end in `.INCOMPLETE` |
| 4.6 | Stick in a black USB 2 port or behind a hub | Shown as OTHER, not usable, and still RO |

## 5. TARGET validation (FR-005 to FR-006D, criterion 8)

| # | Media on TARGET | Expected |
|---|---|---|
| 5.1 | exFAT `TargetMedia` | Accepted, free space shown |
| 5.2 | ext4 `TargetMedia` | Accepted |
| 5.3 | `targetmedia` (lower case) | Rejected, stays RO, reason shown |
| 5.4 | FAT32 `TargetMedia` | Rejected: file system not allowed |
| 5.5 | exFAT `TargetMedia` removed without "eject" on a PC (dirty) | Rejected with "Check and repair it on another computer" |
| 5.6 | TARGET smaller than the SOURCE | Rejected: not enough space |
| 5.7 | After a session: Eject | Unmounted, `blockdev --getro` back to `1`, safe to unplug |

## 6. Acquisition and verification (FR-007 to FR-012, criteria 9, 11, 12)

**touch**: run one RAW session and one E01 session from the known-content stick to the exFAT
TARGET, with case and evidence fields filled in.

| # | Check | Expected |
|---|---|---|
| 6.1 | Progress screen | Speed, elapsed and remaining time move; temperature shown |
| 6.2 | End | `VERIFIED`, SHA-256 shown |
| 6.3 | Abort in the middle | Files end in `.INCOMPLETE`, session marked aborted |
| 6.4 | Kill the daemon mid-acquisition: `sudo systemctl kill -s KILL fieldimagerd` | After restart, the session is `INTERRUPTED` |
| 6.5 | Internal copy | `sudo ls /var/lib/fieldimager/sessions/` holds the session log |

Check the package on a PC (criteria 12, 13):

```bash
cd /media/<TARGET>/FI_<date>_<id>/
ls                                  # image, audit_log.jsonl, audit_log.sha256, session_metadata.json,
                                    # session_report.pdf, hashes.txt, software_baseline/
sha256sum -c hashes.txt             # RAW: the image matches
ewfverify -d sha256 *.E01           # E01: stored and calculated hashes match
PYTHONPATH=<clone>/src python3 -m fieldimager.tools.verify_log audit_log.jsonl   # exit 0
```

Edit one character in a copy of `audit_log.jsonl` and run the verifier again: it must exit `1`.

## 7. Integrity (FR-013 to FR-018, criterion 3)

| # | Change, then reboot | Expected |
|---|---|---|
| 7.1 | `echo '#' \| sudo tee -a /opt/fieldimager/lib/fieldimager/core/ids.py` | `UNTRUSTED`, acquisition blocked |
| 7.2 | Repair with `sudo ./scripts/install.sh --dev --no-pin` from the clone | Back to `DEV` |
| 7.3 | `sudo touch /opt/fieldimager/lib/fieldimager/extra.py` | `UNTRUSTED` (extra file in a closed directory) |
| 7.4 | Edit `/etc/fieldimager/fieldimager.toml` by hand | `UNTRUSTED`: "The device configuration changed outside admin mode", `SEAL_FAILURE` in the log |

Repair after each step with the reinstall in 7.2 (and `sudo rm` the extra file for 7.3).

## 8. Performance and display (NFR-007, NFR-009, criteria 10, 14)

| # | Check | Expected |
|---|---|---|
| 8.1 | RAW, USB 3 SSD to USB 3 SSD, average speed in the report | ≥ 150 MB/s |
| 8.2 | E01 `deflate:fast`, same pair | ≥ 60 MB/s |
| 8.3 | Temperature at the end of 8.1 (no cooler) | Write it down; throttling shows in the report health section |
| 8.4 | Whole flow by touch only, including the on-screen keyboard | No step needs SSH or a keyboard |
| 8.5 | Text size and touch targets on the 10.1" display | Readable at arm's length; note anything too small |

## 9. Clock, Wi-Fi and update (FR-024 to FR-026)

| # | Check | Expected |
|---|---|---|
| 9.1 | Top bar | Time and `GMT-3` next to it |
| 9.2 | **touch**: tap the clock on the pre-check screen, change the time zone, PIN | New offset in the top bar; `CLOCK_SET` in the session log; `timedatectl` shows the zone |
| 9.3 | Same, change the time by 5 minutes | `timedatectl` shows the new time and `NTP service: inactive` |
| 9.4 | Tap the clock during an acquisition | Refused ("when no acquisition is in progress") |
| 9.5 | **touch**: admin → Wi-Fi → Turn on and scan, pick the network, password | Connected, address shown; `WIFI_CONNECTED` without the password |
| 9.6 | Admin → Check for updates (token saved as in the README) | Lists the branch head on a DEV build, or "Up to date" |
| 9.7 | Install the update | Last lines shown, the device restarts on the new commit, PIN and calibration kept |
| 9.8 | Release build only: exit admin | `nmcli radio wifi` says `disabled`; CHK-016 OK |

## Results

| Step | Result (pass / fail / skipped) | Notes |
|---|---|---|
| 1.1 | | |
| 1.2 | | |
| … | | |

Attach `~/fieldimager-install.log`, the output of `sudo fieldimager-admin status` and, for
any failure, `journalctl -b -u fieldimagerd --no-pager | tail -200`.
