#!/usr/bin/env python3
"""Content-aware bitrate for all three renditions: rate-quality curves of a quiet and a busy scene (tools/content_probe.py on the Pi), the floors chosen
from them, and the controller replayed on the recorded motion trace (estimate: quality is read from the measured curves).
Usage: python3 models/make_figs_content_aware.py [DIR with probe*.csv] [OUT figure] [OUT csv]"""
import os, sys
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, "data", "week7", "pi", "content_aware2")
FIG = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "results", "week7", "fig_content_aware_all.png")
CSV = sys.argv[3] if len(sys.argv) > 3 else os.path.join(root, "results", "week7", "content_aware_all_estimate.csv")
FULL = {"720p": 2500, "540p": 1200, "360p": 400}
files = {"720p": "probe.csv", "540p": "probe_540p.csv", "360p": "probe_360p.csv"}
curves = {k: pd.read_csv(os.path.join(D, f)) for k, f in files.items()}
e = pd.read_csv(os.path.join(D, "probe_energy.csv"))
MAX_PSNR_LOSS, MAX_SSIM_LOSS = 2.6, 0.005


def curve(k, clip, col):
    t = curves[k][curves[k]["clip"] == clip].sort_values("target_kbps"); return t.target_kbps.values, t[col].values


def floor_for(k):
    """lowest rate whose quiet-scene quality is within MAX_PSNR_LOSS dB and MAX_SSIM_LOSS of the quiet scene at the full rate"""
    xs, ps = curve(k, "quiet", "psnr_db"); _, ss = curve(k, "quiet", "ssim")
    grid = np.arange(xs.min(), xs.max() + 1, 5.0)
    p, s = np.interp(grid, xs, ps), np.interp(grid, xs, ss)
    ok = (p >= np.interp(FULL[k], xs, ps) - MAX_PSNR_LOSS) & (s >= np.interp(FULL[k], xs, ss) - MAX_SSIM_LOSS)
    return float(grid[ok][0]) if ok.any() else float(FULL[k])


floors = {k: floor_for(k) for k in FULL}
print("floors from the rule (PSNR loss <= %.1f dB and SSIM loss <= %.3f against the quiet scene at the full rate):" % (MAX_PSNR_LOSS, MAX_SSIM_LOSS))
for k in FULL: print(f"  {k}: {floors[k]:.0f} kbit/s = {floors[k]/FULL[k]:.2f} of {FULL[k]}")
CHOSEN = {"720p": 0.4, "540p": 0.4, "360p": 0.65}          # rounded up from the rule, see the report
w = np.clip((e.energy.values - 0.5) / (8.0 - 0.5), 0, 1)
rows = []
fig, ax = plt.subplots(2, 3, figsize=(15, 7))
for j, k in enumerate(FULL):
    for clip, st in (("quiet", "o-"), ("busy", "s-")):
        xs, ps = curve(k, clip, "psnr_db"); _, ss = curve(k, clip, "ssim")
        ax[0, j].plot(xs, ps, st, label=clip); ax[1, j].plot(xs, ss, st, label=clip)
    ax[0, j].axvline(int(CHOSEN[k] * FULL[k] / 25) * 25, color="gray", ls=":"); ax[1, j].axvline(int(CHOSEN[k] * FULL[k] / 25) * 25, color="gray", ls=":")
    ax[0, j].set_title(f"{k}: quality seen on a 720p screen (dotted: floor {int(CHOSEN[k]*FULL[k]/25)*25} kbit/s)", fontsize=9)
    ax[0, j].set_ylabel("PSNR (dB)"); ax[1, j].set_ylabel("SSIM"); ax[1, j].set_xlabel("target bitrate (kbit/s)")
    ax[0, j].legend()
    # replay: level follows the motion energy (same shape as the controller: up at once, down in steps of 1/3 after 3 s)
    lvl = 1.0; hold = 0; levels = []
    for en in e.energy.values:
        want = float(np.clip((en - 1.0) / (5.0 - 1.0), 0, 1))
        if want >= lvl: lvl = want; hold = 0
        else:
            hold += 1
            if hold >= 3: lvl = max(want, lvl - 1 / 3)
        levels.append(lvl)
    levels = np.array(levels); fr = CHOSEN[k]
    kb = FULL[k] * (fr + (1 - fr) * levels)
    q = lambda col, rate: (1 - w) * np.interp(rate, *curve(k, "quiet", col)) + w * np.interp(rate, *curve(k, "busy", col))
    rows.append(dict(rendition=k, full_kbps=FULL[k], floor_kbps=FULL[k] * fr, mean_kbps=round(kb.mean()), saving_pct=round(100 * (1 - kb.mean() / FULL[k]), 1),
                     psnr_fixed=round(q("psnr_db", FULL[k]).mean(), 2), psnr_adaptive=round(q("psnr_db", kb).mean(), 2),
                     ssim_fixed=round(q("ssim", FULL[k]).mean(), 4), ssim_adaptive=round(q("ssim", kb).mean(), 4),
                     quiet_seconds_pct=round(100 * float((e.energy < 1.0).mean()), 0)))
    if k == "720p": trace = (levels, kb)
plt.tight_layout(); plt.savefig(FIG, dpi=110)
out = pd.DataFrame(rows); out.to_csv(CSV, index=False); pd.set_option("display.width", 200); print(out.to_string(index=False))
tot_full = sum(FULL.values()); tot_mean = sum(r["mean_kbps"] for r in rows)
print(f"whole ladder: {tot_full} -> {tot_mean} kbit/s of encoder target ({100*(1-tot_mean/tot_full):.0f} % less) on this recording")
