#!/usr/bin/env python3
"""ABR-Cam Pro GStreamer Daemon & Control API (Week 5).

Replaces the Week 3/4 FFmpeg CLI script with a commercial-grade embedded daemon:
  - Hardware-offloaded GStreamer pipeline on Raspberry Pi 4 (v4l2jpegdec -> v4l2convert ->
    3x v4l2h264enc over DMA-BUF) with automatic software fallback for laptop testing.
  - Single AAC audio encode shared across all 3 HLS renditions (eliminates 3x redundant CPU).
  - Auto-discovery of USB V4L2 webcams and ALSA microphones, with video-only fallback.
  - Live runtime controls without restarting the stream:
      * V4L2 camera controls (brightness, contrast, exposure, 50/60 Hz, etc.)
      * Dynamic OSD timestamp overlay (clockoverlay)
      * Instant 720p JPEG snapshot capture (appsink)
  - Built-in REST API (/api/health, /api/telemetry, /api/camera/controls, /api/osd, /api/snapshot)
  - GstBus fault recovery + native systemd sd_notify watchdog (WatchdogSec=15).

Usage:
  python3 daemon/abrcam_daemon.py --config daemon/config.json
  python3 daemon/abrcam_daemon.py --mock --hls-dir /tmp/abrcam_hls --serve-web web --port 8080
"""
import argparse
import glob
import json
import logging
import mimetypes
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

Gst.init(None)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("abrcam")


# ---------------------------------------------------------------------------
# Systemd sd_notify helper (zero external dependencies)
# ---------------------------------------------------------------------------
def sd_notify(msg: str) -> None:
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(msg.encode("utf-8"), addr)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Hardware & GStreamer plugin discovery
# ---------------------------------------------------------------------------
def has_gst_element(name: str) -> bool:
    return Gst.ElementFactory.find(name) is not None


def discover_video_device() -> str | None:
    """Find first real V4L2 capture camera (skipping Pi bcm2835 codec/ISP nodes)."""
    by_id = sorted(glob.glob("/dev/v4l/by-id/*-video-index0"))
    for p in by_id:
        if os.path.exists(p):
            return os.path.realpath(p)
    for dev in sorted(glob.glob("/dev/video*")):
        m = re.search(r"video(\d+)$", dev)
        if m and int(m.group(1)) >= 10:
            continue  # Pi 4 bcm2835-codec / bcm2835-isp live at /dev/video10+
        if os.access(dev, os.R_OK | os.W_OK):
            return dev
    return None


def discover_audio_device() -> str | None:
    """Find first USB/ALSA capture card via `arecord -l`."""
    try:
        r = subprocess.run(["arecord", "-l"], capture_output=True, text=True, timeout=3)
        for line in r.stdout.splitlines():
            m = re.match(r"card\s+(\d+):\s+(\S+).*device\s+(\d+):", line)
            if m:
                card_name, dev_idx = m.group(2), m.group(3)
                return f"plughw:CARD={card_name},DEV={dev_idx}"
    except Exception:
        pass
    return None


def pick_elements(prefer_hw: bool) -> dict:
    """Select the best available GStreamer elements on the current host."""
    hw_enc = prefer_hw and has_gst_element("v4l2h264enc")
    hw_dec = prefer_hw and has_gst_element("v4l2jpegdec")
    hw_conv = prefer_hw and has_gst_element("v4l2convert")

    if hw_enc:
        venc = "v4l2h264enc"
    elif has_gst_element("x264enc"):
        venc = "x264enc"
    elif has_gst_element("openh264enc"):
        venc = "openh264enc"
    else:
        raise RuntimeError("No H.264 encoder plugin found (need v4l2h264enc, x264enc, or openh264enc)")

    aenc = None
    for cand in ("avenc_aac", "voaacenc", "fdkaacenc", "faac"):
        if has_gst_element(cand):
            aenc = cand
            break

    hls_sink = "hlssink3" if has_gst_element("hlssink3") else "hlssink2"
    return {
        "hw_enc": hw_enc,
        "hw_dec": hw_dec,
        "hw_conv": hw_conv,
        "venc": venc,
        "aenc": aenc,
        "hls_sink": hls_sink,
        "has_clockoverlay": has_gst_element("clockoverlay"),
        "has_jpegenc": has_gst_element("jpegenc"),
    }


def write_master_playlist(hls_dir: str, renditions: list, audio_kbps: int) -> str:
    """Write HLS master.m3u8.

    Week 6: a rendition may give "bandwidth_kbps" (peak rate on the wire incl. container overhead,
    from the SystemC v4 model / board test T31). MPEG-TS (hlssink2) adds 5-15 % to the elementary
    streams, so the week-3/4 formula (video + audio) * 1.1 understated 360p (691 vs ~712-727 kb/s).
    Without that key the week-3/4 formula is kept."""
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-INDEPENDENT-SEGMENTS"]
    for r in renditions:
        if r.get("bandwidth_kbps"):
            bw = int(r["bandwidth_kbps"] * 1000)
        else:
            bw = int((r["bitrate_kbps"] + audio_kbps) * 1100)
        lines.append(
            f'#EXT-X-STREAM-INF:BANDWIDTH={bw},RESOLUTION={r["width"]}x{r["height"]},FRAME-RATE=30.000'
        )
        lines.append(f'{r["name"]}/stream.m3u8')
    path = os.path.join(hls_dir, "master.m3u8")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------------------
# V4L2 camera controls helper
# ---------------------------------------------------------------------------
ALLOWED_V4L2_CTRLS = {
    "brightness",
    "contrast",
    "saturation",
    "hue",
    "gamma",
    "gain",
    "sharpness",
    "backlight_compensation",
    "power_line_frequency",
    "white_balance_automatic",
    "white_balance_temperature",
    "auto_exposure",
    "exposure_time_absolute",
    "exposure_dynamic_framerate",
}


def get_v4l2_controls(video_dev: str | None) -> list[dict]:
    if not video_dev or not os.path.exists(video_dev):
        return []
    try:
        r = subprocess.run(
            ["v4l2-ctl", "-d", video_dev, "--list-ctrls"],
            capture_output=True, text=True, timeout=3,
        )
    except Exception:
        return []
    ctrls = []
    pat = re.compile(
        r"^\s*([a-z0-9_]+)\s+0x[0-9a-f]+\s+\((\w+)\)\s*:\s*(.*)$"
    )
    for line in r.stdout.splitlines():
        m = pat.match(line)
        if not m:
            continue
        name, ctype, rest = m.group(1), m.group(2), m.group(3)
        if name not in ALLOWED_V4L2_CTRLS:
            continue
        info = {"name": name, "type": ctype, "inactive": "inactive" in rest}
        for key in ("min", "max", "step", "default", "value"):
            km = re.search(rf"\b{key}=(-?\d+)", rest)
            if km:
                info[key] = int(km.group(1))
        ctrls.append(info)
    return ctrls


def set_v4l2_control(video_dev: str | None, name: str, value: int) -> tuple[bool, str]:
    if name not in ALLOWED_V4L2_CTRLS:
        return False, f"Control '{name}' is not allowed"
    if not video_dev or not os.path.exists(video_dev):
        return False, "No physical V4L2 camera active (mock mode)"
    try:
        r = subprocess.run(
            ["v4l2-ctl", "-d", video_dev, "-c", f"{name}={int(value)}"],
            capture_output=True, text=True, timeout=3,
        )
        if r.returncode != 0:
            return False, (r.stderr or r.stdout).strip() or "v4l2-ctl failed"
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


# ---------------------------------------------------------------------------
# System telemetry helper (Pi 4 + generic Linux fallback)
# ---------------------------------------------------------------------------
class TelemetrySampler:
    def __init__(self, hls_dir: str):
        self.hls_dir = hls_dir
        self._prev_ticks = self._proc_ticks()
        self._prev_ts = time.monotonic()
        self._hz = os.sysconf(os.sysconf_names["SC_CLK_TCK"])

    @staticmethod
    def _proc_ticks() -> int:
        try:
            with open("/proc/self/stat") as f:
                parts = f.read().split()
            return int(parts[13]) + int(parts[14])
        except Exception:
            return 0

    def sample(self, status_info: dict) -> dict:
        now = time.monotonic()
        ticks = self._proc_ticks()
        dt = max(now - self._prev_ts, 0.1)
        cpu_pct = round((ticks - self._prev_ticks) * 100.0 / (self._hz * dt), 1)
        self._prev_ticks, self._prev_ts = ticks, now

        # Temperature (Pi vcgencmd -> thermal_zone fallback)
        temp_c = None
        try:
            r = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True, timeout=1)
            m = re.search(r"([0-9.]+)", r.stdout)
            if m:
                temp_c = float(m.group(1))
        except Exception:
            for tz in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
                try:
                    temp_c = round(int(open(tz).read().strip()) / 1000.0, 1)
                    break
                except Exception:
                    pass

        throttled = "0x0"
        try:
            r = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=1)
            if "=" in r.stdout:
                throttled = r.stdout.strip().split("=", 1)[1]
        except Exception:
            pass

        mem_avail_mb = 0
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        mem_avail_mb = int(line.split()[1]) // 1024
                        break
        except Exception:
            pass

        rss_mb = 0
        try:
            with open("/proc/self/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        rss_mb = int(line.split()[1]) // 1024
                        break
        except Exception:
            pass

        shm_mb = 0.0
        if os.path.isdir(self.hls_dir):
            total_b = 0
            for root, _, files in os.walk(self.hls_dir):
                for fn in files:
                    try:
                        total_b += os.path.getsize(os.path.join(root, fn))
                    except OSError:
                        pass
            shm_mb = round(total_b / (1024 * 1024), 2)

        viewers = 0
        try:
            r = subprocess.run(
                ["ss", "-H", "-tn", "state", "established", "( sport = :80 or sport = :443 )"],
                capture_output=True, text=True, timeout=1,
            )
            viewers = len([ln for ln in r.stdout.splitlines() if ln.strip()])
        except Exception:
            pass

        return {
            "cpu_pct": cpu_pct,
            "temp_c": temp_c,
            "throttled": throttled,
            "mem_avail_mb": mem_avail_mb,
            "rss_mb": rss_mb,
            "hls_ram_mb": shm_mb,
            "viewers": viewers,
            **status_info,
        }


# ---------------------------------------------------------------------------
# GStreamer Pipeline Manager
# ---------------------------------------------------------------------------
class AbrCamPipeline:
    def __init__(self, cfg: dict, mock: bool = False):
        self.cfg = cfg
        self.mock = mock
        self.hls_dir = cfg["hls_dir"]
        self.els = pick_elements(prefer_hw=cfg.get("prefer_hw", True) and not mock)
        self.video_dev = None if mock else (
            discover_video_device() if cfg["video_device"] == "auto" else cfg["video_device"]
        )
        self.audio_dev = None if mock else (
            discover_audio_device() if cfg["audio_device"] == "auto" else cfg["audio_device"]
        )
        if not mock and not self.video_dev:
            log.warning("No V4L2 camera found; falling back to --mock test source")
            self.mock = True
            self.els = pick_elements(prefer_hw=False)

        self.has_audio = bool(self.els["aenc"]) and (self.mock or bool(self.audio_dev))
        self.osd_enabled = bool(cfg.get("osd_enabled", True))
        self.pipeline = None
        self.osd_el = None
        self.snap_sink = None
        self.started_at = time.time()
        self.restarts = 0
        self.last_error = None
        self._lock = threading.Lock()
        self._restarting = False
        self._last_jpeg = None

    def _encoder_fragment(self, kbps: int, gop: int, dmabuf: bool = False) -> str:
        venc = self.els["venc"]
        bps = kbps * 1000
        if venc == "v4l2h264enc":
            # Use gop-1 (e.g. 29) to match real USB webcam ~29.37 fps so 1s segments never overrun
            hw_gop = max(1, gop - 1)
            extra = (
                f"controls,video_bitrate={bps},video_gop_size={hw_gop},"
                f"repeat_sequence_header=1"
            )
            io_opt = " output-io-mode=dmabuf-import" if dmabuf else ""
            return f'v4l2h264enc{io_opt} extra-controls="{extra}" ! video/x-h264,level=(string)4'
        if venc == "x264enc":
            return (
                f"x264enc bitrate={kbps} speed-preset=veryfast tune=zerolatency "
                f"key-int-max={gop} bframes=0 option-string=scenecut=0"
            )
        # openh264enc (Fedora default)
        return (
            f"openh264enc bitrate={bps} gop-size={gop} complexity=low "
            f"rate-control=bitrate multi-thread=2"
        )

    def _build_launch_str(self) -> str:
        w, h, fps = self.cfg["width"], self.cfg["height"], self.cfg["fps"]
        seg = self.cfg["segment_duration_s"]
        gop = seg * fps
        pl_len = self.cfg["playlist_length"]
        # Level-3 HW offload on Pi 4 V4L2 M2M (v4l2jpegdec -> capssetter bt709 -> v4l2convert -> v4l2h264enc)
        use_dmabuf = False  # bcm2835-codec uses MMAP zero-copy pools safely across 3 concurrent branches
        pix_fmt = "I420"

        branches = []
        # 1. Video source + zero-CPU MJPEG snapshot tap (on real camera)
        if self.mock:
            head = (
                f"videotestsrc is-live=true pattern=ball ! "
                f"video/x-raw,format=I420,width={w},height={h},framerate={fps}/1"
            )
            if self.els["has_clockoverlay"]:
                silent = "false" if self.osd_enabled else "true"
                prefix = self.cfg.get("osd_prefix", "ABR-CAM ")
                head += (
                    f' ! clockoverlay name=osd silent={silent} text="{prefix}" '
                    f'time-format="%Y-%m-%d %H:%M:%S" shaded-background=true '
                    f'halignment=left valignment=top font-desc="Sans, 14"'
                )
            branches.append(head + " ! tee name=vtee")
            if self.els["has_jpegenc"]:
                branches.append(
                    "vtee. ! queue max-size-buffers=2 leaky=downstream ! "
                    "videoconvert ! jpegenc quality=82 ! "
                    "appsink name=snapsink emit-signals=false max-buffers=1 drop=true sync=false"
                )
        else:
            # Tap raw MJPEG frames BEFORE v4l2jpegdec -> zero-CPU 720p JPEG snapshots!
            branches.append(
                f'v4l2src device="{self.video_dev}" ! '
                f"image/jpeg,width={w},height={h},framerate={fps}/1 ! tee name=jtee"
            )
            branches.append(
                "jtee. ! queue max-size-buffers=2 leaky=downstream ! "
                "appsink name=snapsink emit-signals=false max-buffers=1 drop=true sync=false"
            )
            dec = 'v4l2jpegdec ! capssetter caps="video/x-raw,colorimetry=bt709"' if self.els["hw_dec"] else "jpegdec"
            branches.append(
                f"jtee. ! queue max-size-buffers=2 leaky=downstream ! {dec} ! tee name=vtee"
            )

        # 3. Single shared AAC audio branch (encoded ONCE, teed to all renditions)
        if self.has_audio:
            a_bps = self.cfg.get("audio_bitrate_kbps", 128) * 1000
            if self.mock:
                asrc = "audiotestsrc is-live=true wave=sine freq=440 volume=0.05"
            else:
                asrc = f'alsasrc device="{self.audio_dev}"'
            aenc = self.els["aenc"]
            branches.append(
                f"{asrc} ! audioconvert ! audioresample ! audio/x-raw,rate=48000,channels=1 ! "
                f"{aenc} bitrate={a_bps} ! aacparse ! tee name=atee"
            )

        # 4. Multi-rendition video + HLS branches
        if use_dmabuf:
            conv = "v4l2convert output-io-mode=dmabuf-import capture-io-mode=dmabuf"
        else:
            conv = "v4l2convert" if self.els["hw_conv"] else "videoscale ! videoconvert"
        for idx, r in enumerate(self.cfg["renditions"]):
            rdir = os.path.join(self.hls_dir, r["name"])
            os.makedirs(rdir, exist_ok=True)
            enc = self._encoder_fragment(r["bitrate_kbps"], gop, dmabuf=use_dmabuf)
            sink_name = f"hls{idx}"
            if self.els["hls_sink"] == "hlssink3":
                sink_str = (
                    f'hlssink3 name={sink_name} playlist-type=0 '
                    f'location="{rdir}/seg%05d.m4s" '
                    f'playlist-location="{rdir}/stream.m3u8" '
                    f'target-duration={seg} playlist-length={pl_len} max-files={pl_len + 4}'
                )
            else:
                sink_str = (
                    f'hlssink2 name={sink_name} '
                    f'location="{rdir}/seg%05d.ts" '
                    f'playlist-location="{rdir}/stream.m3u8" '
                    f'target-duration={seg} playlist-length={pl_len} max-files={pl_len + 4}'
                )

            scale_caps = f"video/x-raw,format={pix_fmt},width={r['width']},height={r['height']}"
            branches.append(
                f"vtee. ! queue max-size-buffers=4 leaky=downstream ! "
                f"{conv} ! {scale_caps} ! {enc} ! h264parse config-interval=-1 ! "
                f"{sink_name}.video"
            )
            if self.has_audio:
                branches.append(
                    f"atee. ! queue max-size-buffers=20 leaky=downstream ! {sink_name}.audio"
                )
            branches.append(sink_str)

        return " ".join(branches)

    def start(self) -> None:
        with self._lock:
            os.makedirs(self.hls_dir, exist_ok=True)
            for r in self.cfg["renditions"]:
                rdir = os.path.join(self.hls_dir, r["name"])
                if os.path.isdir(rdir):
                    shutil.rmtree(rdir, ignore_errors=True)
                os.makedirs(rdir, exist_ok=True)

            audio_kbps = self.cfg.get("audio_bitrate_kbps", 128) if self.has_audio else 0
            write_master_playlist(self.hls_dir, self.cfg["renditions"], audio_kbps)

            launch = self._build_launch_str()
            log.info(
                "Starting GStreamer pipeline (mock=%s, venc=%s, aenc=%s, sink=%s, video=%s, audio=%s)",
                self.mock, self.els["venc"], self.els["aenc"] if self.has_audio else "none",
                self.els["hls_sink"], self.video_dev or "testsrc", self.audio_dev or ("testsrc" if self.has_audio else "none"),
            )
            self.pipeline = Gst.parse_launch(launch)
            self.osd_el = self.pipeline.get_by_name("osd")
            self.snap_sink = self.pipeline.get_by_name("snapsink")

            bus = self.pipeline.get_bus()
            bus.add_signal_watch()
            bus.connect("message::error", self._on_bus_error)
            bus.connect("message::eos", self._on_bus_eos)

            ret = self.pipeline.set_state(Gst.State.PLAYING)
            if ret == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("Failed to set GStreamer pipeline to PLAYING")
            self.started_at = time.time()
            self.last_error = None

    def stop(self) -> None:
        with self._lock:
            if self.pipeline:
                self.pipeline.set_state(Gst.State.NULL)
                self.pipeline = None
                self.osd_el = None
                self.snap_sink = None

    def restart(self, reason: str) -> None:
        if self._restarting:
            return
        self._restarting = True
        try:
            log.warning("Restarting pipeline (%s)...", reason)
            self.restarts += 1
            self.stop()
            time.sleep(1.0)
            try:
                self.start()
            except Exception as exc:
                self.last_error = str(exc)
                log.error("Pipeline restart failed: %s", exc)
        finally:
            self._restarting = False

    def _on_bus_error(self, _bus, msg) -> None:
        err, dbg = msg.parse_error()
        self.last_error = f"{err.message}"
        log.error("GstBus ERROR: %s (%s)", err.message, dbg)
        threading.Thread(target=self.restart, args=(err.message,), daemon=True).start()

    def _on_bus_eos(self, _bus, _msg) -> None:
        log.warning("GstBus EOS received")
        threading.Thread(target=self.restart, args=("EOS",), daemon=True).start()

    def set_osd(self, enabled: bool) -> bool:
        self.osd_enabled = bool(enabled)
        if self.osd_el is not None:
            self.osd_el.set_property("silent", not self.osd_enabled)
            return True
        return False

    def get_snapshot(self) -> bytes | None:
        if self.snap_sink is not None:
            sample = self.snap_sink.emit("try-pull-sample", 500_000_000)  # 0.5 s
            if sample is not None:
                buf = sample.get_buffer()
                ok, info = buf.map(Gst.MapFlags.READ)
                if ok:
                    try:
                        self._last_jpeg = bytes(info.data)
                    finally:
                        buf.unmap(info)
        return self._last_jpeg

    def playlist_age_s(self) -> float | None:
        pl = os.path.join(self.hls_dir, self.cfg["renditions"][0]["name"], "stream.m3u8")
        if not os.path.exists(pl):
            return None
        return round(time.time() - os.path.getmtime(pl), 1)

    def status_dict(self) -> dict:
        return {
            "backend": "gstreamer-hw" if self.els["hw_enc"] else "gstreamer-sw",
            "encoder": self.els["venc"],
            "hls_sink": self.els["hls_sink"],
            "mock": self.mock,
            "video_dev": self.video_dev,
            "audio_enabled": self.has_audio,
            "osd_enabled": self.osd_enabled,
            "uptime_s": int(time.time() - self.started_at),
            "restarts": self.restarts,
            "playlist_age_s": self.playlist_age_s(),
            "last_error": self.last_error,
            "renditions": self.cfg["renditions"],
        }


# ---------------------------------------------------------------------------
# Lightweight HTTP Control & Telemetry API (optionally serves web/ + hls/ locally)
# ---------------------------------------------------------------------------
def make_handler(cam: AbrCamPipeline, sampler: TelemetrySampler, web_dir: str | None):
    class ApiHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass  # keep logs clean

        def _send_json(self, code: int, obj: dict):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _serve_file(self, full_path: str, no_cache: bool = False):
            if not os.path.isfile(full_path):
                self.send_error(404)
                return
            ctype, _ = mimetypes.guess_type(full_path)
            if full_path.endswith(".m3u8"):
                ctype = "application/vnd.apple.mpegurl"
            elif full_path.endswith(".m4s"):
                ctype = "video/iso.segment"
            elif full_path.endswith(".ts"):
                ctype = "video/mp2t"
            with open(full_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-cache" if no_cache else "max-age=60")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/health":
                self._send_json(200, cam.status_dict())
            elif path == "/api/telemetry":
                self._send_json(200, sampler.sample(cam.status_dict()))
            elif path == "/api/camera/controls":
                self._send_json(200, {"device": cam.video_dev, "controls": get_v4l2_controls(cam.video_dev)})
            elif path == "/api/snapshot":
                jpg = cam.get_snapshot()
                if not jpg:
                    self._send_json(503, {"error": "Snapshot not ready yet"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)
            elif web_dir and path.startswith("/hls/"):
                rel = os.path.normpath(path[5:]).lstrip("/")
                full = os.path.join(cam.hls_dir, rel)
                if not os.path.abspath(full).startswith(os.path.abspath(cam.hls_dir)):
                    self.send_error(403); return
                self._serve_file(full, no_cache=full.endswith(".m3u8"))
            elif web_dir:
                rel = "index.html" if path == "/" else os.path.normpath(path).lstrip("/")
                full = os.path.join(web_dir, rel)
                if not os.path.abspath(full).startswith(os.path.abspath(web_dir)):
                    self.send_error(403); return
                self._serve_file(full, no_cache=full.endswith((".html", ".js", ".css")))
            else:
                self.send_error(404)

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(min(length, 65536)) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "Invalid JSON"}); return

            if path == "/api/osd":
                ok = cam.set_osd(bool(body.get("enabled", True)))
                self._send_json(200, {"ok": ok, "osd_enabled": cam.osd_enabled})
            elif path == "/api/camera/controls":
                name = str(body.get("name", ""))
                val = body.get("value")
                if val is None:
                    self._send_json(400, {"error": "Missing 'value'"}); return
                ok, msg = set_v4l2_control(cam.video_dev, name, int(val))
                self._send_json(200 if ok else 400, {"ok": ok, "message": msg})
            elif path == "/api/restart":
                threading.Thread(target=cam.restart, args=("API request",), daemon=True).start()
                self._send_json(200, {"ok": True})
            else:
                self.send_error(404)

    return ApiHandler


# ---------------------------------------------------------------------------
# Watchdog thread (internal stall check + systemd sd_notify heartbeat)
# ---------------------------------------------------------------------------
def watchdog_loop(cam: AbrCamPipeline, stop_ev: threading.Event):
    while not stop_ev.wait(4.0):
        sd_notify("WATCHDOG=1")
        uptime = time.time() - cam.started_at
        if uptime < 12:
            continue
        age = cam.playlist_age_s()
        if age is not None and age > 10.0:
            log.error("Playlist stale (%.1f s > 10 s); triggering recovery", age)
            cam.restart("stale playlist")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "config.json"))
    ap.add_argument("--mock", action="store_true", help="Use synthetic test video/audio (laptop dev mode)")
    ap.add_argument("--hls-dir", help="Override HLS output directory")
    ap.add_argument("--host", help="Override API bind host")
    ap.add_argument("--port", type=int, help="Override API bind port")
    ap.add_argument("--serve-web", help="Also serve static web/ and /hls/ directly (for local testing without Nginx)")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)
    if args.hls_dir:
        cfg["hls_dir"] = args.hls_dir
    if args.host:
        cfg["api_host"] = args.host
    if args.port:
        cfg["api_port"] = args.port

    cam = AbrCamPipeline(cfg, mock=args.mock)
    sampler = TelemetrySampler(cfg["hls_dir"])
    stop_ev = threading.Event()

    cam.start()
    sd_notify("READY=1")

    server = ThreadingHTTPServer(
        (cfg["api_host"], cfg["api_port"]),
        make_handler(cam, sampler, args.serve_web),
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=watchdog_loop, args=(cam, stop_ev), daemon=True).start()
    log.info("API listening on http://%s:%d (web=%s)", cfg["api_host"], cfg["api_port"], args.serve_web or "via Nginx")

    loop = GLib.MainLoop()

    def shutdown(*_):
        log.info("Shutting down ABR-Cam daemon...")
        stop_ev.set()
        server.shutdown()
        cam.stop()
        loop.quit()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    loop.run()


if __name__ == "__main__":
    main()
