#!/usr/bin/env python3
"""Week 7 figure: the three pipeline stalls of the one-hour soak T32 (data/week6/pi/t32/t32_soak_1h.csv).

Top: CPU of the daemon over the hour with the three stalls marked. Bottom: a 60 s window around each stall,
CPU and playlist age. Shows that each stall is a complete stop of the pipeline (CPU 90 % -> ~6 % within one 2 s sample,
no other resource moving) and that the watchdog needed 11-13 s to notice it.

Run from the repo root:  python3 models/make_figs_w7.py      (numpy, pandas, matplotlib)
Writes results/week7/fig_w7_t32_stalls.png and results/week7/t32_stall_events.csv
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "week6", "pi", "t32", "t32_soak_1h.csv")
OUT = os.path.join(ROOT, "results", "week7")
os.makedirs(OUT, exist_ok=True)

d = pd.read_csv(SRC)
d["t"] = pd.to_datetime(d["time"], format="%H:%M:%S")
t0 = d["t"].iloc[0]
d["min"] = (d["t"] - t0).dt.total_seconds() / 60.0
cpu = "ffmpeg_cpu_pct_of_one_core"

# a stall = the sample where the restart counter increases; it starts where CPU first falls below 20 %
ev = []
rest = d["restarts"].ffill()
for i in d.index[rest.diff().fillna(0) > 0]:
    j = i
    while j > 0 and d.loc[j - 1, cpu] < 20:
        j -= 1
    ev.append({
        "restart_at": d.loc[i, "time"],
        "silent_from": d.loc[j, "time"],
        "cpu_before_pct": round(d.loc[max(j - 3, 0):j - 1, cpu].mean(), 1),
        "cpu_during_pct": round(d.loc[j:i - 1, cpu].mean(), 1),
        "playlist_age_max_s": d.loc[j:i, "playlist_age_s"].max(),
        "temp_c": d.loc[j, "temp_c"],
        "mem_avail_mb": d.loc[j, "mem_avail_mb"],
        "throttled": d.loc[j, "throttled"],
        "gap_from_previous_min": None,
    })
for k in range(1, len(ev)):
    a = pd.to_datetime(ev[k - 1]["silent_from"], format="%H:%M:%S")
    b = pd.to_datetime(ev[k]["silent_from"], format="%H:%M:%S")
    ev[k]["gap_from_previous_min"] = round((b - a).total_seconds() / 60, 1)
pd.DataFrame(ev).to_csv(os.path.join(OUT, "t32_stall_events.csv"), index=False)
print(pd.DataFrame(ev).to_string(index=False))

fig = plt.figure(figsize=(12, 7))
gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.15], hspace=0.38, wspace=0.28)
ax = fig.add_subplot(gs[0, :])
ax.plot(d["min"], d[cpu], lw=0.8, color="#2a6f97")
for e in ev:
    m = (pd.to_datetime(e["silent_from"], format="%H:%M:%S") - t0).total_seconds() / 60
    ax.axvline(m, color="#c0392b", lw=1.2, ls="--")
    ax.text(m + 0.4, 205, e["silent_from"][:5], color="#c0392b", fontsize=9)
ax.axvspan(30.1, 30.8, color="#bbb", alpha=0.6)
ax.text(31, 205, "Wi-Fi off 36 s", color="#555", fontsize=9)
ax.set_ylim(0, 235)
ax.set_xlim(0, 60)
ax.set_xlabel("minutes since 16:36")
ax.set_ylabel("daemon CPU (% of one core)")
ax.set_title("T32 one-hour soak: three complete pipeline stalls (dashed), 18, 29 and 11 min apart")

for k, e in enumerate(ev):
    a = fig.add_subplot(gs[1, k])
    s = pd.to_datetime(e["silent_from"], format="%H:%M:%S")
    w = d[(d["t"] >= s - pd.Timedelta(seconds=20)) & (d["t"] <= s + pd.Timedelta(seconds=40))]
    x = (w["t"] - s).dt.total_seconds()
    a.plot(x, w[cpu], color="#2a6f97", label="CPU %")
    a.set_ylim(0, 130)
    a.set_xlabel("s from the last good sample")
    if k == 0:
        a.set_ylabel("CPU %")
    b = a.twinx()
    b.plot(x, w["playlist_age_s"], color="#c0392b", label="playlist age")
    b.set_ylim(0, 14)
    if k == 2:
        b.set_ylabel("playlist age (s)", color="#c0392b")
    a.set_title(f"stall {k + 1}: {e['silent_from']}  (restart {e['restart_at']})", fontsize=10)
    a.axvline(0, color="#999", lw=0.8)
fig.savefig(os.path.join(OUT, "fig_w7_t32_stalls.png"), dpi=130, bbox_inches="tight")
print("wrote", os.path.join(OUT, "fig_w7_t32_stalls.png"))


# ---------------------------------------------------------------------------------------------------------------
# Figure 2: hardware against software JPEG decode, soak runs of 14/12 (data/week7/pi/b2)
# ---------------------------------------------------------------------------------------------------------------
def decoder_comparison():
    B2 = os.path.join(ROOT, "data", "week7", "pi", "b2")
    runs = [("soak_run1_hwdec.csv", "hardware JPEG decoder (v4l2jpegdec)", "#c0392b"),
            ("soak_run2_swdec.csv", "software JPEG decoder (jpegdec)", "#2a6f97")]
    stalls_hw = ["20:15:42", "20:18:25"]          # data/week7/pi/b2/stalls_run1_hwdec.jsonl, first silent stage = dec
    rows = []
    fig, axes = plt.subplots(2, 1, figsize=(11, 5.8))
    for ax, (name, label, color) in zip(axes, runs):
        d = pd.read_csv(os.path.join(B2, name))
        d["t"] = pd.to_datetime(d["time"], format="%H:%M:%S")
        d["min"] = (d["t"] - d["t"].iloc[0]).dt.total_seconds() / 60.0
        ax.plot(d["min"], d[cpu], lw=0.8, color=color)
        ax.set_ylim(0, 170)
        ax.set_ylabel("daemon CPU (% of a core)")
        if "hwdec" in name:
            for i, s in enumerate(stalls_hw):
                m = (pd.to_datetime(s, format="%H:%M:%S") - d["t"].iloc[0]).total_seconds() / 60.0
                ax.axvline(m, color="#333", lw=1.2, ls="--")
                ax.text(m - 0.3 if i == 0 else m + 0.3, 150, f"stall {s}\nfirst silent: dec", fontsize=8,
                        ha="right" if i == 0 else "left")
            ax.set_xlim(0, 20)
            ax.set_title(f"{label}: stopped twice in 17 min, the decoder was the first stage to go silent", fontsize=10)
        else:
            ax.set_title(f"{label}: 60.0 min, no stall, no restart", fontsize=10)
            ax.set_xlim(0, 60)
        ok = d[d[cpu] >= 30][cpu]
        rows.append({"run": name, "minutes": round(d["min"].iloc[-1], 1), "samples": len(d), "cpu_mean_pct": round(d[cpu].mean(), 1),
                     "cpu_p95_pct": round(d[cpu].quantile(0.95), 1), "temp_max_c": d["temp_c"].max(),
                     "stalls": 2 if "hwdec" in name else 0, "restarts_max": int(d["restarts"].max())})
    d3 = os.path.join(B2, "soak_run3_swdec.csv")          # same setting as run 2, repeated: table row only
    if os.path.exists(d3):
        d = pd.read_csv(d3)
        d["t"] = pd.to_datetime(d["time"], format="%H:%M:%S")
        rows.append({"run": "soak_run3_swdec.csv", "minutes": round((d["t"].iloc[-1] - d["t"].iloc[0]).total_seconds() / 60.0, 1),
                     "samples": len(d), "cpu_mean_pct": round(d[cpu].mean(), 1), "cpu_p95_pct": round(d[cpu].quantile(0.95), 1),
                     "temp_max_c": d["temp_c"].max(), "stalls": 0, "restarts_max": int(d["restarts"].max())})
    axes[0].set_xlabel("minutes since the start of the log (this run was stopped at 17 min)")
    axes[1].set_xlabel("minutes since the start of the log")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig_w7_decoder_hw_vs_sw.png"), dpi=130)
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "decoder_hw_vs_sw.csv"), index=False)
    print(pd.DataFrame(rows).to_string(index=False))


decoder_comparison()
