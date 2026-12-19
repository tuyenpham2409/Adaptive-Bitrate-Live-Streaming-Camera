#!/usr/bin/env python3
"""Figure and table for tools/bench_pipeline.py: FFmpeg against GStreamer on the same job.
Usage: python3 models/make_figs_bench.py DIR_with_bench_all.json [OUT figure] [OUT csv]"""
import json, os, sys
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
D = sys.argv[1]; FIG = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "results", "week7", "fig_bench_ffmpeg_vs_gstreamer.png")
CSV = sys.argv[3] if len(sys.argv) > 3 else os.path.join(root, "results", "week7", "bench_ffmpeg_vs_gstreamer.csv")
runs = json.load(open(os.path.join(D, "bench_all.json")))
rows = []
for r in runs:
    fps = r.get("fps", {}); f = fps.get("cam", fps.get("ffmpeg_frames"))
    rows.append(dict(order=r["order"], variant=r["variant"], process_cpu_pct=r["process_cpu_pct_of_one_core"], system_cpu_pct=r["system_cpu_pct_of_one_core"],
                     rss_mb=r["rss_mb_max"], temp_c=r["temp_c_max"], arm_mhz_min=r["arm_mhz_min"], fps=f, dropped=r.get("dropped_frames", ""),
                     first_segment_s=r["time_to_first_segment_s"], problem_messages=r["problem_messages"],
                     **{f"{n}_dur_mean": r["segments"][n]["duration"].get("mean") for n in ("720p", "540p", "360p")},
                     **{f"{n}_dur_std": r["segments"][n]["duration"].get("std") for n in ("720p", "540p", "360p")},
                     **{f"{n}_kbps": r["segments"][n]["kbps"].get("mean") for n in ("720p", "540p", "360p")},
                     short_segments=sum(r["segments"][n]["short_segments_lt_0_5s"] for n in r["segments"]), throttled=r["throttled"]))
df = pd.DataFrame(rows); df.to_csv(CSV, index=False)
g = df.groupby("variant")
summ = g[["process_cpu_pct", "system_cpu_pct", "rss_mb", "temp_c", "fps", "first_segment_s"]].agg(["mean", "min", "max"]).round(1)
print(summ.to_string()); print(df[["order", "variant", "process_cpu_pct", "system_cpu_pct", "rss_mb", "temp_c", "fps", "dropped", "problem_messages", "short_segments"]].to_string(index=False))
order = [v for v in ("ffmpeg-4a", "ffmpeg-1a", "gstreamer") if v in df.variant.values]
labels = {"ffmpeg-4a": "FFmpeg\n(week-4 style,\n3 AAC encodes)", "ffmpeg-1a": "FFmpeg\n(best effort,\n1 AAC, tee)", "gstreamer": "GStreamer\n(daemon)"}
col = {"ffmpeg-4a": "#d97706", "ffmpeg-1a": "#f59e0b", "gstreamer": "#0ea5e9"}
fig, ax = plt.subplots(1, 3, figsize=(13, 4.2))
for a, (c, t, u) in zip(ax, (("process_cpu_pct", "CPU of the process", "% of one core"), ("system_cpu_pct", "CPU of the whole system", "% of one core (4 cores = 400)"), ("rss_mb", "Resident memory", "MB"))):
    for i, v in enumerate(order):
        vals = df[df.variant == v][c].values
        a.bar(i, vals.mean(), color=col[v], alpha=0.85); a.scatter([i] * len(vals), vals, color="k", s=14, zorder=3)
        a.text(i, vals.mean() * 1.02, f"{vals.mean():.0f}", ha="center", fontsize=9)
    a.set_xticks(range(len(order))); a.set_xticklabels([labels[v] for v in order], fontsize=8); a.set_title(t, fontsize=10); a.set_ylabel(u, fontsize=8)
fig.suptitle("Same job on the Pi 4: USB camera + microphone -> 720p/540p/360p hardware H.264 + AAC -> HLS (bars: mean of the runs, dots: runs)", fontsize=9)
plt.tight_layout(); plt.savefig(FIG, dpi=110)
