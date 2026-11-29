#!/usr/bin/env bash
# FieldImager installer for the Raspberry Pi 5 (SDD 20.2).
#
#   sudo ./scripts/install.sh            # a signed release tag (git checkout vX.Y.Z first)
#   sudo ./scripts/install.sh --dev      # the current checkout, unsigned (DEV build)
#
# Options: --dev (implies --keep-ssh), --keep-ssh, --no-ssh, --no-pin (set it later with
# 'sudo fieldimager-admin set-pin'). --keep-ssh and --no-ssh are remembered in
# /etc/fieldimager/keep-ssh, so later updates (also from the touch screen) keep the choice.
# Idempotent: run it again to repair or update.
# Stops at the first error with a message.
set -euo pipefail

DEV=0
KEEP_SSH=0
SSH_CHOICE=""   # keep, off, or empty: follow the remembered choice
ASK_PIN=1
for arg in "$@"; do
  case "$arg" in
    --dev) DEV=1; KEEP_SSH=1 ;;
    --keep-ssh) SSH_CHOICE=keep ;;
    --no-ssh) SSH_CHOICE=off ;;
    --no-pin) ASK_PIN=0 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "install.sh: unknown option $arg" >&2; exit 2 ;;
  esac
done

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LIB=/opt/fieldimager/lib
die() { echo "install.sh: $*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$*"; }
installed_py() { PYTHONPATH="$LIB" PYTHONDONTWRITEBYTECODE=1 python3 -B -m "$@"; }
repo_py() { PYTHONPATH="$REPO/src" PYTHONDONTWRITEBYTECODE=1 python3 -B -m "$@"; }
# The clone belongs to the user who made it, but this script runs as root. An interactive
# sudo passes SUDO_UID, which git accepts; the touch-screen update runs from systemd with
# none, and git then refuses the clone as "dubious ownership". Trust this one clone.
repo_git() { git -c safe.directory="$REPO" -C "$REPO" "$@"; }
listed() { sed -e 's/#.*//' -e '/^[[:space:]]*$/d' "$1"; }

[ "$(id -u)" -eq 0 ] || die "run it with sudo"
[ -f "$REPO/src/fieldimager/__init__.py" ] || die "run it from a FieldImager checkout"

step "1/10 Checking the hardware and the system"
model="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || true)"
[[ "$model" == *"Raspberry Pi 5"* ]] || die "this is not a Raspberry Pi 5 (found: ${model:-unknown})"
# shellcheck disable=SC1091
. /etc/os-release
[ "${VERSION_CODENAME:-}" = "trixie" ] || die "needs Raspberry Pi OS trixie (found ${VERSION_CODENAME:-unknown})"
[ "$(dpkg --print-architecture)" = "arm64" ] || die "needs the 64-bit OS (arm64)"
if [ "$DEV" -eq 0 ]; then
  TAG="$(repo_git describe --exact-match --tags)" \
    || die "not on a release tag: 'git checkout vX.Y.Z' first, or use --dev (git error above)"
  echo "   release $TAG"
else
  echo "   DEV build of $(repo_git rev-parse --short HEAD 2>/dev/null || echo 'unknown commit')"
fi
echo "   $model, $PRETTY_NAME"

step "2/10 Installing packages"
mapfile -t PACKAGES < <(listed "$REPO/system/packages.txt")
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${PACKAGES[@]}"

step "3/10 Verifying the release signature"
if [ "$DEV" -eq 0 ]; then
  repo_py fieldimager.tools.release verify --repo "$REPO" || die "the release signature check failed"
else
  echo "   skipped (--dev): the build will be marked DEV everywhere"
fi

step "4/10 Removing or masking forbidden packages (SDD 12.2)"
while read -r pkg units; do
  dpkg-query -W -f '${Status}' "$pkg" 2>/dev/null | grep -q "ok installed" || continue
  others="$(apt-get -s purge "$pkg" 2>/dev/null </dev/null | awk '/^Purg /{print $2}' | grep -vx "$pkg" || true)"
  if [ -z "$others" ]; then
    echo "   purging $pkg"
    DEBIAN_FRONTEND=noninteractive apt-get purge -y "$pkg" </dev/null
  elif [ -n "$units" ]; then
    echo "   masking $pkg (purging it would also remove: $(echo "$others" | tr '\n' ' ' | cut -c1-120))"
    for unit in $units; do
      systemctl stop "$unit" </dev/null 2>/dev/null || true
      systemctl mask "$unit" </dev/null
    done
  else
    die "$pkg must be removed, but that would also remove: $others"
  fi
done < <(listed "$REPO/system/forbidden-packages.txt")
# Desktop volume monitors (gvfs) are per-user services: mask them for every user.
for unit in gvfs-udisks2-volume-monitor.service gvfs-gphoto2-volume-monitor.service \
            gvfs-mtp-volume-monitor.service gvfs-afc-volume-monitor.service; do
  if [ -e "/usr/lib/systemd/user/$unit" ]; then systemctl --global mask "$unit"; fi
done

step "5/10 Creating the unprivileged UI user"
if ! id fieldimager >/dev/null 2>&1; then
  useradd --system --user-group --create-home --home-dir /var/lib/fieldimager-ui \
          --shell /usr/sbin/nologin fieldimager
fi
for group in video render input; do
  if getent group "$group" >/dev/null; then usermod -aG "$group" fieldimager; fi
done
for group in disk sudo adm; do gpasswd -d fieldimager "$group" >/dev/null 2>&1 || true; done

step "6/10 Installing FieldImager files"
repo_py fieldimager.tools.deploy files --repo "$REPO"
install -d -m 0755 /opt/fieldimager/release
if [ "$DEV" -eq 0 ]; then
  install -m 0644 "$REPO/release/manifest.json" "$REPO/release/manifest.sig" /opt/fieldimager/release/
  rm -f /var/lib/fieldimager/manifest.local.json
else
  rm -f /opt/fieldimager/release/manifest.json /opt/fieldimager/release/manifest.sig
fi
echo "$REPO" > /etc/fieldimager/source
chmod 0644 /etc/fieldimager/source

step "7/10 Boot settings and kiosk mode"
repo_py fieldimager.tools.deploy boot
if systemctl list-unit-files lightdm.service >/dev/null 2>&1 \
   && systemctl list-unit-files lightdm.service | grep -q lightdm; then
  systemctl disable lightdm.service
  echo "   desktop disabled (maintenance: sudo fieldimager-admin desktop-mode on)"
fi
systemctl set-default multi-user.target
systemctl disable getty@tty1.service 2>/dev/null || true
systemd-tmpfiles --create /etc/tmpfiles.d/fieldimager.conf
udevadm control --reload
modprobe -r sg 2>/dev/null || true
if ! grep -q '^dtparam=rtc_bbat_vchg' /boot/firmware/config.txt 2>/dev/null; then
  echo "   note: with a rechargeable RTC battery fitted, add dtparam=rtc_bbat_vchg=3000000"
  echo "         to /boot/firmware/config.txt"
fi

step "8/10 Enabling the services"
systemctl daemon-reload
systemctl enable fieldimager-integrity.service fieldimagerd.service fieldimager-ui.service

step "9/10 Admin PIN and integrity baseline"
if [ "$DEV" -eq 1 ]; then
  installed_py fieldimager.integrity.service make-local --repo "$REPO"
fi
if [ "$ASK_PIN" -eq 1 ] && ! grep -q '"admin_pin"' /etc/fieldimager/device.json 2>/dev/null; then
  /usr/local/sbin/fieldimager-admin set-pin --no-restart
fi
installed_py fieldimager.integrity.service reseal
installed_py fieldimager.integrity.service check

step "10/10 Network services"
SSH_MARK=/etc/fieldimager/keep-ssh
case "$SSH_CHOICE" in
  keep) install -m 0644 /dev/null "$SSH_MARK"; KEEP_SSH=1 ;;
  off) rm -f "$SSH_MARK"; KEEP_SSH=0 ;;
  *) if [ -e "$SSH_MARK" ]; then KEEP_SSH=1; fi ;;
esac
if [ "$KEEP_SSH" -eq 0 ]; then
  systemctl disable --now ssh.service ssh.socket 2>/dev/null || true
  echo "   SSH disabled (SR-015). Reinstall with --keep-ssh to keep it."
else
  systemctl enable --now ssh.service 2>/dev/null || true
  echo "   SSH kept$([ -e "$SSH_MARK" ] && echo ' (remembered for updates; --no-ssh turns it off)')"
fi

printf '\nFieldImager is installed. Reboot to start the appliance: sudo reboot\n'
