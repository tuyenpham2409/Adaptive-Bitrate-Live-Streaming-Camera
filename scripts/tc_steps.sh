#!/bin/bash
# Bandwidth step test: limit the Pi's outgoing rate (Pi -> browser) step by step.
# The limit is ALWAYS removed when the script ends. Ctrl+C stops the whole test.
# Usage: sudo ./tc_steps.sh [interface] [seconds_per_step]
#   e.g. sudo ./tc_steps.sh wlan0 60
# LAT sets the queue length of the limiter (default 400ms = what T15-T45 used; tail drop of a shallow queue can make TCP
# stall after a level change, a deeper one such as LAT=1000ms is closer to a real bottleneck): sudo LAT=1000ms ./tc_steps.sh
IF=${1:-wlan0}
STEP=${2:-60}
LAT=${LAT:-400ms}
RATES="none 5mbit 2500kbit 1200kbit 700kbit 1200kbit 2500kbit 5mbit none"   # never below ~500kbit: SSH uses the same link
LOG=tc_steps_$(date +%Y%m%d_%H%M%S).csv

cleanup() { tc qdisc del dev "$IF" root 2>/dev/null; echo "limit removed on $IF"; }
trap cleanup EXIT
trap 'echo "stopped by user"; exit 1' INT TERM HUP

[ "$(id -u)" -ne 0 ] && { echo "run with sudo"; exit 1; }
ip link show "$IF" >/dev/null 2>&1 || { echo "no interface $IF"; exit 1; }

echo "clock,rate" | tee "$LOG"
for r in $RATES; do
  if [ "$r" = none ]; then
    tc qdisc del dev "$IF" root 2>/dev/null
  else
    tc qdisc replace dev "$IF" root tbf rate "$r" burst 32kbit latency "$LAT"
  fi
  echo "$(date +%T),$r" | tee -a "$LOG"
  sleep "$STEP"
done
