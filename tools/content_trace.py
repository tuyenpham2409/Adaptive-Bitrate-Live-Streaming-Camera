#!/usr/bin/env python3
"""Trace of the content-aware bitrate on the Pi (stdlib only): once per new segment, the activity and state from /api/health and the
real size and duration of the newest segment of every rendition.  Usage: content_trace.py SECONDS > trace.csv
Columns: clock, activity_pct, state, target_<r> (kbit/s the controller last sent), <r>_kbps, <r>_dur_s for every rendition."""
import json, os, re, sys, time, urllib.request
HLS = os.environ.get("HLS_DIR", "/dev/shm/hls"); API = os.environ.get("API", "http://127.0.0.1:8080/api/health")
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
names = ["720p", "540p", "360p"]; seen = set(); t0 = time.time(); last = {}
print("clock,activity_pct,state," + ",".join(f"target_{n},{n}_kbps,{n}_dur_s" for n in names), flush=True)
while time.time() - t0 < dur:
    try:
        ca = json.load(urllib.request.urlopen(API, timeout=3))["content_aware"]
        new = False
        for n in names:
            txt = open(f"{HLS}/{n}/stream.m3u8").read()
            m = re.findall(r"#EXTINF:([\d.]+),\s*\n(seg\d+\.ts)", txt)
            if not m: continue
            d, seg = m[-1]
            if (n, seg) not in seen:
                seen.add((n, seg)); new = True
                last[n] = (os.path.getsize(f"{HLS}/{n}/{seg}") * 8 / 1000 / float(d), float(d))
        if new and len(last) == len(names):
            tg = ca.get("bitrate_kbps", {})
            print(time.strftime("%H:%M:%S") + f",{ca.get('activity_pct')},{ca.get('state')}," +
                  ",".join(f"{tg.get(n, '')},{last[n][0]:.0f},{last[n][1]:.3f}" for n in names), flush=True)
    except Exception as e:
        print("# " + str(e), file=sys.stderr)
    time.sleep(0.4)
