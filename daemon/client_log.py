"""Multi-viewer log (week 7, 20/12/2026): every open web page reports its own player numbers to the daemon, so that one file shows
what each viewer's machine saw (rendition, bandwidth estimate, buffer, stalls, device and connection type).

Why it exists: the session log of web/app.js lives in one browser tab. With viewers on other machines only that machine could see or save
its numbers. Here each page sends its last few 1 Hz rows every few seconds
(POST /api/clientlog); the daemon keeps the latest row of every viewer for the live table (GET /api/clients) and appends every row to
one CSV (GET /api/clients.csv). The file is in /dev/shm by default, like the stall log: no SD-card wear, gone after a reboot.

Rules, because anyone who can log in can POST here:
  * every field is converted to a number or checked against a short pattern; free text (the browser name) is cut and stripped of
    commas, quotes and control characters, so a hostile page cannot inject CSV columns or formulas;
  * at most MAX_ROWS rows per post, one post per client per MIN_GAP_S, at most MAX_CLIENTS clients in memory (oldest forgotten),
    file size capped (rotated once to <file>.1);
  * the time column is the DAEMON's clock (the page only says how many seconds ago a row was made), so rows of different machines,
    whose clocks differ, line up.
Pure Python with no GStreamer: unit-tested in tests/test_client_log.py.
"""
from __future__ import annotations

import math
import os
import re
import threading
import time

DEFAULTS = {"enabled": True, "path": "/dev/shm/abrcam_clients.csv", "max_mb": 20, "active_s": 15}
MAX_ROWS = 30            # rows accepted in one post
MAX_CLIENTS = 64         # viewers kept in memory
MIN_GAP_S = 0.5          # one post per client per this many seconds
FIELDS = ["time", "client", "ip", "t_s", "level", "decoded", "level_kbps", "est_kbps", "frag_kbps", "buffer_s", "latency_s",
          "dropped", "stalls", "switches", "mode", "visible", "net", "dl_mbps", "rtt_ms", "reloads", "screen", "ua"]
NUM_FIELDS = {"t_s": (0, 1e7), "level_kbps": (0, 1e6), "est_kbps": (0, 1e7), "frag_kbps": (0, 1e7), "buffer_s": (0, 1e4),
              "latency_s": (0, 1e4), "dropped": (0, 1e9), "stalls": (0, 1e7), "switches": (0, 1e7)}
RE_ID = re.compile(r"^[A-Za-z0-9_-]{4,24}$")
RE_LEVEL = re.compile(r"^(?:\d{3,4}p|-)$")
RE_SIZE = re.compile(r"^\d{1,5}x\d{1,5}$")
MODES = {"custom", "auto", "manual", "q", "mlp"}
NETS = {"slow-2g", "2g", "3g", "4g", "-"}


def settings(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cfg or {}).items() if k in DEFAULTS})
    return out


def _num(x, lo: float, hi: float, nd: int = 2):
    """A finite number clamped to [lo, hi]; None when it is not a number (booleans are not numbers here)."""
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    v = min(max(v, lo), hi)
    return int(v) if nd == 0 or v == int(v) else round(v, nd)


def _text(x, n: int) -> str:
    """Printable ASCII only, no comma, quote, semicolon, newline or leading formula character; cut to n characters."""
    s = re.sub(r"[^A-Za-z0-9 ._/()+:-]", "", str(x if x is not None else ""))[:n].strip()
    return s.lstrip("=+-@ ") if s[:1] in "=+-@" else s


def clean_row(raw) -> dict | None:
    """One player row from the page -> a dict that holds only checked values; None if it is not usable."""
    if not isinstance(raw, dict):
        return None
    row: dict = {}
    for k, (lo, hi) in NUM_FIELDS.items():
        v = _num(raw.get(k), lo, hi)
        row[k] = 0 if v is None else v
    level = str(raw.get("level", "-"))
    row["level"] = level if RE_LEVEL.match(level) else "-"
    dec = str(raw.get("decoded", ""))
    row["decoded"] = dec if RE_SIZE.match(dec) else "-"
    mode = str(raw.get("mode", ""))
    row["mode"] = mode if mode in MODES else "-"
    ago = _num(raw.get("ago"), 0, 3600)
    row["ago"] = 0 if ago is None else ago
    return row


class ClientLog:
    def __init__(self, cfg: dict | None = None, clock=time.time):
        self.p = settings(cfg)
        self.clock = clock
        self.lock = threading.Lock()
        self.clients: dict[str, dict] = {}
        self.posts = 0
        self.rows_written = 0
        self.refused = 0
        self.file_error: str | None = None
        self.path = str(self.p["path"])
        self.max_bytes = int(float(self.p["max_mb"]) * 1024 * 1024)
        self._size = None

    # ---- ingest ----------------------------------------------------------------------------------------------------------------
    def ingest(self, payload, ip: str = "-") -> tuple[int, dict]:
        """(http status, answer). Never raises on bad input."""
        if not self.p["enabled"]:
            return 404, {"error": "client log is off"}
        if not isinstance(payload, dict):
            return 400, {"error": "JSON object expected"}
        cid = str(payload.get("client", ""))
        if not RE_ID.match(cid):
            return 400, {"error": "bad client id"}
        raw_rows = payload.get("rows")
        if not isinstance(raw_rows, list) or not raw_rows:
            return 400, {"error": "rows must be a non-empty list"}
        if len(raw_rows) > MAX_ROWS:
            return 413, {"error": f"at most {MAX_ROWS} rows per post"}
        now = self.clock()
        with self.lock:
            c = self.clients.get(cid)
            if c is not None and now - c["last_post"] < MIN_GAP_S:
                self.refused += 1
                return 429, {"error": "too many posts"}
            rows = [r for r in (clean_row(x) for x in raw_rows) if r is not None]
            if not rows:
                return 400, {"error": "no usable row"}
            net = str(payload.get("net", "-"))
            meta = {
                "ip": _text(ip, 45) or "-",
                "visible": 1 if payload.get("vis") in (1, True, "visible") else 0,
                "net": net if net in NETS else "-",
                "dl_mbps": _num(payload.get("dl"), 0, 100000) or 0,
                "rtt_ms": _num(payload.get("rtt"), 0, 100000, 0) or 0,
                "reloads": _num(payload.get("reloads"), 0, 1e6, 0) or 0,
                "screen": (lambda s: s if RE_SIZE.match(s) else "-")(str(payload.get("scr", ""))),
                "ua": _text(payload.get("ua"), 60) or "-",
            }
            if c is None:
                if len(self.clients) >= MAX_CLIENTS:                    # forget the viewer that has been silent longest
                    old = min(self.clients, key=lambda k: self.clients[k]["last_post"])
                    del self.clients[old]
                c = {"client": cid, "first": now, "rows": 0, "stall_rows": 0}
                self.clients[cid] = c
            c.update(meta)
            c["last_post"] = now
            c["rows"] += len(rows)
            last = rows[-1]
            c["last"] = last
            self.posts += 1
            lines = []
            for r in rows:
                rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - r["ago"])), "client": cid, **meta,
                       **{k: v for k, v in r.items() if k != "ago"}}
                lines.append(",".join(str(rec.get(f, "")) for f in FIELDS))
            self._append(lines)
        return 200, {"ok": True, "accepted": len(rows)}

    def _append(self, lines: list[str]) -> None:
        try:
            if self._size is None:
                self._size = os.path.getsize(self.path) if os.path.exists(self.path) else 0
            if self._size > self.max_bytes:                              # one backup file, then start again
                os.replace(self.path, self.path + ".1")
                self._size = 0
            new = not os.path.exists(self.path) or self._size == 0
            if new:
                self._size = 0                                           # file removed behind our back (reboot, tmpfs clean-up)
            with open(self.path, "a", encoding="utf-8") as f:
                text = ("\n".join([",".join(FIELDS)] + lines) if new else "\n".join(lines)) + "\n"
                f.write(text)
            self._size += len(text.encode("utf-8"))
            self.rows_written += len(lines)
            self.file_error = None
        except OSError as exc:                                           # the table in memory keeps working
            self.file_error = str(exc)

    # ---- read ------------------------------------------------------------------------------------------------------------------
    def snapshot(self) -> dict:
        now = self.clock()
        act = float(self.p["active_s"])
        out = []
        with self.lock:
            for c in sorted(self.clients.values(), key=lambda x: x["first"]):
                age = now - c["last_post"]
                out.append({"client": c["client"], "ip": c["ip"], "ua": c["ua"], "screen": c["screen"], "net": c["net"],
                            "dl_mbps": c["dl_mbps"], "rtt_ms": c["rtt_ms"], "visible": c["visible"], "reloads": c["reloads"],
                            "since_s": round(now - c["first"]), "age_s": round(age, 1), "active": age <= act, "rows": c["rows"],
                            **{k: c["last"][k] for k in ("level", "decoded", "est_kbps", "frag_kbps", "buffer_s", "latency_s",
                                                         "dropped", "stalls", "switches", "mode")}})
            return {"server_time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), "active": sum(1 for x in out if x["active"]),
                    "clients": out, "posts": self.posts, "rows_written": self.rows_written, "refused": self.refused,
                    "file_error": self.file_error}

    def csv_bytes(self) -> bytes:
        """The whole file (header + rows) as it is now; header only when nothing was logged yet."""
        try:
            with self.lock, open(self.path, "rb") as f:
                return f.read()
        except OSError:
            return (",".join(FIELDS) + "\n").encode("utf-8")
