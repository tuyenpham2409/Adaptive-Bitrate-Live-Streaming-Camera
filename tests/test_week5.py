#!/usr/bin/env python3
"""Week 5 end-to-end & unit tests for ABR-Cam Pro (runs locally on laptop without Pi)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "daemon"))
import abrcam_daemon as dm


class TestWeek5Unit(unittest.TestCase):
    def test_master_playlist_bandwidths(self):
        with open(os.path.join(ROOT, "daemon", "config.json")) as f:
            cfg = json.load(f)
        with tempfile.TemporaryDirectory() as d:
            p = dm.write_master_playlist(d, cfg["renditions"], 128)
            txt = open(p).read()
            # week 6: explicit TS-aware bandwidth_kbps in config.json
            self.assertIn("BANDWIDTH=3043000,RESOLUTION=1280x720", txt)
            self.assertIn("BANDWIDTH=1575000,RESOLUTION=960x540", txt)
            self.assertIn("BANDWIDTH=670000,RESOLUTION=640x360", txt)
        # without bandwidth_kbps the week-3/4 formula (video + audio) * 1.1 is kept
        with tempfile.TemporaryDirectory() as d:
            r = [{"name": "360p", "width": 640, "height": 360, "bitrate_kbps": 500}]
            self.assertIn("BANDWIDTH=690800,", open(dm.write_master_playlist(d, r, 128)).read())

    def test_v4l2_allowlist_blocks_arbitrary_input(self):
        ok, msg = dm.set_v4l2_control("/dev/video0", "evil;rm -rf /", 1)
        self.assertFalse(ok)
        self.assertIn("not allowed", msg)

    def test_web_ui_is_offline_ready(self):
        html = open(os.path.join(ROOT, "web", "index.html")).read()
        self.assertNotIn("cdn.jsdelivr.net", html)
        self.assertIn("vendor/hls.min.js", html)
        self.assertTrue(os.path.getsize(os.path.join(ROOT, "web", "vendor", "hls.min.js")) > 100_000)


class TestWeek5MockDaemonE2E(unittest.TestCase):
    def test_live_gstreamer_mock_and_api(self):
        hls_dir = tempfile.mkdtemp(prefix="abrcam_hls_")
        port = 18088
        proc = subprocess.Popen(
            [
                sys.executable,
                os.path.join(ROOT, "daemon", "abrcam_daemon.py"),
                "--mock",
                "--hls-dir", hls_dir,
                "--serve-web", os.path.join(ROOT, "web"),
                "--host", "127.0.0.1",
                "--port", str(port),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            # Wait up to 12 s for GStreamer to produce first 720p playlist
            ready = False
            for _ in range(24):
                time.sleep(0.5)
                try:
                    with urllib.request.urlopen(f"{base}/hls/720p/stream.m3u8", timeout=2) as r:
                        if r.status == 200 and b"#EXTINF" in r.read():
                            ready = True
                            break
                except Exception:
                    pass
            self.assertTrue(ready, "GStreamer mock pipeline did not produce 720p playlist in time")

            # 1. Check /api/health & /api/telemetry
            with urllib.request.urlopen(f"{base}/api/health", timeout=2) as r:
                health = json.loads(r.read())
                self.assertEqual(health["restarts"], 0)
                self.assertTrue(health["mock"])

            with urllib.request.urlopen(f"{base}/api/telemetry", timeout=2) as r:
                tel = json.loads(r.read())
                self.assertIn("cpu_pct", tel)
                self.assertIn("hls_ram_mb", tel)

            # 2. Live OSD toggle without restarting pipeline
            req = urllib.request.Request(
                f"{base}/api/osd",
                data=json.dumps({"enabled": False}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2) as r:
                osd_res = json.loads(r.read())
                # the overlay exists only with the clockoverlay plugin (not installed on every Pi image)
                self.assertEqual(osd_res["ok"], health["osd_available"])
                self.assertFalse(osd_res["osd_enabled"])

            # 3. Live 720p JPEG snapshot from appsink
            with urllib.request.urlopen(f"{base}/api/snapshot", timeout=3) as r:
                jpg = r.read()
                self.assertTrue(jpg.startswith(b"\xff\xd8\xff"), "Snapshot is not valid JPEG")
                self.assertGreater(len(jpg), 5000)

            # 4. Offline Web UI + vendored hls.min.js + master.m3u8
            for path in ("/", "/vendor/hls.min.js", "/hybrid_abr.js", "/hls/master.m3u8"):
                with urllib.request.urlopen(base + path, timeout=2) as r:
                    self.assertEqual(r.status, 200)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            shutil.rmtree(hls_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
