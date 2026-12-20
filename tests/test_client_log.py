"""Week 7 (20/12/2026): multi-viewer log. daemon/client_log.py is pure Python; the API part runs the mock daemon."""
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "daemon"))
import client_log as cl  # noqa: E402


def row(**kw):
    r = {"t_s": 12, "level": "720p", "decoded": "1280x720", "level_kbps": 2725, "est_kbps": 5100, "frag_kbps": 4800, "buffer_s": 2.4,
         "latency_s": 3.1, "dropped": 0, "stalls": 0, "switches": 1, "mode": "custom", "ago": 0}
    r.update(kw)
    return r


def post(client="abc12345", rows=None, **kw):
    p = {"client": client, "ua": "Chrome 130 / Linux", "scr": "1920x1080", "vis": 1, "net": "4g", "dl": 10, "rtt": 50, "reloads": 0,
         "rows": rows if rows is not None else [row()]}
    p.update(kw)
    return p


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class TestClientLog(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="abrcam_cl_")
        self.path = os.path.join(self.dir, "clients.csv")
        self.clock = Clock()
        self.log = cl.ClientLog({"path": self.path, "max_mb": 20}, clock=self.clock)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def lines(self):
        return open(self.path, encoding="utf-8").read().splitlines()

    def test_a_good_post_reaches_the_table_and_the_csv(self):
        code, ans = self.log.ingest(post(rows=[row(ago=2), row(ago=1, stalls=1), row(ago=0, stalls=2)]), ip="192.168.1.7")
        self.assertEqual((code, ans["accepted"]), (200, 3))
        snap = self.log.snapshot()
        c = snap["clients"][0]
        self.assertEqual((c["client"], c["ip"], c["level"], c["stalls"], c["net"], c["active"]), ("abc12345", "192.168.1.7", "720p", 2, "4g", True))
        self.assertEqual(snap["active"], 1)
        ln = self.lines()
        self.assertEqual(ln[0].split(","), cl.FIELDS)
        self.assertEqual(len(ln), 4)
        self.assertTrue(all(len(x.split(",")) == len(cl.FIELDS) for x in ln), "a row with a different number of columns")
        t = [x.split(",")[0] for x in ln[1:]]
        self.assertEqual(t, sorted(t))                                    # rows are 2, 1 and 0 s old: oldest first, on the daemon's clock

    def test_text_cannot_add_columns_or_formulas(self):
        evil = '=cmd|" /C calc"!A0,injected,"quote\n2nd line'
        self.log.ingest(post(ua=evil, scr="<script>", net="warp", rows=[row(level="<b>", decoded="x", mode="hack")]), ip='1.2.3.4,"x"\n')
        ln = self.lines()
        self.assertEqual(len(ln), 2)
        cols = ln[1].split(",")
        self.assertEqual(len(cols), len(cl.FIELDS))
        rec = dict(zip(cl.FIELDS, cols))
        self.assertEqual((rec["level"], rec["decoded"], rec["mode"], rec["net"], rec["screen"]), ("-", "-", "-", "-", "-"))
        self.assertNotIn(rec["ua"][:1], "=+-@")
        for k in ("ua", "ip"):
            self.assertFalse(any(ch in rec[k] for ch in ',"\n\r;'), (k, rec[k]))

    def test_numbers_are_checked_and_clamped(self):
        self.log.ingest(post(rows=[row(est_kbps="abc", buffer_s=float("inf"), stalls=-5, latency_s=True, dropped=1e30, switches=None)]))
        rec = dict(zip(cl.FIELDS, self.lines()[1].split(",")))
        self.assertEqual((rec["est_kbps"], rec["buffer_s"], rec["stalls"], rec["latency_s"], rec["switches"]), ("0", "0", "0", "0", "0"))
        self.assertEqual(rec["dropped"], str(int(1e9)))

    def test_bad_payloads_get_a_clean_error(self):
        for bad, want in ((None, 400), ([], 400), ({"rows": [row()]}, 400), (post(client="a b"), 400), (post(client="x" * 40), 400),
                          (post(rows=[]), 400), (post(rows="no"), 400), (post(rows=["x", 5, None]), 400),
                          (post(rows=[row()] * (cl.MAX_ROWS + 1)), 413)):
            self.assertEqual(self.log.ingest(bad)[0], want, bad)
        self.assertEqual(self.log.snapshot()["clients"], [])

    def test_one_post_per_half_second_per_client(self):
        self.assertEqual(self.log.ingest(post())[0], 200)
        self.assertEqual(self.log.ingest(post())[0], 429)
        self.assertEqual(self.log.ingest(post(client="other1234"))[0], 200)       # another viewer is not limited by the first
        self.clock.t += 1.0
        self.assertEqual(self.log.ingest(post())[0], 200)
        self.assertEqual(self.log.snapshot()["refused"], 1)

    def test_idle_viewer_is_marked_and_the_oldest_is_forgotten_at_the_limit(self):
        self.log.ingest(post(client="first0001"))
        self.clock.t += 20
        self.assertFalse(self.log.snapshot()["clients"][0]["active"])
        self.assertEqual(self.log.snapshot()["active"], 0)
        for i in range(cl.MAX_CLIENTS + 5):
            self.clock.t += 1
            self.log.ingest(post(client=f"viewer{i:04d}"))
        names = [c["client"] for c in self.log.snapshot()["clients"]]
        self.assertEqual(len(names), cl.MAX_CLIENTS)
        self.assertNotIn("first0001", names)

    def test_file_is_rotated_once_at_the_size_limit(self):
        small = cl.ClientLog({"path": self.path, "max_mb": 0.002}, clock=self.clock)    # about 2 kB
        for i in range(40):
            self.clock.t += 1
            small.ingest(post(rows=[row()] * 3))
        self.assertTrue(os.path.exists(self.path + ".1"))
        self.assertLess(os.path.getsize(self.path), 8000)
        self.assertEqual(open(self.path).readline().strip().split(","), cl.FIELDS)       # the new file starts with a header again

    def test_unwritable_file_keeps_the_table_working(self):
        bad = cl.ClientLog({"path": "/nonexistent_dir_abrcam/x.csv"}, clock=self.clock)
        self.assertEqual(bad.ingest(post())[0], 200)
        snap = bad.snapshot()
        self.assertEqual(len(snap["clients"]), 1)
        self.assertIsNotNone(snap["file_error"])
        self.assertEqual(bad.csv_bytes().decode().strip().split(","), cl.FIELDS)

    def test_switched_off(self):
        off = cl.ClientLog({"enabled": False, "path": self.path}, clock=self.clock)
        self.assertEqual(off.ingest(post())[0], 404)
        self.assertFalse(os.path.exists(self.path))

    def test_reference_configs_enable_it(self):
        for name in ("config.json", "config_single720.json"):
            cfg = json.load(open(os.path.join(ROOT, "daemon", name)))
            self.assertTrue(cfg["client_log"]["enabled"], name)
            self.assertTrue(cfg["client_log"]["path"].startswith("/dev/shm/"), name)    # RAM: no SD-card wear, same as stall_log


class TestViewerApi(unittest.TestCase):
    PORT = 18098

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="abrcam_clapi_")
        os.makedirs(os.path.join(cls.base, "h"))
        cfg = json.load(open(os.path.join(ROOT, "daemon", "config.json")))
        cfg["client_log"]["path"] = os.path.join(cls.base, "clients.csv")
        cfgp = os.path.join(cls.base, "config.json")
        json.dump(cfg, open(cfgp, "w"))
        cls.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "daemon", "abrcam_daemon.py"), "--mock", "--config", cfgp, "--hls-dir", os.path.join(cls.base, "h"),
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
        shutil.rmtree(cls.base, ignore_errors=True)

    @classmethod
    def call(cls, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", cls.PORT, timeout=5)
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        h = dict(headers or {})
        if data is not None:
            h.setdefault("Content-Type", "application/json")
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, r.read())
        c.close()
        return out

    def test_post_then_table_and_csv(self):
        st, _, b = self.call("POST", "/api/clientlog", post(client="apiviewer1"), {"X-Real-IP": "192.168.1.50"})
        self.assertEqual(st, 200, b)
        st, _, b = self.call("GET", "/api/clients")
        mine = [c for c in json.loads(b)["clients"] if c["client"] == "apiviewer1"][0]
        self.assertEqual((mine["ip"], mine["level"], mine["active"]), ("192.168.1.50", "720p", True))   # nginx puts the address in X-Real-IP
        st, h, b = self.call("GET", "/api/clients.csv")
        self.assertEqual(st, 200)
        self.assertTrue(h["content-type"].startswith("text/csv"))
        self.assertIn("attachment", h["content-disposition"])
        self.assertTrue(b.decode().startswith(",".join(cl.FIELDS)))
        self.assertIn("apiviewer1", b.decode())

    def test_the_post_goes_through_the_same_checks_as_every_other_post(self):
        self.assertEqual(self.call("POST", "/api/clientlog", json.dumps(post(client="plain0001")), {"Content-Type": "text/plain"})[0], 415)
        st, _, _ = self.call("POST", "/api/clientlog", post(client="cross00001"), {"Origin": "https://evil.example"})
        self.assertEqual(st, 403)
        self.assertEqual(self.call("POST", "/api/clientlog", b"{not json")[0], 400)
        st, _, b = self.call("GET", "/api/clients")
        names = [c["client"] for c in json.loads(b)["clients"]]
        self.assertNotIn("plain0001", names)
        self.assertNotIn("cross00001", names)


class TestViewerPageMarkup(unittest.TestCase):
    def test_page_has_the_viewers_table_and_loads_the_script_before_app_js(self):
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
        for ident in ("viewers-card", "viewers-body", "viewers-count", "viewers-csv", "toggle-viewers", "csv", "log-csv"):
            self.assertIn(f'id="{ident}"', html, ident)
        self.assertLess(html.index("clients.js"), html.index("app.js"))

    def test_app_only_hands_over_its_row_and_the_csv_schema_is_unchanged(self):
        js = open(os.path.join(ROOT, "web", "app.js"), encoding="utf-8").read()
        self.assertIn("window.viewerReport.push(row, { reloads: reconnects })", js)
        for col in ("t_s", "clock", "level", "decoded", "level_kbps", "est_kbps", "frag_kbps", "buffer_s", "latency_s", "dropped", "stalls", "switches", "mode"):
            self.assertIn(col, js)
        i = js.index("const row = {")
        block = js[i:js.index("};", i)]
        keys = re.findall(r"^\s+(\w+):", block, re.M)                      # "stalls, switches," and "why" are written in short form
        old13 = ["t_s", "clock", "level", "decoded", "level_kbps", "est_kbps", "frag_kbps", "buffer_s", "latency_s", "dropped", "mode"]
        added = ["ttfb_ms", "load_pct", "down_below_kbps", "up_above_kbps", "up_streak", "hold_left_s", "wait_s", "req_s", "dl_level"]
        self.assertEqual(keys, old13 + added)                                # the old columns keep their order; new ones come last
        self.assertIn("stalls, switches,", block)
        self.assertLess(block.index("stalls, switches,"), block.index("mode:"))
        self.assertLess(block.index("mode:"), block.index("ttfb_ms:"))
        self.assertTrue(block.rstrip().endswith("why                                                         // reason of the level change in this row (empty otherwise)"))

    def test_reporter_never_reads_the_page_numbers_it_does_not_need(self):
        js = open(os.path.join(ROOT, "web", "clients.js"), encoding="utf-8").read()
        self.assertIn("'/api/clientlog'", js)
        self.assertNotIn("document.cookie", js)
        self.assertNotIn("localStorage", js)

class TestSessionLogNetworkColumns(unittest.TestCase):
    """20/12/2026: the session log shows network quality and the reason of each switch (describe() in hybrid_abr.js, tests/test_abr_describe.js)."""

    def read(self, name):
        with open(os.path.join(ROOT, "web", name), encoding="utf-8") as f:
            return f.read()

    def test_every_new_column_is_in_the_live_table_and_the_page_has_the_summary_line(self):
        lv, html = self.read("logview.js"), self.read("index.html")
        for col in ("load_pct", "ttfb_ms", "down_below_kbps", "up_above_kbps", "up_streak", "hold_left_s", "event", "wait_s", "req_s", "dl_level"):
            self.assertIn(f"['{col}'", lv, col)
        self.assertIn('id="log-why"', html)
        css = self.read("styles.css")
        grid = re.search(r"\.lr \{ display: grid; grid-template-columns: ([^;]+);", css).group(1).split()
        self.assertEqual(len(grid), len(re.findall(r"\['\w+', '", lv.split("const COLS")[1].split("];")[0])), "grid columns and COLS differ")

    def test_waiting_for_a_segment_is_measured_from_the_player_events(self):
        app = self.read("app.js")
        self.assertIn("Hls.Events.FRAG_LOADING", app)                       # a request is open from FRAG_LOADING ...
        self.assertRegex(app, r"FRAG_LOADED, \(_, d\) => \{\s*lastFragAt = Date\.now\(\); reqOpenAt = null;")   # ... until FRAG_LOADED
        self.assertIn("FRAG_LOAD_TIMEOUT) reqOpenAt = null", app)           # or the request fails
        self.assertIn("lastFragAt = Date.now(); reqOpenAt = null; lastDlLevel = '-';", app)   # a new player starts clean
        lv = self.read("logview.js")
        self.assertIn("No segment for as long as the buffer lasts", lv)
        self.assertIn("while already downloading", lv)

    def test_controller_reports_through_describe_and_the_decision_rule_is_not_touched(self):
        js = self.read("hybrid_abr.js")
        self.assertIn("describe(this.core, data.frag.level, this.target", js)
        self.assertIn("onDecision", js)
        self.assertIn("makeController, describe }", js)
        app = self.read("app.js")
        self.assertIn("onDecision:", app)


if __name__ == "__main__":
    unittest.main(verbosity=2)
