#!/usr/bin/env python3
"""Generate Week 4 real Pi 4 board figures (T15, T18, T21) for Report week 4."""
import csv, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "week4")
PI = os.path.join(ROOT, "data", "week4", "pi")
os.makedirs(OUT, exist_ok=True)


def to_s(clk):
    h, m, s = map(int, clk.split(":"))
    return h * 3600 + m * 60 + s


def make_fig_t15():
    tc_path = os.path.join(PI, "t15", "tc_steps_20261130_100347.csv")
    log_path = os.path.join(PI, "t15", "abr_log_20261130_031316.csv")
    if not os.path.exists(log_path):
        # match filename with T031316
        for fn in os.listdir(os.path.join(PI, "t15")):
            if fn.startswith("abr_log_") and fn.endswith(".csv"):
                log_path = os.path.join(PI, "t15", fn)
                break
    with open(tc_path) as f:
        tc = list(csv.DictReader(f))
    with open(log_path) as f:
        rows = list(csv.DictReader(f))

    t0 = to_s(tc[0]["clock"])
    t_end = to_s(tc[-1]["clock"]) + 60
    win = [r for r in rows if t0 <= to_s(r["clock"]) <= t_end]
    t = np.array([to_s(r["clock"]) - t0 for r in win], float)
    est = np.array([max(float(r["est_kbps"]), 100.0) / 1000.0 for r in win])
    frag = np.array([max(float(r["frag_kbps"]), 100.0) / 1000.0 for r in win])
    buf = np.array([float(r["buffer_s"]) for r in win])
    lat = np.array([float(r["latency_s"]) for r in win])
    lvl_map = {"360p": 0.691, "540p": 1.461, "720p": 2.891}
    lvl = np.array([lvl_map.get(r["level"], 0.691) for r in win])

    rate_map = {"none": None, "5mbit": 5.0, "2500kbit": 2.5, "1200kbit": 1.2, "700kbit": 0.7}
    tc_t = [to_s(x["clock"]) - t0 for x in tc] + [t_end - t0]
    tc_lbl = [x["rate"].replace("mbit", " M").replace("kbit", " k").replace("none", "no limit") for x in tc]

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(10.5, 7.2), sharex=True,
                                        gridspec_kw={"height_ratios": [2.2, 1.0, 1.0]})
    fig.suptitle("T15 (Pi 4 board, Hybrid ABR, 1 s segments, live sync 3): tc bandwidth steps down and up",
                 fontsize=11.5, fontweight="bold")

    # Shade alternating tc steps
    for i in range(len(tc)):
        if i % 2 == 1:
            for ax in (ax1, ax2, ax3):
                ax.axvspan(tc_t[i], tc_t[i + 1], color="#f0f0ea", zorder=0)
        mid = 0.5 * (tc_t[i] + tc_t[i + 1])
        ax1.text(mid, 38, tc_lbl[i], ha="center", va="top", fontsize=8, color="#555")
        rval = rate_map[tc[i]["rate"]]
        if rval is not None:
            ax1.plot([tc_t[i], tc_t[i + 1]], [rval, rval], "--", color="#444", lw=1.4,
                     label="tc rate limit" if i == 1 else None)

    ax1.plot(t, frag, color="#2b7de9", lw=1.1, alpha=0.75, label="Measured segment rate")
    ax1.plot(t, est, color="#e65c00", lw=1.7, label="Hybrid ABR estimate")
    ax1.step(t, lvl, where="post", color="#1a9850", lw=2.0, label="Selected rendition (BANDWIDTH)")
    ax1.set_yscale("log")
    ax1.set_ylim(0.5, 55)
    ax1.set_yticks([0.7, 1.5, 3, 5, 10, 20, 50])
    ax1.set_yticklabels(["0.7", "1.5", "3", "5", "10", "20", "50"])
    ax1.set_ylabel("Mbit/s (log)")
    ax1.grid(True, which="major", ls=":", alpha=0.5)
    ax1.legend(loc="lower left", fontsize=8.5, framealpha=0.92)
    ax1.text(20, 3.25, "720p", color="#1a9850", fontsize=8.5, fontweight="bold")
    ax1.text(145, 1.68, "540p", color="#1a9850", fontsize=8.5, fontweight="bold")
    ax1.text(240, 0.80, "360p", color="#1a9850", fontsize=8.5, fontweight="bold")

    ax2.plot(t, buf, color="#1f77b4", lw=1.4)
    ax2.axhline(1.5, color="#888", ls="--", lw=0.9, label="buf_up (1.5 s)")
    ax2.set_ylim(0, 4.2)
    ax2.set_ylabel("Buffer (s)")
    ax2.grid(True, ls=":", alpha=0.5)
    ax2.text(270, 0.35, "min buffer 0.98 s, 0 stalls in 9 min", fontsize=8.5, color="#333", ha="center")
    ax2.legend(loc="upper right", fontsize=8)

    ax3.plot(t, lat, color="#d95f02", lw=1.4)
    ax3.set_ylim(0, 6.8)
    ax3.set_ylabel("Latency (s)")
    ax3.set_xlabel("Time since start of tc sweep (s)")
    ax3.grid(True, ls=":", alpha=0.5)
    ax3.text(270, 0.7, "median latency 3.11 s (4 clean switches, 0 stalls)", fontsize=8.5, color="#333", ha="center")

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out = os.path.join(OUT, "fig_t15_hybrid_pi.png")
    fig.savefig(out, dpi=160)
    plt.close(fig)
    print("saved", out)


def make_fig_t21():
    with open(os.path.join(PI, "t21", "quality_pi.csv")) as f:
        rows = list(csv.DictReader(f))
    rends = ["720p", "540p", "360p"]
    hw = {r["rendition"]: r for r in rows if r["encoder"] == "h264_v4l2m2m"}
    sw = {r["rendition"]: r for r in rows if r["encoder"] == "libx264"}

    x = np.arange(len(rends))
    w = 0.34
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.8))
    fig.suptitle("T21 (Pi 4 board): Hardware (h264_v4l2m2m) vs. Software (libx264 veryfast/zerolatency)",
                 fontsize=11, fontweight="bold")

    hw_psnr = [float(hw[r]["psnr"]) for r in rends]
    sw_psnr = [float(sw[r]["psnr"]) for r in rends]
    b1 = ax1.bar(x - w / 2, hw_psnr, w, label="h264_v4l2m2m (HW)", color="#1f77b4")
    b2 = ax1.bar(x + w / 2, sw_psnr, w, label="libx264 (SW)", color="#ff7f0e")
    ax1.set_xticks(x); ax1.set_xticklabels(["720p\n(2500k)", "540p\n(1200k)", "360p\n(500k)"])
    ax1.set_ylim(37, 45.5); ax1.set_ylabel("PSNR (dB)")
    ax1.set_title("Objective Quality (PSNR, scaled to 720p)", fontsize=10)
    ax1.grid(axis="y", ls=":", alpha=0.5); ax1.legend(fontsize=8.5)
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 0.15, f"{h:.2f}", ha="center", va="bottom", fontsize=8)

    hw_spd = [float(hw[r]["encode_speed_x"]) for r in rends]
    sw_spd = [float(sw[r]["encode_speed_x"]) for r in rends]
    b3 = ax2.bar(x - w / 2, hw_spd, w, label="h264_v4l2m2m (HW)", color="#1f77b4")
    b4 = ax2.bar(x + w / 2, sw_spd, w, label="libx264 (SW)", color="#ff7f0e")
    ax2.axhline(1.0, color="#c0392b", ls="--", lw=1.2, label="1.0× real-time minimum")
    ax2.set_xticks(x); ax2.set_xticklabels(["720p\n(2500k)", "540p\n(1200k)", "360p\n(500k)"])
    ax2.set_ylim(0, 4.4); ax2.set_ylabel("Encode speed (× real-time)")
    ax2.set_title("Encoding Speed on Pi 4", fontsize=10)
    ax2.grid(axis="y", ls=":", alpha=0.5); ax2.legend(fontsize=8.5)
    for bars in (b3, b4):
        for bar in bars:
            h = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width() / 2, h + 0.08, f"{h:.2f}×", ha="center", va="bottom", fontsize=8)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    out = os.path.join(OUT, "fig_t21_quality_pi.png")
    fig.savefig(out, dpi=160)
    plt.close(fig)
    print("saved", out)


def make_fig_t18():
    ns = [1, 2, 3, 5]
    agg_mbps = [2.662, 5.238, 7.636, 12.435]
    p50_s = [0.08, 0.12, 0.15, 0.20]
    p95_s = [0.31, 0.40, 0.49, 0.60]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 3.6))
    fig.suptitle("T18 (Pi 4 board, 90 s per run): Multi-Viewer Scaling over Wi-Fi (0 HTTP errors, 100% 720p)",
                 fontsize=10.5, fontweight="bold")

    ax1.bar([str(n) for n in ns], agg_mbps, color="#2b7de9", width=0.5)
    ax1.set_xlabel("Concurrent viewers (N)"); ax1.set_ylabel("Aggregate download rate (Mbit/s)")
    ax1.set_title("Pi 4 Nginx Aggregate Uplink Throughput", fontsize=10)
    ax1.set_ylim(0, 14.8); ax1.grid(axis="y", ls=":", alpha=0.5)
    for i, v in enumerate(agg_mbps):
        ax1.text(i, v + 0.3, f"{v:.2f}", ha="center", va="bottom", fontsize=8.5)

    ax2.plot(ns, p50_s, "o-", color="#1a9850", lw=1.8, label="p50 download time (s)")
    ax2.plot(ns, p95_s, "s-", color="#d95f02", lw=1.8, label="p95 download time (s)")
    ax2.axhline(1.0, color="#c0392b", ls="--", lw=1.1, label="1.0 s segment budget")
    ax2.set_xticks(ns); ax2.set_xlabel("Concurrent viewers (N)"); ax2.set_ylabel("Segment download time (s)")
    ax2.set_title("Per-Segment Download Latency", fontsize=10)
    ax2.set_ylim(0, 1.15); ax2.grid(True, ls=":", alpha=0.5); ax2.legend(fontsize=8.5)

    plt.tight_layout(rect=[0, 0, 1, 0.92])
    out = os.path.join(OUT, "fig_t18_viewers_pi.png")
    fig.savefig(out, dpi=160)
    plt.close(fig)
    print("saved", out)


if __name__ == "__main__":
    make_fig_t15()
    make_fig_t21()
    make_fig_t18()
