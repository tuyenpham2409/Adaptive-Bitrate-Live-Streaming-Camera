#!/usr/bin/env python3
"""One headless HLS viewer for load (stdlib only): polls the media playlist of one rendition twice a second and downloads every new segment.

    python3 tools/hls_pull.py https://abr-cam.local/hls/ --rendition 720p --seconds 1800 --user admin --password-file ~/.config/abr-cam/web_login.txt

The password file may be the private login note (the line that starts with "Password"). Prints one summary line: segments, megabytes, errors, the slowest
download and the share of segments that took longer than their duration (a viewer that is late for many segments in a row would stall)."""
import argparse, base64, os, re, ssl, sys, time, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("base"); ap.add_argument("--rendition", default="720p"); ap.add_argument("--seconds", type=float, default=60)
ap.add_argument("--user", default="admin"); ap.add_argument("--password-file")
a = ap.parse_args()
pw = None
if a.password_file:
    pw = next((l.split(":", 1)[1].strip() for l in open(os.path.expanduser(a.password_file)) if re.match(r"\s*pass", l, re.I)), None)
hdr = {"Authorization": "Basic " + base64.b64encode(f"{a.user}:{pw}".encode()).decode()} if pw else {}
ctx = ssl._create_unverified_context(); base = a.base.rstrip("/") + "/"
def get(p):
    with urllib.request.urlopen(urllib.request.Request(base + p, headers=hdr), timeout=10, context=ctx) as r: return r.read()
seen = set(); n = size = err = late = 0; worst = 0.0; end = time.time() + a.seconds
while time.time() < end:
    try:
        pl = get(f"{a.rendition}/stream.m3u8").decode()
        for dur, seg in re.findall(r"#EXTINF:([\d.]+),\s*\n(seg\d+\.ts)", pl):
            if seg in seen: continue
            seen.add(seg); t = time.time(); b = get(f"{a.rendition}/{seg}"); dt = time.time() - t
            n += 1; size += len(b); worst = max(worst, dt); late += dt > float(dur)
    except Exception:
        err += 1
    time.sleep(0.5)
print(f"{a.rendition}: segments={n} MB={size/1e6:.1f} errors={err} slowest_download_s={worst:.2f} late={late} ({100*late/max(n,1):.1f} %) avg_Mbit/s={size*8/1e6/a.seconds:.2f}")
