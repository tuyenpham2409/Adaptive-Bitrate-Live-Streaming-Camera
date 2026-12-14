#!/bin/bash
# Week 6 (WP1, test T31): measured rate on the wire of every rendition = segment bytes / segment time.
# Compares the board with the SystemC v4 prediction (results/week6/systemc_v4.csv).
# Usage on the Pi:  ./scripts/seg_rates.sh [seconds=60] > data/week6/pi/t31_seg_rates.csv
DUR=${1:-60}; HLS=${HLS_DIR:-/dev/shm/hls}
declare -A seen
echo "rendition,segment,bytes,duration_s,kbps"
end=$(( $(date +%s) + DUR ))
while [ "$(date +%s)" -lt "$end" ]; do
  for pl in "$HLS"/*/stream.m3u8; do
    r=$(basename "$(dirname "$pl")")
    # #EXTINF:<dur>, followed by the segment name; skip the newest one (may still be written)
    awk '/^#EXTINF/{split($0,a,/[:,]/); d=a[2]; next} /^seg/{print d" "$0}' "$pl" | head -n -1 |
    while read -r d s; do
      k="$r/$s"; [ -n "${seen[$k]}" ] && continue
      f="$HLS/$r/$s"; [ -f "$f" ] || continue
      b=$(stat -c %s "$f"); echo "$r,$s,$b,$d,$(awk -v b="$b" -v d="$d" 'BEGIN{printf "%.1f", b*8/d/1000}')"
      echo "$k" >> /tmp/.seg_seen_$$
    done
    [ -f /tmp/.seg_seen_$$ ] && while read -r k; do seen[$k]=1; done < /tmp/.seg_seen_$$ && rm -f /tmp/.seg_seen_$$
  done
  sleep 2
done
