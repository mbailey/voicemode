#!/bin/bash
# Start the "over" end-of-turn helper in the background.
# Usage: ./run.sh [--dry-run]
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PIDFILE="$DIR/over_helper.pid"
if [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "already running (pid $(cat "$PIDFILE"))"; exit 0
fi
VM_PY="$HOME/.local/share/uv/tools/voice-mode/bin/python"
if [[ -x "$VM_PY" ]] && "$VM_PY" -c "import sounddevice, webrtcvad, numpy" 2>/dev/null; then
  CMD=("$VM_PY" "$DIR/over_helper.py")
else
  CMD=(uv run --quiet --script "$DIR/over_helper.py")   # inline deps in the script header
fi
nohup "${CMD[@]}" "$@" >>"$DIR/over_helper.out" 2>&1 &
echo $! >"$PIDFILE"
sleep 1
if kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "started (pid $(cat "$PIDFILE")); log: $DIR/over_helper.log"
else
  echo "failed to start; see $DIR/over_helper.out and $DIR/over_helper.log"; rm -f "$PIDFILE"; exit 1
fi
