#!/usr/bin/env python3
"""Power / supply-voltage logger for the Raspberry Pi 4 (stdlib only, runs on the Pi).

IMPORTANT - what a Pi 4 can and cannot tell you about power:
  * The Pi 4 has NO current/power sensor and no ADC on the 5 V input (only the Pi 5 has `vcgencmd pmic_read_adc`).
    So the real "watts" and the real 5 V input voltage can only come from an external USB-C meter.
  * What the firmware does report, and this logger records every INTERVAL seconds:
      - `vcgencmd get_throttled`: bit0 under-voltage NOW (input fell below about 4.63 V), bit1 ARM frequency capped,
        bit2 throttled, bit3 soft temperature limit; bits 16-19 = the same events happened since boot (sticky)
      - the SoC rail voltages (core, sdram_c/i/p): regulated on-board, they show DVFS (core ~0.85 V idle -> ~1.0 V under load),
        not the input voltage
      - temperature, ARM/core clock, CPU load, memory, Wi-Fi throughput, `hwmon rpi_volt` under-voltage alarm
  * An under-voltage flag is therefore a proof that the supply is too weak; the absence of it only means "never below about 4.63 V".

Usage: power_log.py [--out FILE] [--interval 2] [--phase-file /dev/shm/abrcam_phase]
The phase file (optional) holds a free-text label that is copied into the `phase` column, so that test phases can be marked
with:  echo idle > /dev/shm/abrcam_phase
"""
import argparse, os, shutil, signal, subprocess, sys, time

VCG = shutil.which("vcgencmd") or "/usr/bin/vcgencmd"
STOP = False


def vcg(*args):
    try:
        return subprocess.run([VCG, *args], capture_output=True, text=True, timeout=3).stdout.strip()
    except Exception:
        return ""


def num(s, key=None):
    """'volt=0.9160V' / 'temp=30.6'C' / 'frequency(48)=1800457088' -> float"""
    try:
        v = s.split("=", 1)[1]
        return float("".join(c for c in v if c in "0123456789.-"))
    except Exception:
        return float("nan")


def cpu_times():
    f = open("/proc/stat").readline().split()[1:]
    v = list(map(int, f)); idle = v[3] + v[4]
    return sum(v), idle


def net_bytes(dev="wlan0"):
    try:
        for ln in open("/proc/net/dev"):
            if ln.strip().startswith(dev + ":"):
                p = ln.split(":")[1].split()
                return int(p[8]), int(p[0])       # (tx bytes, rx bytes): /proc/net/dev lists rx first
    except Exception:
        pass
    return 0, 0


def mem_used_mb():
    d = {}
    for ln in open("/proc/meminfo"):
        k, v = ln.split(":"); d[k] = int(v.split()[0])
    return (d["MemTotal"] - d["MemAvailable"]) / 1024.0


def hwmon_alarm():
    try:
        for h in os.listdir("/sys/class/hwmon"):
            p = f"/sys/class/hwmon/{h}"
            if open(f"{p}/name").read().strip() == "rpi_volt":
                return int(open(f"{p}/in0_lcrit_alarm").read())
    except Exception:
        pass
    return -1


COLS = ["epoch", "clock", "phase", "throttled", "undervolt_now", "freq_cap_now", "throttled_now", "softtemp_now",
        "undervolt_since_boot", "freq_cap_since_boot", "throttled_since_boot", "hwmon_uv_alarm",
        "core_v", "sdram_c_v", "sdram_i_v", "sdram_p_v", "temp_c", "arm_mhz", "core_mhz", "cpu_pct", "load1",
        "mem_used_mb", "wlan_tx_kbps", "wlan_rx_kbps"]


def main():
    global STOP
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=f"power_{time.strftime('%Y%m%d_%H%M%S')}.csv")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--phase-file", default="/dev/shm/abrcam_phase")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: globals().__setitem__("STOP", True))
    signal.signal(signal.SIGINT, lambda *_: globals().__setitem__("STOP", True))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    new = not os.path.exists(a.out)
    out = open(a.out, "a", buffering=1)
    if new: out.write(",".join(COLS) + "\n")
    t0, i0 = cpu_times(); tx0, rx0 = net_bytes(); tm0 = time.time()
    while not STOP:
        time.sleep(a.interval)
        now = time.time()
        t1, i1 = cpu_times(); tx1, rx1 = net_bytes()
        cpu = 100.0 * (1 - (i1 - i0) / max(t1 - t0, 1)); dt = max(now - tm0, 1e-3)
        txk, rxk = (tx1 - tx0) * 8 / 1000.0 / dt, (rx1 - rx0) * 8 / 1000.0 / dt
        t0, i0, tx0, rx0, tm0 = t1, i1, tx1, rx1, now
        raw = vcg("get_throttled")
        try: th = int(raw.split("=")[1], 16)
        except Exception: th = -1
        bit = lambda n: (th >> n) & 1 if th >= 0 else -1
        try: phase = open(a.phase_file).read().strip().replace(",", ";")
        except Exception: phase = ""
        row = [f"{now:.1f}", time.strftime("%H:%M:%S", time.localtime(now)), phase, f"0x{th:x}" if th >= 0 else "",
               bit(0), bit(1), bit(2), bit(3), bit(16), bit(17), bit(18), hwmon_alarm(),
               num(vcg("measure_volts", "core")), num(vcg("measure_volts", "sdram_c")), num(vcg("measure_volts", "sdram_i")),
               num(vcg("measure_volts", "sdram_p")), num(vcg("measure_temp")),
               num(vcg("measure_clock", "arm")) / 1e6, num(vcg("measure_clock", "core")) / 1e6,
               f"{cpu:.1f}", os.getloadavg()[0], f"{mem_used_mb():.0f}", f"{txk:.0f}", f"{rxk:.0f}"]
        out.write(",".join(str(x) for x in row) + "\n")
    out.close()


if __name__ == "__main__":
    main()
