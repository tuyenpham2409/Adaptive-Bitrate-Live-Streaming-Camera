#!/usr/bin/env python3
"""Week 6: closed-loop prediction for the 360p ladder fix and the single-bitrate baseline.

Inputs
  * the tc schedule of board test T30 (data/week5/pi/t15/tc_steps_*.csv, 9 x 60 s)
  * the segment rates on the wire predicted by the SystemC v4 model (results/week6/systemc_v4.csv):
    MPEG-TS adds 4.6 % (720p) to 13 % (360p) to the elementary streams
  * the week-4 player loop (abr_custom.run) with the week-5 "balanced" Hybrid preset (buf_up = 1.1 s)

Scenarios
  W5 deployed      360p 500k, TS, BANDWIDTH = (video+audio) x 1.1 = 691/1461/2891 (as on the board)
  W6 400k          360p 400k, TS, BANDWIDTH = 1.1 x TS segment rate
  W6 350k          360p 350k, TS, BANDWIDTH = 1.1 x TS segment rate
  Fixed 720p       one rendition, no ABR (baseline for the bitrate-vs-bandwidth summary)
  Fixed 360p 400k  one rendition, no ABR (lowest quality, never stalls?)

Usage: python3 models/w6_ladder_sim.py   -> results/week6/w6_ladder_sim.csv, fig_w6_ladder_sim.png
"""
import glob, os, sys
import numpy as np
import pandas as pd

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
import abr_sim as m
import abr_custom as ac

ROOT = os.path.join(here, "..")
OUT = os.path.join(ROOT, "results", "week6")


def wire_rates(sc, scenario):
    d = sc[sc.scenario == scenario].set_index("rendition").segment_kbps
    return [float(d["360p"]), float(d["540p"]), float(d["720p"])]


class Fixed:
    name = "fixed"
    def __init__(self, level): self.level = level
    def on_segment(self, level, kbit, dur_net, dur_total, buf, now): return self.level


def step_stats(r, sch, rates):
    t = np.array(r.t); lv = np.array(r.level); buf = np.array(r.buf); lat = np.array(r.lat)
    out = {}
    starts = [s for s, _ in sch] + [t[-1] + 0.05]
    stall_t = np.r_[False, (buf[1:] <= 0.0) & (buf[:-1] > 0.0)]
    for k, (s, rate) in enumerate(sch):
        sel = (t >= s) & (t < starts[k + 1])
        lab = "none" if rate >= m.FREE_KBPS else f"{int(rate)}k"
        out[f"stalls_{k}_{lab}"] = int(stall_t[sel].sum())
    out["mean_kbps_video_audio"] = float(np.mean([rates[i] for i in lv]))
    out["pct_720p"] = 100.0 * float(np.mean(lv == 2)) if lv.max() <= 2 else 0.0
    out["min_buffer_s"] = float(buf.min()); out["median_latency_s"] = float(np.median(lat))
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    sc = pd.read_csv(os.path.join(OUT, "systemc_v4.csv"))
    tc = pd.read_csv(sorted(glob.glob(os.path.join(ROOT, "data/week5/pi/t15/tc_steps_*.csv")))[0])
    sch = m.schedule(tc); T = sch[-1][0] + 60.0
    hybrid = dict(buf_up=1.1)                               # week-5 'balanced' preset
    sc_ = {"W5 deployed (500k, TS)": ("W5_ts", None),
           "W6 400k (TS)": ("W6_ts_400k", 1.1),
           "W6 350k (TS)": ("W6_ts_350k", 1.1)}
    rows, runs = [], {}
    for name, (scen, bwf) in sc_.items():
        real = wire_rates(sc, scen)
        bw = [691, 1461, 2891] if bwf is None else [round(bwf * x) for x in real]
        ac.REAL[:] = real; ac.BW[:] = bw
        r = ac.run(ac.Hybrid(**hybrid), sch, T, start_level=2)
        runs[name] = r
        rows.append(dict(scenario=name, controller="Hybrid balanced", bw_360=bw[0], wire_360=round(real[0]),
                         stalls=r.stalls, switches=r.switches, **step_stats(r, sch, real)))
    # single-bitrate baselines (the ladder does not matter, one level is fixed)
    real = wire_rates(sc, "W6_ts_400k"); ac.REAL[:] = real
    for name, lvl in [("Fixed 720p (no ABR)", 2), ("Fixed 360p 400k (no ABR)", 0)]:
        r = ac.run(Fixed(lvl), sch, T, start_level=lvl); runs[name] = r
        rows.append(dict(scenario=name, controller="none", bw_360=None, wire_360=round(real[0]),
                         stalls=r.stalls, switches=r.switches, **step_stats(r, sch, real)))
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "w6_ladder_sim.csv"), index=False)
    cols = ["scenario", "stalls", "switches", "mean_kbps_video_audio", "pct_720p", "min_buffer_s", "median_latency_s"] + \
           [c for c in df.columns if c.startswith("stalls_")]
    print(df[cols].round(2).to_string(index=False))

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(3, 1, figsize=(9, 6.2), sharex=True)
    tt = np.arange(0, T, 0.5); cap = [m.capacity(sch, x) for x in tt]
    ax[0].step(tt, np.minimum(cap, 6000), where="post", color="#555", lw=1.4, label="link (tc x 0.95)")
    ax[0].axhline(wire_rates(sc, "W5_ts")[0], color="#c0392b", ls="--", lw=1, label="360p 500k TS on the wire")
    ax[0].axhline(wire_rates(sc, "W6_ts_400k")[0], color="#2471a3", ls="--", lw=1, label="360p 400k TS on the wire")
    ax[0].set_ylabel("kbit/s"); ax[0].legend(frameon=False, fontsize=8, ncol=3, loc="upper right"); ax[0].set_ylim(0, 6500)
    for name, col in [("W5 deployed (500k, TS)", "#c0392b"), ("W6 400k (TS)", "#2471a3")]:
        r = runs[name]
        ax[1].step(r.t, r.level, where="post", color=col, lw=1.6, label=name)
        ax[2].plot(r.t, r.buf, color=col, lw=1.2, label=name)
    ax[1].set_yticks([0, 1, 2]); ax[1].set_yticklabels(["360p", "540p", "720p"]); ax[1].legend(frameon=False, fontsize=8)
    ax[2].set_ylabel("buffer (s)"); ax[2].set_xlabel("time (s)"); ax[2].axhline(0, color="#999", lw=.6)
    for a in ax:
        for s, _ in sch: a.axvline(s, color="#ddd", lw=.6, zorder=0)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_w6_ladder_sim.png"), dpi=160)


if __name__ == "__main__":
    main()
