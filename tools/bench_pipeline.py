#!/usr/bin/env python3
"""FFmpeg against GStreamer on the same job, on the Pi 4 (stdlib only; run it ON the Pi with the camera free).

The job: USB webcam (MJPEG 1280x720, 30 fps) + USB microphone -> three H.264 renditions (720p 2500, 540p 1200, 360p 400 kbit/s, GOP 29, no
B-frames, hardware encoder) + AAC 128k -> HLS in /dev/shm, MPEG-TS, 1 s segments, 6 in the playlist.  The same ladder as daemon/config.json.

Variants
  ffmpeg-4a    one ffmpeg process, the way it was built in weeks 3-4 (scripts/run_abr.sh): software MJPEG decode, software scaling, hardware
               encoders, the audio encoded once per rendition (hls muxer with var_stream_map)
  ffmpeg-1a    best effort with FFmpeg: the same video chain, audio encoded ONCE, three hls outputs through the tee muxer
  gstreamer    daemon/abrcam_daemon.py as shipped (software JPEG decode, hardware scaling v4l2convert, hardware encoders, one AAC encoder,
               hlssink2), started with a copy of the configuration; content-aware bitrate off unless --gst-content-aware

Per run: 30 s warm-up, then --duration seconds of measurement:
  CPU of the process (% of one core) and of the whole system, resident memory, temperature, ARM clock, throttle word, frames per second
  out of the pipeline and dropped frames, segment duration (mean / min / max / std) and rate per rendition, time to the first segment,
  warnings of the process.
Usage: sudo python3 bench_pipeline.py --sequence ffmpeg-4a,gstreamer,ffmpeg-1a,gstreamer --duration 150 --out DIR
(sudo only to stop and restart the abrcam-daemon service, which holds the camera)."""
import argparse, json, os, re, shutil, signal, statistics, subprocess, sys, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LADDER = [("720p", 1280, 720, 2500), ("540p", 960, 540, 1200), ("360p", 640, 360, 400)]
VIDEO, AUDIO = "/dev/video0", "plughw:CARD=Device,DEV=0"
OUT = "/dev/shm/bench_hls"
CLK = os.sysconf("SC_CLK_TCK")


def ffmpeg_common():
    return ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostats", "-progress", "PROGRESS",
            "-thread_queue_size", "512", "-f", "v4l2", "-input_format", "mjpeg", "-video_size", "1280x720", "-framerate", "30", "-i", VIDEO,
            "-thread_queue_size", "512", "-f", "alsa", "-i", AUDIO]


def hls_opts(r):
    return ["-f", "hls", "-hls_time", "1", "-hls_list_size", "6", "-hls_flags", "delete_segments+independent_segments",
            "-hls_segment_type", "mpegts", "-hls_segment_filename", f"{OUT}/{r}/seg%05d.ts"]


def cmd_ffmpeg_4a(progress):
    c = [x if x != "PROGRESS" else progress for x in ffmpeg_common()]
    c += ["-filter_complex", "[0:v]split=3[a][b][c];[a]format=yuv420p[v720];[b]scale=960:540,format=yuv420p[v540];[c]scale=640:360,format=yuv420p[v360];"
          "[1:a]aresample=async=1:first_pts=0,asplit=3[a1][a2][a3]",
          "-map", "[v720]", "-map", "[v540]", "-map", "[v360]", "-map", "[a1]", "-map", "[a2]", "-map", "[a3]",
          "-c:v", "h264_v4l2m2m", "-b:v:0", "2500k", "-b:v:1", "1200k", "-b:v:2", "400k", "-g", "29", "-bf", "0",
          "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
          "-f", "hls", "-hls_time", "1", "-hls_list_size", "6", "-hls_flags", "delete_segments+independent_segments", "-hls_segment_type", "mpegts",
          "-var_stream_map", "v:0,a:0,name:720p v:1,a:1,name:540p v:2,a:2,name:360p",
          "-hls_segment_filename", f"{OUT}/%v/seg%05d.ts", f"{OUT}/%v/stream.m3u8"]
    return c


def cmd_ffmpeg_1a(progress):
    c = [x if x != "PROGRESS" else progress for x in ffmpeg_common()]
    c += ["-filter_complex", "[0:v]split=3[a][b][c];[a]format=yuv420p[v720];[b]scale=960:540,format=yuv420p[v540];[c]scale=640:360,format=yuv420p[v360];"
          "[1:a]aresample=async=1:first_pts=0[aud]",
          "-map", "[v720]", "-map", "[v540]", "-map", "[v360]", "-map", "[aud]",
          "-c:v", "h264_v4l2m2m", "-b:v:0", "2500k", "-b:v:1", "1200k", "-b:v:2", "400k", "-g", "29", "-bf", "0",
          "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-f", "tee"]
    slaves = []
    for i, (name, *_rest) in enumerate(LADDER):
        slaves.append(f"[select=\\'v:{i},a\\':f=hls:hls_time=1:hls_list_size=6:hls_flags=delete_segments+independent_segments:"
                      f"hls_segment_type=mpegts:hls_segment_filename={OUT}/{name}/seg%05d.ts]{OUT}/{name}/stream.m3u8")
    c.append("|".join(slaves))
    return c


# ----------------------------------------------------------------------------- measurement helpers
def proc_ticks(pid):
    try:
        f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        return int(f[11]) + int(f[12])                      # utime + stime
    except Exception:
        return None


def rss_mb(pid):
    try:
        for ln in open(f"/proc/{pid}/status"):
            if ln.startswith("VmRSS"): return int(ln.split()[1]) / 1024.0
    except Exception:
        pass
    return None


def sys_cpu():
    v = list(map(int, open("/proc/stat").readline().split()[1:])); return sum(v), v[3] + v[4]


def vcg(*a):
    try: return subprocess.run(["vcgencmd", *a], capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception: return ""


class SegmentWatcher(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True); self.stop = False; self.seen = {}; self.first = {}
    def run(self):
        while not self.stop:
            for name, *_ in LADDER:
                try: txt = open(f"{OUT}/{name}/stream.m3u8").read()
                except OSError: continue
                for dur, seg in re.findall(r"#EXTINF:([\d.]+),\s*\n?(seg\d+\.ts)", txt):
                    if (name, seg) in self.seen: continue
                    t = time.time(); time.sleep(0.03)
                    try: size = os.path.getsize(f"{OUT}/{name}/{seg}")
                    except OSError: size = 0
                    self.seen[(name, seg)] = (t, float(dur), size); self.first.setdefault(name, t)
            time.sleep(0.25)


def stats(vals):
    return dict(n=len(vals), mean=statistics.fmean(vals), min=min(vals), max=max(vals), std=statistics.pstdev(vals)) if vals else {}


def run_variant(variant, duration, warmup, gst_ca):
    shutil.rmtree(OUT, ignore_errors=True)
    for name, *_ in LADDER: os.makedirs(f"{OUT}/{name}", exist_ok=True)
    progress = "/dev/shm/bench_progress.txt"; open(progress, "w").close()
    errlog = f"/dev/shm/bench_{variant}.err"; err = open(errlog, "w")
    api = None
    if variant == "gstreamer":
        cfg = json.load(open("/etc/abrcam/config.json")) if os.path.exists("/etc/abrcam/config.json") else json.load(open(os.path.join(HERE, "..", "daemon", "config.json")))
        cfg.update(hls_dir=OUT, api_port=18081, api_host="127.0.0.1")
        cfg.setdefault("content_aware", {})["enabled"] = bool(gst_ca)
        json.dump(cfg, open("/dev/shm/bench_gst.json", "w"))
        cmd = [sys.executable, os.path.join(HERE, "..", "daemon", "abrcam_daemon.py"), "--config", "/dev/shm/bench_gst.json"]
        api = "http://127.0.0.1:18081/api/health"
    else:
        cmd = cmd_ffmpeg_4a(progress) if variant == "ffmpeg-4a" else cmd_ffmpeg_1a(progress)
    t_launch = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err)
    sw = SegmentWatcher(); sw.start()
    # time to first segment in all renditions
    t_first = None
    while time.time() - t_launch < 60:
        if p.poll() is not None: break
        if all(n in sw.first for n, *_ in LADDER): t_first = max(sw.first.values()) - t_launch; break
        time.sleep(0.2)
    if p.poll() is not None:
        err.close(); raise SystemExit(f"{variant} exited early (code {p.returncode}): {open(errlog).read()[-600:]}")
    time.sleep(max(0.0, warmup - (time.time() - t_launch)))
    def flow():
        if not api: return None
        try: return json.load(urllib.request.urlopen(api, timeout=3))["flow"]
        except Exception: return None
    def progress_last():
        try: txt = open(progress).read()
        except OSError: return {}
        blocks = txt.strip().split("progress=")
        last = blocks[-2] if len(blocks) > 1 else txt
        d = dict(ln.split("=", 1) for ln in last.splitlines() if "=" in ln)
        return d
    t0 = time.time(); ticks0 = proc_ticks(p.pid); sc0 = sys_cpu(); flow0 = flow(); pr0 = progress_last(); seen0 = dict(sw.seen)
    temps, clocks, rss, series = [], [], [], []
    last_t, last_tk = t0, ticks0
    while time.time() - t0 < duration:
        time.sleep(2.0)
        tk = proc_ticks(p.pid); now = time.time()
        if tk is not None and last_tk is not None: series.append(round(100.0 * (tk - last_tk) / CLK / (now - last_t), 1))
        last_t, last_tk = now, tk
        m = re.search(r"([\d.]+)", vcg("measure_temp")); temps.append(float(m.group(1)) if m else float("nan"))
        m = re.search(r"=(\d+)", vcg("measure_clock", "arm")); clocks.append(int(m.group(1)) / 1e6 if m else float("nan"))
        r = rss_mb(p.pid); rss += [r] if r else []
    t1 = time.time(); ticks1 = proc_ticks(p.pid); sc1 = sys_cpu(); flow1 = flow(); pr1 = progress_last()
    throttled = vcg("get_throttled")
    el = t1 - t0
    res = dict(variant=variant, duration_s=round(el, 1), time_to_first_segment_s=round(t_first, 1) if t_first else None,
               process_cpu_pct_of_one_core=round(100.0 * (ticks1 - ticks0) / CLK / el, 1),
               system_cpu_pct_of_one_core=round(4 * 100.0 * (1 - (sc1[1] - sc0[1]) / max(sc1[0] - sc0[0], 1)), 1),
               rss_mb_max=round(max(rss), 1) if rss else None, temp_c_max=max(temps), arm_mhz_min=round(min(clocks)), throttled=throttled,
               cpu_series_2s=series)
    if flow0 and flow1:
        res["fps"] = {k: round((flow1[k]["buffers"] - flow0[k]["buffers"]) / el, 2) for k in flow1 if k in flow0 and k != "mic"}
    if pr0 and pr1 and "frame" in pr1:
        res["fps"] = {"ffmpeg_frames": round((int(pr1["frame"]) - int(pr0.get("frame", 0))) / el, 2)}
        res["dropped_frames"] = int(pr1.get("drop_frames", 0)) - int(pr0.get("drop_frames", 0)); res["duplicated_frames"] = int(pr1.get("dup_frames", 0)) - int(pr0.get("dup_frames", 0))
    segs = {}
    for name, *_ in LADDER:
        rows = sorted((v for (n, _), v in sw.seen.items() if n == name and (n, _) not in seen0), key=lambda x: x[0])
        # segments first seen in the window; the last one may be unfinished in the playlist sense, but it is listed only when complete
        durs = [d for _, d, _ in rows]; kbps = [s * 8 / 1000 / d for _, d, s in rows if d > 0 and s > 0]
        gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
        segs[name] = dict(duration=stats(durs), kbps=stats(kbps), arrival_gap=stats(gaps), short_segments_lt_0_5s=sum(1 for d in durs if d < 0.5))
    res["segments"] = segs
    sw.stop = True
    p.send_signal(signal.SIGINT if variant.startswith("ffmpeg") else signal.SIGTERM)
    try: p.wait(timeout=15)
    except subprocess.TimeoutExpired: p.kill(); p.wait()
    err.close(); lines = [ln for ln in open(errlog).read().splitlines() if ln.strip()]
    # start-up notes of both programs (stereo layout guess, pixel-format note, capssetter caps note, INFO lines) are not problems
    bad = [ln for ln in lines if re.search(r"(?i)error|drop|overrun|underrun|blocking|backward|non-monoton|queue.*full|too late|discont", ln)]
    res["problem_messages"] = len(bad); res["problem_samples"] = bad[:3]; res["all_messages"] = len(lines)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sequence", default="ffmpeg-4a,gstreamer,ffmpeg-1a,gstreamer")
    ap.add_argument("--duration", type=int, default=150); ap.add_argument("--warmup", type=int, default=30)
    ap.add_argument("--out", required=True); ap.add_argument("--gst-content-aware", action="store_true")
    ap.add_argument("--no-service-control", action="store_true", help="do not stop/start abrcam-daemon.service")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    was_active = False
    if not a.no_service_control:
        was_active = subprocess.run(["systemctl", "is-active", "--quiet", "abrcam-daemon"]).returncode == 0
        if was_active: subprocess.run(["systemctl", "stop", "abrcam-daemon"]); time.sleep(3)
    results = []
    try:
        for i, v in enumerate(a.sequence.split(",")):
            print(f"[{i+1}] {v}: warm-up {a.warmup} s, measuring {a.duration} s ...", flush=True)
            r = run_variant(v, a.duration, a.warmup, a.gst_content_aware); r["order"] = i + 1; results.append(r)
            json.dump(r, open(os.path.join(a.out, f"bench_{i+1}_{v}.json"), "w"), indent=1)
            print(f"    process CPU {r['process_cpu_pct_of_one_core']} % of a core, system {r['system_cpu_pct_of_one_core']} %, RSS {r['rss_mb_max']} MB, "
                  f"{r['temp_c_max']} C, fps {r.get('fps')}, first segment after {r['time_to_first_segment_s']} s, problem messages {r['problem_messages']}", flush=True)
            time.sleep(10)
    finally:
        shutil.rmtree(OUT, ignore_errors=True)
        if was_active: subprocess.run(["systemctl", "start", "abrcam-daemon"])
    json.dump(results, open(os.path.join(a.out, "bench_all.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
