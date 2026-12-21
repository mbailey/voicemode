#!/bin/bash
# Stop the "over" end-of-turn helper.
DIR="$(cd "$(dirname "$0")" && pwd)"
PIDFILE="$DIR/over_helper.pid"
PIDS="$( [[ -f "$PIDFILE" ]] && cat "$PIDFILE"; pgrep -f "$DIR/over_helper.py" || true)"
PIDS="$(echo "$PIDS" | sort -u | grep -v '^$' || true)"
if [[ -z "$PIDS" ]]; then echo "not running"; rm -f "$PIDFILE"; exit 0; fi
for p in $PIDS; do kill "$p" 2>/dev/null && echo "stopped pid $p"; done
rm -f "$PIDFILE"
