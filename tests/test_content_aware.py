"""Content-aware bitrate (daemon/content_aware.py and its wiring in abrcam_daemon.py)."""
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "daemon"))
import content_aware as ca

RENDITIONS = [{"name": "720p", "bitrate_kbps": 2500}, {"name": "540p", "bitrate_kbps": 1200}, {"name": "360p", "bitrate_kbps": 400}]
N = ca.FRAME_BYTES
ONLY720 = {"enabled": True, "adapt": ["720p"], "min_ratio": 0.4}      # the first tests are about one rendition


class TestMotionMeter(unittest.TestCase):
    def test_first_frame_and_wrong_size_give_nothing(self):
        m = ca.MotionMeter()
        self.assertIsNone(m.update(bytes(N)))
        self.assertIsNone(m.update(bytes(10)))

    def test_identical_frames_are_quiet(self):
        m = ca.MotionMeter(); m.update(bytes([100]) * N)
        self.assertEqual(m.update(bytes([100]) * N), (0.0, 0.0))

    def test_sensor_noise_is_ignored_but_a_moving_block_counts(self):
        m = ca.MotionMeter(12); base = bytearray([100]) * N; m.update(bytes(base))
        noisy = bytearray(base)
        for i in range(0, N, 3): noisy[i] += 6                      # small difference everywhere
        act, mean = m.update(bytes(noisy))
        self.assertEqual(act, 0.0); self.assertGreater(mean, 1.0)
        moving = bytearray(noisy)
        for i in range(N // 10): moving[i] = 200                    # a subject that fills 10 % of the picture
        act, _ = m.update(bytes(moving))
        self.assertAlmostEqual(act, 10.0, delta=0.5)


class TestMotionMeterPaths(unittest.TestCase):
    def test_numpy_and_pure_python_agree(self):
        import random
        random.seed(3); frames = [bytes(random.randrange(90, 130) for _ in range(N)) for _ in range(4)]
        a, b = ca.MotionMeter(12, use_numpy=True), ca.MotionMeter(12, use_numpy=False)
        if a.np is None: self.skipTest("numpy not installed")
        for f in frames:
            ra, rb = a.update(f), b.update(f)
            if ra is None: self.assertIsNone(rb)
            else: self.assertAlmostEqual(ra[0], rb[0], places=6); self.assertAlmostEqual(ra[1], rb[1], places=6)


class TestContentAwareRate(unittest.TestCase):
    def run_for(self, ctrl, activity, seconds, t0=0.0):
        """feed 10 samples a second, decide once a second; returns the last change per rendition and the time"""
        out = {}; t = t0
        for _ in range(int(seconds)):
            for k in range(10): ctrl.feed(activity, t + k * 0.1)
            t += 1.0
            for n, kb in ctrl.decide(t).items(): ctrl.applied(n, kb); out[n] = kb
        return out, t

    def test_defaults_adapt_every_rendition_and_start_at_full_bitrate(self):
        c = ca.ContentAwareRate(RENDITIONS, {"enabled": True})
        self.assertEqual(c.adapt, ["720p", "540p", "360p"]); self.assertEqual(c.cur, {"720p": 2500, "540p": 1200, "360p": 400})
        out, _ = self.run_for(c, 5.0, 5)
        self.assertEqual(out, {}, "a busy scene must not change anything")

    def test_quiet_scene_goes_down_after_the_hold_time_and_in_steps(self):
        c = ca.ContentAwareRate(RENDITIONS, {**ONLY720, "hold_s": 3.0})
        _, t = self.run_for(c, 0.0, 3)
        self.assertEqual(c.cur["720p"], 2500, "still inside hold_s")
        seen = []
        for _ in range(8):
            out, t = self.run_for(c, 0.0, 1, t); seen += list(out.values())
        self.assertEqual(seen[-1], 1000)                            # 0.4 x 2500
        self.assertTrue(all(a > b for a, b in zip(seen, seen[1:])))
        self.assertTrue(all(a - b <= 500 + 25 for a, b in zip([2500] + seen, seen)), "step larger than down_step")

    def test_motion_restores_the_full_bitrate_within_a_second(self):
        c = ca.ContentAwareRate(RENDITIONS, {**ONLY720, "hold_s": 1.0})
        _, t = self.run_for(c, 0.0, 10); self.assertEqual(c.cur["720p"], 1000)
        out, t = self.run_for(c, 8.0, 1, t)
        self.assertEqual(out, {"720p": 2500})

    def test_partial_motion_gives_a_partial_bitrate(self):
        c = ca.ContentAwareRate(RENDITIONS, {**ONLY720, "hold_s": 0.0, "quiet_pct": 0.3, "busy_pct": 3.0})
        _, t = self.run_for(c, 1.65, 12)                            # half way between quiet and busy
        self.assertAlmostEqual(c.cur["720p"], 2500 * (0.4 + 0.6 * 0.5), delta=100)

    def test_a_short_burst_inside_the_window_counts(self):
        c = ca.ContentAwareRate(RENDITIONS, {**ONLY720, "hold_s": 0.0})
        for k in range(10): c.feed(8.0 if k == 3 else 0.0, k * 0.1)
        c.decide(1.0)
        self.assertEqual(c.ratio, 1.0, "peak of the last second, not the mean")

    def test_no_samples_means_full_bitrate(self):
        c = ca.ContentAwareRate(RENDITIONS, {**ONLY720, "hold_s": 0.0})
        _, t = self.run_for(c, 0.0, 8); self.assertEqual(c.cur["720p"], 1000)
        out = c.decide(t + 5.0)
        self.assertEqual(out, {"720p": 2500}); self.assertIn("no motion data", c.reason)

    def test_default_floors_and_unknown_renditions(self):
        c = ca.ContentAwareRate(RENDITIONS, {"enabled": True, "hold_s": 0.0})
        self.run_for(c, 0.0, 12)
        self.assertEqual((c.cur["720p"], c.cur["540p"], c.cur["360p"]), (1000, 475, 250))     # 0.4 x 2500, 0.4 x 1200, 0.65 x 400
        c = ca.ContentAwareRate(RENDITIONS, {"enabled": True, "adapt": ["720p", "nope"], "hold_s": 0.0})
        self.assertEqual(c.adapt, ["720p"])
        self.run_for(c, 0.0, 12)
        self.assertEqual((c.cur["720p"], c.cur["540p"], c.cur["360p"]), (1000, 1200, 400))

    def test_each_rendition_has_its_own_floor(self):
        c = ca.ContentAwareRate(RENDITIONS, {"enabled": True, "adapt": ["720p", "540p", "360p"], "hold_s": 0.0,
                                             "min_ratio": {"720p": 0.4, "540p": 0.5, "360p": 0.75}})
        self.assertEqual(c.floor_ratio, {"720p": 0.4, "540p": 0.5, "360p": 0.75})
        self.run_for(c, 0.0, 12)
        self.assertEqual((c.cur["720p"], c.cur["540p"], c.cur["360p"]), (1000, 600, 300))
        out, _ = self.run_for(c, 9.0, 1, 100.0)                     # motion: all three back to the configured rate at once
        self.assertEqual(out, {"720p": 2500, "540p": 1200, "360p": 400})
        self.assertLessEqual(max(c.cur[n] / c.max[n] for n in c.adapt if n != "x"), 1.0)

    def test_a_number_applies_to_every_adapting_rendition(self):
        c = ca.ContentAwareRate(RENDITIONS, {"enabled": True, "adapt": ["540p", "360p"], "hold_s": 0.0, "min_ratio": 0.5})
        self.run_for(c, 0.0, 12)
        self.assertEqual((c.cur["720p"], c.cur["540p"], c.cur["360p"]), (2500, 600, 200))

    def test_unknown_keys_are_ignored_and_defaults_kept(self):
        s = ca.settings({"enabled": True, "bogus": 1})
        self.assertNotIn("bogus", s); self.assertEqual(s["min_ratio"]["720p"], 0.4)


class TestDaemonWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global dm, Gst
        import abrcam_daemon as dm
        from gi.repository import Gst

    def cfg(self, enabled):
        with open(os.path.join(ROOT, "daemon", "config.json")) as f: cfg = json.load(f)
        cfg["hls_dir"] = tempfile.mkdtemp(prefix="abrcam_ca_")
        cfg["content_aware"] = {"enabled": enabled, "hold_s": 1.0}
        return cfg

    def test_motion_branch_only_when_enabled(self):
        on = dm.AbrCamPipeline(self.cfg(True), mock=True)._build_launch_str()
        off = dm.AbrCamPipeline(self.cfg(False), mock=True)._build_launch_str()
        self.assertIn("motionsink", on); self.assertIn("GRAY8", on); self.assertIn("leaky=downstream", on.split("motionsink")[0].split("vtee.")[-1])
        self.assertNotIn("motionsink", off)

    def test_disabled_status(self):
        self.assertEqual(dm.AbrCamPipeline(self.cfg(False), mock=True).status_dict()["content_aware"], {"enabled": False})

    def test_running_pipeline_measures_motion_and_changes_the_encoder(self):
        cam = dm.AbrCamPipeline(self.cfg(True), mock=True)
        cam.start()
        try:
            time.sleep(5.0)
            st = cam.status_dict()["content_aware"]
            self.assertTrue(st["enabled"])
            self.assertGreater(st["activity_pct"], 0.0, "the moving ball must register as motion")
            self.assertTrue(cam.set_rendition_bitrate("720p", 1500))
            enc = cam.pipeline.get_by_name("enc0")
            if cam.els["venc"] == "x264enc":
                self.assertEqual(enc.get_property("bitrate"), 1500)
            self.assertFalse(cam.set_rendition_bitrate("1080p", 1500))
        finally:
            cam.stop()
        self.assertTrue(cam._ca_stop.is_set())

    def test_reference_configs_carry_the_section(self):
        for name in ("config.json", "config_single720.json"):
            with open(os.path.join(ROOT, "daemon", name)) as f: c = json.load(f)
            self.assertIn("content_aware", c, name)
            self.assertLessEqual(set(c["content_aware"]), set(ca.DEFAULTS), name)


if __name__ == "__main__":
    unittest.main()
