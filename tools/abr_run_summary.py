#!/usr/bin/env python3
"""Week 6: one-line-per-step summary of a tc bandwidth sweep (T15/T30/T33/T34) from the browser log.

Inputs: the CSV downloaded from the web page (button "CSV": abr_log_*.csv) and the log of
scripts/tc_steps.sh (tc_steps_*.csv, same clock). Several runs can be compared side by side.

Reports per tc step: stalls, min buffer, median/max latency, share of each rendition; and per run:
down-switch delay after the 2.5 and 1.2 Mbit/s steps, up-switch delay after the 2.5 and 5 Mbit/s
recovery steps, total stalls, median latency, mean level bitrate.

Usage:
  python3 tools/abr_run_summary.py --run W5=data/week5/pi/t15/abr_log_*.csv,data/week5/pi/t15/tc_steps_*.csv \
                                   --run W6=data/week6/pi/t33/abr_log_*.csv,data/week6/pi/t33/tc_steps_*.csv \
                                   [--fig results/week6/fig_t33.png] [--csv results/week6/t33_summary.csv]
"""
import argparse, glob
import numpy as np
import pandas as pd

RANK = {"360p": 0, "540p": 1, "720p": 2}


def sec(c):
    h, m, s = map(int, str(c).split(":")); return h * 3600 + m * 60 + s


def load(log, tc):
    log = sorted(glob.glob(log))[-1]; tc = sorted(glob.glob(tc))[-1]
    d = pd.read_csv(log); s = pd.read_csv(tc)
    t0 = sec(s.clock.iloc[0])
    d["t"] = d.clock.map(sec) - t0
    s["t"] = s.clock.map(sec) - t0
    d = d[(d.t >= 0) & (d.t < s.t.iloc[-1] + 60)].copy()
    d["rank"] = d.level.map(RANK)
    return d, s


def first_at(d, t_from, cond):
    x = d[(d.t >= t_from) & cond(d)]
    return float(x.t.iloc[0] - t_from) if len(x) else float("nan")


def summarise(name, d, s):
    rows = []
    ends = list(s.t.iloc[1:]) + [s.t.iloc[-1] + 60]
    for (t, rate), e in zip(zip(s.t, s.rate), ends):
        x = d[(d.t >= t) & (d.t < e)]
        if not len(x): continue
        rows.append(dict(run=name, t_s=int(t), rate=rate, stalls=int(x.stalls.max() - x.stalls.min()),
                         min_buffer_s=round(float(x.buffer_s.min()), 2),
                         latency_med_s=round(float(x.latency_s.median()), 2),
                         latency_max_s=round(float(x.latency_s.max()), 2),
                         **{f"pct_{k}": round(100 * float((x.level == k).mean())) for k in RANK}))
    st = s.set_index("rate").t
    t25 = s.t[s.rate == "2500kbit"].tolist(); t12 = s.t[s.rate == "1200kbit"].tolist(); t5 = s.t[s.rate == "5mbit"].tolist()
    one_level = d["rank"].max() == d["rank"].min()
    tot = dict(run=name, stalls_total=int(d.stalls.max() - d.stalls.min()),
               latency_med_s=round(float(d.latency_s.median()), 2), min_buffer_s=round(float(d.buffer_s.min()), 2),
               mean_level_kbps=round(float(d.level_kbps.mean())), switches=int(d.switches.max() - d.switches.min()),
               down_540_s=np.nan if one_level else first_at(d, t25[0], lambda z: z["rank"] <= 1),
               down_360_s=np.nan if one_level else first_at(d, t12[0], lambda z: z["rank"] <= 0),
               up_540_s=np.nan if one_level else first_at(d, t25[-1], lambda z: z["rank"] >= 1),
               up_720_s=np.nan if one_level else first_at(d, t5[-1], lambda z: z["rank"] >= 2))
    return pd.DataFrame(rows), tot


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="append", required=True, help="NAME=abr_log.csv,tc_steps.csv (globs allowed)")
    ap.add_argument("--fig"); ap.add_argument("--csv")
    a = ap.parse_args()
    steps, tots, data = [], [], {}
    for r in a.run:
        name, files = r.split("=", 1); log, tc = files.split(",")
        d, s = load(log, tc); data[name] = (d, s)
        st, tot = summarise(name, d, s); steps.append(st); tots.append(tot)
    steps = pd.concat(steps); tots = pd.DataFrame(tots)
    print(steps.to_string(index=False)); print(); print(tots.to_string(index=False))
    if a.csv:
        steps.to_csv(a.csv, index=False); tots.to_csv(a.csv.replace(".csv", "_totals.csv"), index=False)
    if a.fig:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        cols = ["#c0392b", "#2471a3", "#7d8c3a", "#8e44ad"]
        fig, ax = plt.subplots(3, 1, figsize=(9, 6.4), sharex=True)
        for k, (name, (d, s)) in enumerate(data.items()):
            c = cols[k % 4]
            ax[0].step(d.t, d["rank"] + 0.04 * k, where="post", color=c, lw=1.5, label=name)
            ax[1].plot(d.t, d.buffer_s, color=c, lw=1.1, label=name)
            ax[2].plot(d.t, d.latency_s, color=c, lw=1.1, label=name)
        s = next(iter(data.values()))[1]
        for a_ in ax:
            for t in s.t: a_.axvline(t, color="#ddd", lw=.6, zorder=0)
        for t, rate in zip(s.t, s.rate):
            ax[0].text(t + 2, 2.35, rate.replace("kbit", "k").replace("mbit", "M"), fontsize=7, color="#666")
        ax[0].set_yticks([0, 1, 2]); ax[0].set_yticklabels(["360p", "540p", "720p"]); ax[0].set_ylim(-0.3, 2.6)
        ax[0].legend(frameon=False, fontsize=8, loc="lower left")
        ax[1].set_ylabel("buffer (s)"); ax[2].set_ylabel("latency (s)"); ax[2].set_xlabel("time since start of tc sweep (s)")
        fig.tight_layout(); fig.savefig(a.fig, dpi=160)


if __name__ == "__main__":
    main()
