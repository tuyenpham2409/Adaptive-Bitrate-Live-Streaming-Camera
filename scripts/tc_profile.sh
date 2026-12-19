#!/bin/bash
# Follow a bandwidth profile (a list of "seconds,rate_kbit", e.g. scripts/profiles/volatile_777.csv) on the Pi's outgoing link.
# The limit is ALWAYS removed when the script ends. Ctrl+C stops the whole test. Same limiter as tc_steps.sh (tbf, LAT default 400ms).
# Usage: sudo ./tc_profile.sh <interface> <profile.csv> [total_seconds]      writes tc_profile_<time>.csv (clock,rate) like tc_steps.sh
IF=${1:-wlan0}; PROF=${2:?profile csv}; LAT=${LAT:-400ms}
LOG=tc_profile_$(date +%Y%m%d_%H%M%S).csv
cleanup() { tc qdisc del dev "$IF" root 2>/dev/null; echo "limit removed on $IF"; }
trap cleanup EXIT
trap 'echo "stopped by user"; exit 1' INT TERM HUP
[ "$(id -u)" -ne 0 ] && { echo "run with sudo"; exit 1; }
ip link show "$IF" >/dev/null 2>&1 || { echo "no interface $IF"; exit 1; }
TOTAL=${3:-$(grep -m1 -o 'total [0-9]* s' "$PROF" | grep -o '[0-9]*')}
echo "clock,rate" | tee "$LOG"
START=$(date +%s.%N)
grep -v '^#' "$PROF" | while IFS=, read -r t r; do
  [ -z "$t" ] && continue
  wait=$(awk -v s="$START" -v t="$t" -v n="$(date +%s.%N)" 'BEGIN{w=s+t-n; if (w>0) print w; else print 0}')
  sleep "$wait"
  tc qdisc replace dev "$IF" root tbf rate "${r}kbit" burst 32kbit latency "$LAT"
  echo "$(date +%T),${r}kbit" | tee -a "$LOG"
done
wait=$(awk -v s="$START" -v t="$TOTAL" -v n="$(date +%s.%N)" 'BEGIN{w=s+t-n; if (w>0) print w; else print 0}')
sleep "$wait"
