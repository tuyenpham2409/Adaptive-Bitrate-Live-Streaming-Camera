#!/usr/bin/env python3
"""Summary of runs on a fast-changing bandwidth profile (scripts/tc_profile.sh): several controllers side by side.
Usage: abr_volatile_summary.py --run Hybrid=abr_log_x.csv,tc_profile_x.csv --run MLP=... [--csv out.csv]
Per run (analysed from the first full second where both logs exist until the end of the profile): stalls, rows with an empty buffer
(< 0.2 s, about the stall seconds), mean rendition bitrate, share per rendition, switches, latency, and two link-fit indicators:
over-reach = share of time on a rendition whose declared BANDWIDTH exceeds the tc limit, under-use = share of time two or more levels
below the best one that fits (0.9 x limit >= BANDWIDTH)."""
import argparse, glob
import numpy as np, pandas as pd

def sec(c): h, m, s = map(int, str(c).split(":")); return h * 3600 + m * 60 + s

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--run", action="append", required=True); ap.add_argument("--csv")
    a = ap.parse_args(); rows = []
    for spec in a.run:
        name, files = spec.split("=", 1); fa, ft = files.split(",")
        d = pd.read_csv(sorted(glob.glob(fa))[-1]); tc = pd.read_csv(sorted(glob.glob(ft))[-1])
        d["sec"] = d.clock.map(sec); tc["sec"] = tc.clock.map(sec); tc["kbit"] = tc.rate.str.replace("kbit", "").astype(float)
        t0, t1 = max(d.sec.min(), tc.sec.min()), tc.sec.max() + 5   # last profile step lasts ~5 s; the link is unlimited afterwards
        d = d[(d.sec >= t0) & (d.sec <= t1)].copy()
        lim = np.array([tc[tc.sec <= s].kbit.iloc[-1] if (tc.sec <= s).any() else np.nan for s in d.sec]); d["limit"] = lim
        bw = d.level_kbps.astype(float).values
        best = np.array([max([i for i, x in enumerate([670, 1575, 3043]) if 0.9 * l >= x] or [0]) for l in lim])
        lv = d.level.map({"360p": 0, "540p": 1, "720p": 2}).values
        rows.append(dict(run=name, seconds=len(d), stalls=int(d.stalls.iloc[-1] - d.stalls.iloc[0]), empty_buffer_s=int((d.buffer_s < 0.2).sum()),
                         mean_level_kbps=round(float(np.mean(bw))), pct360=round(100 * float(np.mean(lv == 0)), 1), pct540=round(100 * float(np.mean(lv == 1)), 1),
                         pct720=round(100 * float(np.mean(lv == 2)), 1), switches=int(d.switches.iloc[-1] - d.switches.iloc[0]),
                         latency_med_s=round(float(d.latency_s.median()), 2), latency_p95_s=round(float(d.latency_s.quantile(0.95)), 2),
                         min_buffer_s=round(float(d.buffer_s.min()), 2), overreach_pct=round(100 * float(np.mean(bw > lim * 0.95)), 1),
                         underuse_pct=round(100 * float(np.mean(lv <= best - 2)), 1)))
    out = pd.DataFrame(rows); pd.set_option("display.width", 250); print(out.T.to_string(header=True)); 
    if a.csv: out.to_csv(a.csv, index=False)

if __name__ == "__main__": main()
