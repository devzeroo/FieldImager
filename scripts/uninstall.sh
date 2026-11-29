#!/usr/bin/env bash
# Remove FieldImager and give the desktop back (SDD 20). Session logs in
# /var/lib/fieldimager are kept unless --purge is given.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "uninstall.sh: run it with sudo" >&2; exit 1; }
PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1
systemctl disable --now fieldimager-ui.service fieldimagerd.service fieldimager-integrity.service 2>/dev/null || true
rm -f /etc/systemd/system/fieldimager-ui.service /etc/systemd/system/fieldimagerd.service \
      /etc/systemd/system/fieldimager-integrity.service \
      /etc/udev/rules.d/10-fieldimager-ro.rules /etc/modprobe.d/fieldimager.conf \
      /etc/tmpfiles.d/fieldimager.conf /etc/pam.d/fieldimager-ui \
      /usr/local/sbin/fieldimager-admin /usr/local/sbin/fieldimager-update \
      /usr/local/bin/fieldimager-verify-log
rm -rf /opt/fieldimager
systemctl daemon-reload
udevadm control --reload
systemctl unmask udisks2.service 2>/dev/null || true
systemctl enable getty@tty1.service 2>/dev/null || true
if systemctl list-unit-files lightdm.service | grep -q lightdm; then
  systemctl enable lightdm.service
  systemctl set-default graphical.target
fi
if [ "$PURGE" -eq 1 ]; then
  rm -rf /etc/fieldimager /var/lib/fieldimager
  userdel -r fieldimager 2>/dev/null || true
fi
echo "FieldImager removed. Reboot to get the desktop back."
