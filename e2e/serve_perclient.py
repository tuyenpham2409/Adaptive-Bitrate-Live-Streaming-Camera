#!/usr/bin/env python3
"""Test server for SEVERAL players (week 7, T61 and T62): like serve.py, with a rate limiter per client link.

  python3 serve_perclient.py /tmp/live ../web 8099        live HLS dir (gen_live.sh), web folder, port

* /hls/master.m3u8 ...        the shared link: every player that uses this URL competes for one rate (T61)
* /hls/c1/master.m3u8 ...     the link of client c1; c2, c3 ... are separate links, one limiter each (T62). The prefix
                              stays in the relative playlist and segment URLs, so a player is tied to its link.
* /__rate?kbps=N              rate of the shared link;  /__rate?client=c1&kbps=N  rate of the link of c1 (default 100000)
* /__e2e/viewers.html         three real players in one page with a live summary (see e2e/README.md)
Limits: a constant rate per link, one FIFO queue, no packet loss, no other traffic; it models nothing of a real Wi-Fi link.
"""
import os, re, sys, time, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
LIVE = sys.argv[1]; WEB = sys.argv[2]; PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 8099
HERE = os.path.dirname(os.path.abspath(__file__))
TYPES = {".css": "text/css", ".json": "application/json", ".m3u8": "application/vnd.apple.mpegurl", ".m4s": "video/iso.segment",
         ".mp4": "video/mp4", ".html": "text/html", ".js": "application/javascript"}
links = {}; lock = threading.Lock()


def link(name):
    return links.setdefault(name, {"kbps": 100000.0, "free": 0.0})


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/__rate":
            q = parse_qs(u.query)
            link(q.get("client", ["shared"])[0])["kbps"] = float(q["kbps"][0])
            return self._send(b"ok", "text/plain", None)
        st = None
        if u.path.startswith("/hls/"):
            rest = u.path[5:]
            m = re.match(r"^(c\d+)/(.*)$", rest)
            name, rest = (m.group(1), m.group(2)) if m else ("shared", rest)
            st = link(name)
            f = os.path.join(LIVE, rest)
        elif u.path.startswith("/__e2e/"):
            f = os.path.join(HERE, os.path.basename(u.path))
        else:
            f = os.path.join(WEB, u.path.lstrip("/") or "index.html")
        if not os.path.isfile(f):
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        self._send(open(f, "rb").read(), TYPES.get(os.path.splitext(f)[1], "application/octet-stream"), st)

    def _send(self, body, ctype, st):
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache"); self.end_headers()
        i = 0
        while i < len(body):
            ch = body[i:i + 4096]; i += len(ch)
            if st is not None:
                with lock:
                    now = time.time(); start = max(now, st["free"]); st["free"] = start + len(ch) * 8 / (st["kbps"] * 1000)
                    wait = st["free"] - now
                if wait > 0:
                    time.sleep(wait)
            try:
                self.wfile.write(ch)
            except Exception:
                return


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
