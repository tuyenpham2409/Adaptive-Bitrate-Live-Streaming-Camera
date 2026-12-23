#!/usr/bin/env python3
"""Per-phase summary of a tools/power_log.py CSV.

Usage: power_summary.py power_log.csv [--out summary.csv] [--since HH:MM:SS]
Per phase: samples, duration, under-voltage / frequency-cap / throttle samples (any > 0 means the supply or the cooling is not enough),
core voltage min/mean/max, temperature mean/max, ARM clock mean/min, CPU mean/max, Wi-Fi tx mean.
"""
import argparse
import pandas as pd


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("csv"); ap.add_argument("--out"); ap.add_argument("--since")
    a = ap.parse_args()
    df = pd.read_csv(a.csv)
    if a.since: df = df[df.clock >= a.since]
    df["phase"] = df.phase.fillna("")
    rows = []
    for ph, g in df.groupby("phase", sort=False):
        g = g.iloc[1:] if len(g) > 3 else g          # first sample of a phase still carries the previous phase's averages
        rows.append(dict(phase=ph, samples=len(g), seconds=round(g.epoch.max() - g.epoch.min() + 2),
                         undervolt_now=int(g.undervolt_now.sum()), freq_cap_now=int(g.freq_cap_now.sum()),
                         throttled_now=int(g.throttled_now.sum()), hwmon_uv=int((g.hwmon_uv_alarm > 0).sum()),
                         core_v_min=g.core_v.min(), core_v_mean=round(g.core_v.mean(), 3), core_v_max=g.core_v.max(),
                         temp_mean=round(g.temp_c.mean(), 1), temp_max=g.temp_c.max(),
                         arm_mhz_mean=round(g.arm_mhz.mean()), arm_mhz_min=round(g.arm_mhz.min()),
                         cpu_mean=round(g.cpu_pct.mean(), 1), cpu_max=g.cpu_pct.max(), load1_max=round(g.load1.max(), 2),
                         wlan_tx_kbps_mean=round(g.wlan_tx_kbps.mean())))
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(out.to_string(index=False))
    print("\nsticky flags at the end of the log (since boot): under-voltage %s, freq cap %s, throttled %s; last throttled word %s"
          % (df.undervolt_since_boot.iloc[-1], df.freq_cap_since_boot.iloc[-1], df.throttled_since_boot.iloc[-1], df.throttled.iloc[-1]))
    if a.out: out.to_csv(a.out, index=False)


if __name__ == "__main__":
    main()
