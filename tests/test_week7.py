#!/usr/bin/env python3
"""Week 7 tests: stage flow monitor and stall recovery of the daemon (laptop, mock source, no Pi needed).

Run:  python3 tests/test_week7.py
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "daemon"))
import abrcam_daemon as dm
from gi.repository import Gst


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class TestFlowMonitorLogic(unittest.TestCase):
    """The decision logic, without GStreamer: ages, oldest-first ordering, never-seen stages."""

    def make(self, points):
        clock = FakeClock()
        fm = dm.FlowMonitor(clock=clock)
        fm.points = list(points)
        fm.count = {p: 0 for p in points}
        return fm, clock

    def test_all_flowing_is_not_a_stall(self):
        fm, clock = self.make(["cam", "enc0"])
        for _ in range(3):
            clock.t += 0.03
            fm._probe(None, None, "cam")
            fm._probe(None, None, "enc0")
        self.assertEqual(fm.stalled(5), [])
        self.assertEqual(fm.snapshot()["cam"]["buffers"], 3)

    def test_oldest_silent_stage_is_reported_first(self):
        fm, clock = self.make(["cam", "dec", "enc0"])
        for name in ("cam", "dec", "enc0"):
            fm._probe(None, None, name)
        clock.t += 2
        fm._probe(None, None, "cam")        # camera still delivers
        fm._probe(None, None, "enc0")       # encoder too, but decoder went silent first
        clock.t += 6
        fm._probe(None, None, "cam")
        stalled = fm.stalled(5)
        self.assertEqual([n for n, _ in stalled], ["dec", "enc0"])
        self.assertAlmostEqual(stalled[0][1], 8.0, places=1)

    def test_stage_that_never_delivered_counts_from_start(self):
        fm, clock = self.make(["cam", "mic"])
        clock.t += 6
        fm._probe(None, None, "cam")
        self.assertEqual([n for n, _ in fm.stalled(5)], ["mic"])


class TestJpegDecoderOption(unittest.TestCase):
    """config "jpeg_decoder": "sw" must give software jpegdec in front of the hardware scaler, "hw" the V4L2 decoder."""

    def launch(self, jpeg_decoder):
        with open(os.path.join(ROOT, "daemon", "config.json")) as f:
            cfg = json.load(f)
        cfg["hls_dir"] = tempfile.mkdtemp(prefix="abrcam_w7j_")
        cfg["jpeg_decoder"] = jpeg_decoder
        cam = dm.AbrCamPipeline(cfg, mock=True)
        cam.mock, cam.video_dev = False, "/dev/video0"                        # string building only, nothing is started
        cam.els = dict(cam.els, hw_dec=cam.hw_jpeg, hw_conv=True, hw_enc=True, venc="v4l2h264enc")
        return cam, cam._build_launch_str()

    def test_reference_configs_and_a_missing_key_choose_software_decode(self):
        for name in ("config.json", "config_single720.json"):
            with open(os.path.join(ROOT, "daemon", name)) as f:
                self.assertEqual(json.load(f)["jpeg_decoder"], "sw")
        cfg = {"hls_dir": tempfile.mkdtemp(prefix="abrcam_w7k_"), "renditions": [], "width": 1280, "height": 720, "fps": 30,
               "video_device": "auto", "audio_device": "auto"}
        self.assertFalse(dm.AbrCamPipeline(cfg, mock=True).hw_jpeg)

    def test_hw_can_be_chosen_and_uses_v4l2jpegdec(self):
        cam, s = self.launch("hw")
        self.assertIn("v4l2jpegdec name=dec", s)
        self.assertEqual(cam.status_dict()["jpeg_decoder"], "hw")

    def test_sw_uses_jpegdec_before_the_hardware_scaler(self):
        cam, s = self.launch("sw")
        self.assertIn("jpegdec name=dec ! capssetter", s)
        self.assertNotIn("v4l2jpegdec", s)
        self.assertEqual(cam.status_dict()["jpeg_decoder"], "sw")
        self.assertIn("v4l2convert", s)                                         # scaling and encoding stay in hardware


class TestOsdAvailability(unittest.TestCase):
    """The real-camera pipeline has no clock overlay: the API must say so instead of pretending to toggle it."""

    def test_toggle_without_overlay_reports_false_and_changes_nothing(self):
        with open(os.path.join(ROOT, "daemon", "config.json")) as f:
            cfg = json.load(f)
        cfg["hls_dir"] = tempfile.mkdtemp(prefix="abrcam_w7o_")
        cam = dm.AbrCamPipeline(cfg, mock=True)
        cam.osd_el = None
        self.assertFalse(cam.set_osd(True))
        st = cam.status_dict()
        self.assertFalse(st["osd_available"])
        self.assertFalse(st["osd_enabled"])



class TestApiHardening(unittest.TestCase):
    """Found by testing the API with a mock daemon (19/12): a cross-site text/plain POST restarted the pipeline, a
    non-numeric value or a bad Content-Length dropped the connection, and a sibling folder of the HLS dir could be read."""
    PORT = 18097

    @classmethod
    def setUpClass(cls):
        base = tempfile.mkdtemp(prefix="abrcam_w7api_")
        os.makedirs(os.path.join(base, "h")); os.makedirs(os.path.join(base, "h_evil"))
        with open(os.path.join(base, "h_evil", "secret.txt"), "w") as f:
            f.write("TOP SECRET")
        cls.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "daemon", "abrcam_daemon.py"), "--mock", "--hls-dir", os.path.join(base, "h"),
             "--serve-web", os.path.join(ROOT, "web"), "--host", "127.0.0.1", "--port", str(cls.PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 20
        while time.time() < end:
            try:
                if cls.call("GET", "/api/health")[0] == 200:
                    return
            except OSError:
                pass
            time.sleep(0.3)
        raise RuntimeError("mock daemon did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    @classmethod
    def call(cls, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", cls.PORT, timeout=5)
        c.putrequest(method, path, skip_accept_encoding=True)        # path is sent as given, no normalisation
        data = body.encode() if isinstance(body, str) else body
        for k, v in (headers or {}).items():
            c.putheader(k, v)
        if data is not None:
            c.putheader("Content-Length", str(len(data)))
        c.endheaders(data)
        r = c.getresponse()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, r.read())
        c.close()
        return out

    def restarts(self):
        return json.loads(self.call("GET", "/api/health")[2])["restarts"]

    def test_text_plain_post_is_refused_and_does_nothing(self):
        before = self.restarts()
        st, _, _ = self.call("POST", "/api/restart", '{}', {"Content-Type": "text/plain"})
        self.assertEqual(st, 415)
        time.sleep(1.5)
        self.assertEqual(self.restarts(), before)

    def test_cross_origin_json_post_is_refused(self):
        before = self.restarts()
        st, _, _ = self.call("POST", "/api/restart", '{}', {"Content-Type": "application/json", "Origin": "https://evil.example"})
        self.assertEqual(st, 403)
        time.sleep(1.5)
        self.assertEqual(self.restarts(), before)

    def test_same_origin_json_post_works(self):
        st, _, body = self.call("POST", "/api/osd", '{"enabled": false}',
                                {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.PORT}", "Host": f"127.0.0.1:{self.PORT}"})
        self.assertEqual(st, 200)
        self.assertIn("osd_enabled", json.loads(body))

    def test_bad_input_gets_a_clean_400_not_a_dropped_connection(self):
        j = {"Content-Type": "application/json"}
        self.assertEqual(self.call("POST", "/api/camera/controls", '{"name":"brightness","value":"abc"}', j)[0], 400)
        self.assertEqual(self.call("POST", "/api/osd", "[1, 2]", j)[0], 400)
        self.assertEqual(self.call("POST", "/api/osd", "{not json", j)[0], 400)
        sock = socket.create_connection(("127.0.0.1", self.PORT), timeout=5)
        sock.sendall(b"POST /api/osd HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: abc\r\n\r\n{}")
        self.assertIn(b" 400 ", sock.recv(200).split(b"\r\n")[0])
        sock.close()
        self.assertEqual(self.call("GET", "/api/health")[0], 200)                # still alive

    def test_sibling_folder_of_the_hls_dir_cannot_be_read(self):
        st, _, body = self.call("GET", "/hls/../h_evil/secret.txt")
        self.assertEqual(st, 403)
        self.assertNotIn(b"TOP SECRET", body)

    def test_no_cors_grant_on_the_api(self):
        st, h, _ = self.call("GET", "/api/health")
        self.assertNotIn("access-control-allow-origin", h)
        st, h, _ = self.call("OPTIONS", "/api/restart", None, {"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertEqual(st, 204)
        self.assertNotIn("access-control-allow-origin", h)


class TestTelemetryCache(unittest.TestCase):
    def test_callers_within_the_interval_share_one_measurement(self):
        s = dm.TelemetrySampler(tempfile.mkdtemp(prefix="abrcam_w7t_"))
        calls = []
        real = s._measure
        s._measure = lambda: (calls.append(1), real())[1]
        a = s.sample({"mark": 1})
        b = s.sample({"mark": 2})                                      # a second viewer 'at the same time'
        self.assertEqual(len(calls), 1)
        self.assertEqual((a["mark"], b["mark"]), (1, 2))                # status part is always fresh
        self.assertEqual(a["cpu_pct"], b["cpu_pct"])
        s._cache_ts -= dm.TelemetrySampler.MIN_INTERVAL_S + 0.1
        s.sample({})
        self.assertEqual(len(calls), 2)


class TestSnapshotAge(unittest.TestCase):
    def test_a_picture_older_than_5_s_is_not_served(self):
        with open(os.path.join(ROOT, "daemon", "config.json")) as f:
            cfg = json.load(f)
        cfg["hls_dir"] = tempfile.mkdtemp(prefix="abrcam_w7s_")
        cam = dm.AbrCamPipeline(cfg, mock=True)
        cam._last_jpeg, cam._last_jpeg_ts = b"jpeg", time.monotonic()
        self.assertEqual(cam.get_snapshot(), b"jpeg")
        cam._last_jpeg_ts = time.monotonic() - 10
        self.assertIsNone(cam.get_snapshot())


class TestConfigKeys(unittest.TestCase):
    def test_every_key_of_the_reference_configs_is_read_by_the_daemon(self):
        src = open(os.path.join(ROOT, "daemon", "abrcam_daemon.py"), encoding="utf-8").read()
        for name in ("config.json", "config_single720.json"):
            with open(os.path.join(ROOT, "daemon", name)) as f:
                for key in json.load(f):
                    self.assertTrue(f'"{key}"' in src or f"'{key}'" in src, f"{name}: key '{key}' is never read (dead setting)")


try:
    import numpy, pandas  # noqa: F401  (stability_report.py runs on the laptop; the Pi has neither)
    HAVE_PANDAS = True
except ImportError:
    HAVE_PANDAS = False


@unittest.skipUnless(HAVE_PANDAS, "needs numpy and pandas (laptop tool)")
class TestStabilityReportRestarts(unittest.TestCase):
    """T32 had RSS +3-4 MB at each of 3 restarts and the old report called it a leak of 231 MB/day."""

    def report(self, rows):
        path = os.path.join(tempfile.mkdtemp(prefix="abrcam_w7r_"), "log.csv")
        with open(path, "w") as f:
            f.write("time,ffmpeg_cpu_pct_of_one_core,temp_c,throttled,mem_avail_mb,ffmpeg_rss_mb,shm_used_mb,nginx_conn,restarts,playlist_age_s\n")
            for t, rss, rst in rows:
                f.write(f"{10 + t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d},90,38,0x0,3300,{rss},6,1,{rst},0.5\n")
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "stability_report.py"), path], capture_output=True, text=True)
        return out.stdout

    def test_steps_at_restarts_are_not_a_leak(self):
        rows, rss, rst = [], 80, 0
        for t in range(0, 6000, 2):                                    # 100 min, 2 s samples
            if t and t % 1500 == 0:
                rst, rss = rst + 1, rss + 4                              # a restart every 25 min: RSS +4 MB, flat in between
            rows.append((t, rss, rst))
        out = self.report(rows)
        self.assertNotIn("grows", out)
        self.assertIn("no memory verdict", out)
        self.assertIn("3 FFmpeg restart", out)

    def test_a_real_leak_inside_a_long_stretch_is_still_found(self):
        rows = [(t, 80 + 60 * t / 3600, 0) for t in range(0, 3600, 2)]   # one hour, +60 MB/h, no restart
        self.assertIn("grows", self.report(rows))

    def test_a_leak_in_a_long_stretch_between_restarts_is_found(self):
        rows = [(t, 80 + (60 * t / 3600 if t < 2400 else 4), 0 if t < 2400 else 1) for t in range(0, 4800, 2)]
        self.assertIn("grows", self.report(rows))


class TestSystemdUnit(unittest.TestCase):
    def test_unit_keeps_the_watchdog_and_the_hardening(self):
        text = open(os.path.join(ROOT, "systemd", "abrcam-daemon.service"), encoding="utf-8").read()
        for line in ("Type=notify", "WatchdogSec=15", "Restart=always", "NoNewPrivileges=yes", "ProtectSystem=full",
                     "ProtectHome=read-only", "PrivateTmp=yes", "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK"):
            self.assertIn(line + "\n", text, f"{line} missing from systemd/abrcam-daemon.service")

class TestKernelTail(unittest.TestCase):
    def test_dmesg_fallback_keeps_only_recent_lines(self):
        now = time.mktime(time.strptime("Dec 14 20:15:42 2026", "%b %d %H:%M:%S %Y"))
        lines = [
            "[Mon Dec 14 18:22:23 2026] usbcore: registered new interface driver uvcvideo",   # boot, 2 h old
            "[Mon Dec 14 20:15:00 2026] usb 1-1.2: reset high-speed USB device number 3",     # 42 s old
            "[Mon Dec 14 20:15:40 2026] bcm2835-codec: timeout",                              # 2 s old
            "garbage line",
        ]
        kept = dm._dmesg_recent(lines, 120, now=now)
        self.assertEqual(len(kept), 2)
        self.assertIn("reset high-speed USB", kept[0])


class TestStallSummary(unittest.TestCase):
    """tools/stall_summary.py turns the daemon's JSON-lines stall log into a verdict."""

    def event(self, stage):
        return {"ts": "2026-12-14T16:54:08", "why": "stage silent 5.1 s", "first_silent_stage": stage, "uptime_s": 1080,
                "restarts": 0, "playlist_age_s": 5.2, "throttled": "0x0",
                "flow": {"cam": {"age_s": 5.1, "buffers": 100}, "enc0": {"age_s": 5.0, "buffers": 99}}, "kernel": []}

    def run_tool(self, stages):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import stall_summary as ss
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            for st in stages:
                f.write(json.dumps(self.event(st)) + "\n")
            f.write("not json\n")                       # a damaged line must not stop the report
        try:
            return ss.render(ss.load(f.name))
        finally:
            os.unlink(f.name)

    def test_same_stage_every_time_is_a_verdict(self):
        text = self.run_tool(["cam", "cam", "cam"])
        self.assertIn("stalls: 3", text)
        self.assertIn("every stall began at 'cam'", text)

    def test_mixed_stages_point_to_shared_cause(self):
        self.assertIn("shared cause", self.run_tool(["cam", "enc0", "mic"]))

    def test_too_few_stalls_give_no_conclusion(self):
        self.assertIn("no conclusion yet", self.run_tool(["cam"]))


class TestDaemonStallRecovery(unittest.TestCase):
    """Real GStreamer mock pipeline: probes see buffers, a frozen pipeline is detected, restart recovers."""

    def setUp(self):
        self.hls = tempfile.mkdtemp(prefix="abrcam_w7_")
        with open(os.path.join(ROOT, "daemon", "config.json")) as f:
            self.cfg = json.load(f)
        self.cfg["hls_dir"] = self.hls
        self.cfg["stall_timeout_s"] = 2
        self.cfg["stall_log"] = os.path.join(self.hls, "stalls.jsonl")
        self.cam = dm.AbrCamPipeline(self.cfg, mock=True)
        self.cam.start()

    def tearDown(self):
        self.cam.stop()

    def wait_flow(self, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            ages = self.cam.flow.ages()
            if ages and all(a < 1.0 for a in ages.values()) and all(self.cam.flow.count.get(n, 0) > 5 for n in ages):
                return True
            time.sleep(0.2)
        return False

    def test_probes_attach_to_all_stages(self):
        self.assertEqual(self.cam.flow.points, ["cam", "enc0", "enc1", "enc2", "mic"])  # mock has no 'dec'
        self.assertTrue(self.wait_flow(), f"stages did not start flowing: {self.cam.flow.snapshot()}")
        health = self.cam.status_dict()
        self.assertEqual(health["stalls"], 0)
        self.assertIn("enc2", health["flow"])

    def test_frozen_pipeline_is_detected_diagnosed_and_recovers(self):
        self.assertTrue(self.wait_flow())
        self.cam.started_at -= 20                                  # skip the 12 s start-up grace period
        self.assertIsNone(self.cam.check_stall())
        self.cam.pipeline.set_state(Gst.State.PAUSED)              # freeze: no buffers at any stage
        hit = None
        end = time.time() + 8
        while time.time() < end and hit is None:
            time.sleep(0.25)
            hit = self.cam.check_stall()
        self.assertIsNotNone(hit, "freeze not detected within 8 s with stall_timeout_s = 2")
        where, silent = hit
        self.assertIn(where, self.cam.flow.points)
        self.assertGreater(silent, 2.0)

        diag = self.cam.record_stall(where, "test")
        self.assertEqual(diag["first_silent_stage"], where)
        self.assertEqual(self.cam.stalls, 1)
        with open(self.cfg["stall_log"]) as f:
            self.assertEqual(json.loads(f.readline())["first_silent_stage"], where)

        self.cam.restart("test")
        self.assertEqual(self.cam.restarts, 1)
        self.assertTrue(self.wait_flow(), f"no flow after restart: {self.cam.flow.snapshot()}")
        self.assertIsNone(self.cam.check_stall())

    def test_watchdog_loop_restarts_a_frozen_pipeline_by_itself(self):
        import threading
        self.assertTrue(self.wait_flow())
        self.cam.started_at -= 20
        stop = threading.Event()
        t = threading.Thread(target=dm.watchdog_loop, args=(self.cam, stop), daemon=True)
        t.start()
        try:
            self.cam.pipeline.set_state(Gst.State.PAUSED)
            end = time.time() + 20
            while time.time() < end and self.cam.restarts == 0:
                time.sleep(0.25)
            self.assertEqual(self.cam.restarts, 1, "the watchdog did not restart the frozen pipeline within 20 s")
            self.assertEqual(self.cam.stalls, 1)
            self.assertTrue(self.wait_flow(), "no flow after the automatic restart")
            end = time.time() + 5                      # the background diagnosis lands in the log
            while time.time() < end and not os.path.exists(self.cfg["stall_log"]):
                time.sleep(0.1)
            with open(self.cfg["stall_log"]) as f:
                self.assertIn(json.loads(f.readline())["first_silent_stage"], self.cam.flow.points)
        finally:
            stop.set()

    def test_two_restarts_at_once_restart_only_once(self):
        self.assertTrue(self.wait_flow())
        import threading
        ts = [threading.Thread(target=self.cam.restart, args=("race",)) for _ in range(2)]   # bus error and watchdog together
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(self.cam.restarts, 1)
        self.assertTrue(self.wait_flow())

    def test_start_up_grace_period_hides_slow_encoders(self):
        self.cam.started_at = time.time()                          # just (re)started
        self.cam.flow = dm.FlowMonitor(clock=lambda: time.monotonic() + 60)  # would look 60 s silent
        self.cam.flow.points = ["cam"]
        self.assertIsNone(self.cam.check_stall())


class TestLogViewMarkup(unittest.TestCase):
    """Week 7: the live session log (web/logview.js) is added to the page; the CSV download of the Stream Diagnostics card stays."""

    def test_page_has_log_panel_and_keeps_csv(self):
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
        for ident in ("log-card", "log-scroll", "log-rows", "log-count", "log-follow", "log-events", "log-csv", "log-clear", "toggle-log", "csv", "clear"):
            self.assertIn(f'id="{ident}"', html, ident)
        self.assertLess(html.index("logview.js"), html.index("app.js"))      # window.logView must exist before app.js calls it

    def test_app_feeds_and_resets_the_viewer(self):
        js = open(os.path.join(ROOT, "web", "app.js"), encoding="utf-8").read()
        self.assertIn("window.logView.update()", js)
        self.assertIn("window.logView.reset()", js)
        self.assertIn("window.abrLog = log", js)                            # the viewer reads the same array that the CSV is made from


if __name__ == "__main__":
    unittest.main(verbosity=2)
