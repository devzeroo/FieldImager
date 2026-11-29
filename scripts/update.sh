#!/usr/bin/env bash
# FieldImager update (SDD 20.3), installed as /usr/local/sbin/fieldimager-update.
#
#   sudo fieldimager-update v1.0.1          # a signed release tag
#   sudo fieldimager-update --dev [REF]     # DEV build of a branch or commit (default: current branch)
#
# Fetches the source clone used at installation, checks out the tag (or ref), reinstalls
# and reboots. Calibration and PIN are kept.
set -euo pipefail
die() { echo "fieldimager-update: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run it with sudo"
REPO="$(cat /etc/fieldimager/source 2>/dev/null || true)"
[ -d "$REPO/.git" ] || die "the source clone recorded in /etc/fieldimager/source is missing"
owner="$(stat -c %U "$REPO")"
git_as_owner() { sudo -u "$owner" git -C "$REPO" "$@"; }

if [ "${1:-}" = "--dev" ]; then
  ref="${2:-}"
  git_as_owner fetch --tags origin
  if [ -n "$ref" ]; then git_as_owner checkout "$ref"; fi
  if git_as_owner symbolic-ref -q HEAD >/dev/null; then git_as_owner pull --ff-only; fi
  "$REPO/scripts/install.sh" --dev --no-pin
else
  tag="${1:-}"
  [ -n "$tag" ] || die "usage: fieldimager-update vX.Y.Z | --dev [REF]"
  git_as_owner fetch --tags origin
  git_as_owner checkout "refs/tags/$tag"
  "$REPO/scripts/install.sh" --no-pin
fi
echo "Rebooting in 5 s (Ctrl+C to cancel)..."
sleep 5
systemctl reboot
