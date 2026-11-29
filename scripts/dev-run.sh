#!/usr/bin/env bash
# Run FieldImager on a development PC: the daemon in simulation and the touch UI.
#
#   scripts/dev-run.sh                       # happy path scenario
#   scripts/dev-run.sh sim/scenarios/untrusted.toml
#   SIZE=1920x1200 scripts/dev-run.sh        # the device's native resolution
#
# Needs Python 3.11+ and PySide6 (pip install PySide6-Essentials, or the apt
# packages listed in system/packages.txt). Nothing here needs root.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCENARIO="${1:-$ROOT/sim/scenarios/happy_path.toml}"
RUNTIME="${XDG_RUNTIME_DIR:-/tmp/fieldimager-$(id -u)}/fieldimager"
SOCKET="$RUNTIME/control.sock"
STATE="${STATE_DIR:-$HOME/.local/state/fieldimager-sim}"
PYTHON="${PYTHON:-python3}"

export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$RUNTIME" "$STATE"

"$PYTHON" -m fieldimager.daemon --sim "$SCENARIO" --socket "$SOCKET" --state-dir "$STATE" &
DAEMON=$!
trap 'kill "$DAEMON" 2>/dev/null; wait "$DAEMON" 2>/dev/null || true' EXIT INT TERM

for _ in $(seq 50); do
    [ -S "$SOCKET" ] && break
    if ! kill -0 "$DAEMON" 2>/dev/null; then
        echo "dev-run: the daemon exited; see the messages above" >&2
        exit 1
    fi
    sleep 0.1
done

echo "dev-run: daemon on $SOCKET, session logs in $STATE/sessions"
echo "dev-run: tap the yellow band for simulation controls; admin PIN is in the scenario file"
"$PYTHON" -m fieldimager.ui --socket "$SOCKET" --size "${SIZE:-1280x800}" "${@:2}"
