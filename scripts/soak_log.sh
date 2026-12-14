#!/bin/bash
# Week 6 (WP2): long-run log of the GStreamer daemon from its own telemetry API.
# Writes the same columns as scripts/monitor.sh so tools/stability_report.py works unchanged
# (ffmpeg_* columns now hold the abrcam daemon process).
# Usage on the Pi:  ./scripts/soak_log.sh data/week6/pi/t32_soak_1h.csv 3600     (Ctrl+C stops early)
OUT=${1:-soak_$(date +%Y%m%d_%H%M%S).csv}
LIMIT=${2:-3600}
API=${API:-http://127.0.0.1:8080/api/telemetry}
mkdir -p "$(dirname "$OUT")"
echo "time,ffmpeg_cpu_pct_of_one_core,temp_c,throttled,mem_avail_mb,ffmpeg_rss_mb,shm_used_mb,nginx_conn,restarts,playlist_age_s" | tee "$OUT"
start=$(date +%s)
while [ $(( $(date +%s) - start )) -lt "$LIMIT" ]; do
  j=$(curl -s --max-time 1.5 "$API")
  if [ -z "$j" ]; then echo "$(date +%T),,,,,,,,," | tee -a "$OUT"; sleep 2; continue; fi
  python3 -c '
import json,sys,time
d=json.loads(sys.argv[1]); g=lambda k: "" if d.get(k) is None else d[k]
print(",".join(str(x) for x in [time.strftime("%H:%M:%S"),g("cpu_pct"),g("temp_c"),g("throttled"),g("mem_avail_mb"),
      g("rss_mb"),g("hls_ram_mb"),g("viewers"),g("restarts"),g("playlist_age_s")]))' "$j" | tee -a "$OUT"
  sleep 2
done
echo "done -> $OUT   (analyse: python3 tools/stability_report.py $OUT)"
