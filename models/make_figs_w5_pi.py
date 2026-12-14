#!/usr/bin/env python3
"""Generate Week 5 Pi 4 board figures: Level-1 FFmpeg vs Level-3 GStreamer comparison & timeline."""
import csv, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "week5")
os.makedirs(OUT, exist_ok=True)


def make_comparison_fig():
    fig, axes = plt.subplots(1, 3, figsize=(10.6, 3.6))
    fig.suptitle(
        "Raspberry Pi 4 Board Benchmark: Level-1 FFmpeg (Week 4) vs. Level-3 GStreamer HW (Week 5)",
        fontsize=11, fontweight="bold"
    )
    labels = ["Week 4\nFFmpeg (L1)", "Week 5\nGStreamer (L3)"]
    colors = ["#e67e22", "#1f77b4"]

    # Panel 1: CPU Load (% of 1 core)
    cpu_vals = [225.0, 90.9]
    b1 = axes[0].bar(labels, cpu_vals, color=colors, width=0.5)
    axes[0].set_ylabel("Mean CPU (% of 1 core)")
    axes[0].set_title("CPU Load (-59.6%)", fontsize=10, fontweight="bold")
    axes[0].set_ylim(0, 275)
    axes[0].grid(axis="y", ls=":", alpha=0.5)
    for bar, v in zip(b1, cpu_vals):
        axes[0].text(bar.get_x() + bar.get_width()/2, v + 6, f"{v:.1f}%", ha="center", fontsize=9, fontweight="bold")

    # Panel 2: SoC Temperature (C)
    temp_vals = [62.5, 39.9]
    b2 = axes[1].bar(labels, temp_vals, color=colors, width=0.5)
    axes[1].set_ylabel("Mean SoC Temp (°C)")
    axes[1].set_title("Thermal Load (-22.6 °C)", fontsize=10, fontweight="bold")
    axes[1].set_ylim(0, 78)
    axes[1].grid(axis="y", ls=":", alpha=0.5)
    for bar, v in zip(b2, temp_vals):
        axes[1].text(bar.get_x() + bar.get_width()/2, v + 1.8, f"{v:.1f} °C", ha="center", fontsize=9, fontweight="bold")

    # Panel 3: Process RSS Memory (MB)
    rss_vals = [129.0, 83.0]
    b3 = axes[2].bar(labels, rss_vals, color=colors, width=0.5)
    axes[2].set_ylabel("Resident Memory (MB)")
    axes[2].set_title("Process RSS (-35.7%)", fontsize=10, fontweight="bold")
    axes[2].set_ylim(0, 155)
    axes[2].grid(axis="y", ls=":", alpha=0.5)
    for bar, v in zip(b3, rss_vals):
        axes[2].text(bar.get_x() + bar.get_width()/2, v + 3.5, f"{v:.0f} MB", ha="center", fontsize=9, fontweight="bold")

    plt.tight_layout(rect=[0, 0, 1, 0.92])
    p = os.path.join(OUT, "fig_w5_ffmpeg_vs_gst.png")
    fig.savefig(p, dpi=160)
    plt.close(fig)
    print("saved", p)


def make_timeline_fig():
    csv_path = os.path.join(ROOT, "data", "week5", "pi", "gst_benchmark_60s.csv")
    with open(csv_path) as f:
        rows = list(csv.DictReader(f))
    t = np.array([float(r["t_s"]) for r in rows])
    cpu = np.array([float(r["cpu_pct"]) for r in rows])
    temp = np.array([float(r["temp_c"]) for r in rows])
    rss = np.array([float(r["rss_mb"]) for r in rows])
    shm = np.array([float(r["hls_ram_mb"]) for r in rows])

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(9.6, 6.2), sharex=True)
    fig.suptitle(
        "Week 5 Live Pi 4 Telemetry: GStreamer Level-3 HW Pipeline (3 Renditions + Single Shared AAC)",
        fontsize=11, fontweight="bold"
    )

    ax1.plot(t, cpu, "o-", ms=3, lw=1.6, color="#1f77b4", label="GStreamer daemon CPU (% of 1 core)")
    ax1.axhline(225.0, color="#e67e22", ls="--", lw=1.3, label="Week 4 FFmpeg Level-1 mean (225%)")
    ax1.set_ylabel("CPU (%)")
    ax1.set_ylim(0, 260)
    ax1.grid(True, ls=":", alpha=0.5)
    ax1.legend(loc="center right", fontsize=8.5)

    ax2.plot(t, temp, "s-", ms=3, lw=1.6, color="#d95f02", label="SoC Temperature (°C) — throttled=0x0")
    ax2.axhline(62.5, color="#888", ls="--", lw=1.2, label="Week 4 FFmpeg mean (62.5 °C)")
    ax2.set_ylabel("Temp (°C)")
    ax2.set_ylim(30, 72)
    ax2.grid(True, ls=":", alpha=0.5)
    ax2.legend(loc="center right", fontsize=8.5)

    ax3.plot(t, rss, "^-", ms=3, lw=1.5, color="#2ca02c", label="Daemon RSS (MB)")
    ax3.plot(t, shm, "d-", ms=3, lw=1.5, color="#9467bd", label="/dev/shm/hls RAM disk (MB)")
    ax3.set_ylabel("Memory (MB)")
    ax3.set_xlabel("Elapsed time (s)")
    ax3.set_ylim(0, 105)
    ax3.grid(True, ls=":", alpha=0.5)
    ax3.legend(loc="center right", fontsize=8.5)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    p = os.path.join(OUT, "fig_w5_gst_timeline.png")
    fig.savefig(p, dpi=160)
    plt.close(fig)
    print("saved", p)


if __name__ == "__main__":
    make_comparison_fig()
    make_timeline_fig()
