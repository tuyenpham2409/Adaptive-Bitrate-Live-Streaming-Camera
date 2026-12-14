#!/usr/bin/env python3
"""Week 7 tests: stage flow monitor and stall recovery of the daemon (laptop, mock source, no Pi needed).

Run:  python3 tests/test_week7.py
"""
import json
import os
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

    def test_start_up_grace_period_hides_slow_encoders(self):
        self.cam.started_at = time.time()                          # just (re)started
        self.cam.flow = dm.FlowMonitor(clock=lambda: time.monotonic() + 60)  # would look 60 s silent
        self.cam.flow.points = ["cam"]
        self.assertIsNone(self.cam.check_stall())


if __name__ == "__main__":
    unittest.main(verbosity=2)
