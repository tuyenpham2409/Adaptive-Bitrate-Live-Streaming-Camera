"""Content-aware encoder bitrate (week 7): a quiet scene needs fewer bits than a busy one for the same picture quality.

Two small pure-Python classes, no GStreamer and no numpy, so that they can be unit-tested anywhere:

  MotionMeter        compares two 160x90 gray frames and returns the share of pixels that changed (activity, %) and the mean
                     absolute difference. A moving subject that fills only part of the picture still counts (activity is a
                     share of pixels, not a mean over the frame); sensor noise does not (small differences are ignored).
  ContentAwareRate   turns the activity of the last second into a target bitrate for the renditions that may adapt.
                     Up at once, down only after hold_s seconds of calm and in steps (so that a person who walks into the picture
                     gets the full bitrate within a second, while a short pause does not drop the quality at once).
                     No samples for stale_s seconds -> full bitrate (fail safe).

Measured on the Pi 4 (data/week7/pi/content_aware, results/week7/fig_content_aware.png): the hardware encoder follows a bitrate change made
while PLAYING within 1-2 s; at 720p a quiet scene at 1.2 Mbit/s looks like a busy scene at 2.5 Mbit/s (PSNR 44.3 dB / SSIM 0.984 against
42.4 dB / 0.980) and 1.0 Mbit/s is the floor that was measured (PSNR 43 dB, SSIM 0.982 for a quiet scene). Only the 720p rendition was
measured, so only 720p adapts by default.
"""
from __future__ import annotations

from collections import deque

try:                                  # optional: 20 times cheaper on the Pi 4 (0.14 ms against 3.1 ms per frame)
    import numpy as np
except ImportError:                   # the daemon must run without it
    np = None

DEFAULTS = {
    "enabled": False,
    "adapt": ["720p"],        # renditions that may adapt (only 720p was measured)
    "min_ratio": 0.4,         # lowest bitrate as a share of the configured one (2500 kbit/s -> 1000 kbit/s)
    "quiet_pct": 0.3,         # activity (% of changed pixels) at or below which the scene counts as quiet
    "busy_pct": 3.0,          # activity at or above which the full bitrate is used
    "pixel_threshold": 12,    # gray-level difference (0-255, 160x90 image) that counts as "changed"
    "hold_s": 3.0,            # seconds of calm before the bitrate goes down
    "down_step": 0.2,         # largest decrease per second, as a share of the configured bitrate
    "min_change_kbps": 100,   # smaller changes are not sent to the encoder
    "stale_s": 3.0,           # no motion sample for this long -> full bitrate
}
FRAME_W, FRAME_H = 160, 90
FRAME_BYTES = FRAME_W * FRAME_H


def settings(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cfg or {}).items() if k in DEFAULTS})
    return out


class MotionMeter:
    def __init__(self, pixel_threshold: int = 12, use_numpy: bool = True):
        self.thr = int(pixel_threshold)
        self.prev = None
        self.np = np if (use_numpy and np is not None) else None

    def update(self, frame: bytes) -> tuple[float, float] | None:
        """(activity_pct, mean_abs_diff) against the previous frame, None for the first frame or a frame of the wrong size."""
        if len(frame) != FRAME_BYTES:
            return None
        if self.np is not None:
            cur = self.np.frombuffer(bytes(frame), dtype=self.np.uint8).astype(self.np.int16)
            prev, self.prev = self.prev, cur
            if prev is None:
                return None
            d = self.np.abs(cur - prev)
            return 100.0 * float((d > self.thr).sum()) / FRAME_BYTES, float(d.mean())
        prev, self.prev = self.prev, bytes(frame)
        if prev is None:
            return None
        d = [abs(a - b) for a, b in zip(frame, prev)]
        thr = self.thr
        return 100.0 * sum(1 for x in d if x > thr) / FRAME_BYTES, sum(d) / FRAME_BYTES


class ContentAwareRate:
    def __init__(self, renditions: list[dict], cfg: dict | None = None):
        self.p = settings(cfg)
        self.max = {r["name"]: int(r["bitrate_kbps"]) for r in renditions}
        self.adapt = [n for n in self.p["adapt"] if n in self.max]
        self.cur = dict(self.max)                 # what the encoders were last told
        self.ratio = 1.0
        self.samples: deque[tuple[float, float]] = deque()
        self.last_sample = None
        self.below_since: float | None = None
        self.activity = 0.0
        self.reason = "start"
        self.changes = 0

    def feed(self, activity_pct: float, now: float) -> None:
        self.samples.append((now, float(activity_pct)))
        self.last_sample = now

    def _peak(self, now: float) -> float | None:
        while self.samples and now - self.samples[0][0] > 1.0:
            self.samples.popleft()
        return max((a for _, a in self.samples), default=None)

    def decide(self, now: float) -> dict[str, int]:
        """Call about once a second. Returns {rendition: kbit/s} for the renditions whose target changed enough to be sent."""
        p = self.p
        peak = self._peak(now)
        if peak is None or self.last_sample is None or now - self.last_sample > p["stale_s"]:
            desired, self.reason = 1.0, "no motion data: full bitrate"
        else:
            self.activity = peak
            span = max(p["busy_pct"] - p["quiet_pct"], 1e-6)
            level = min(max((peak - p["quiet_pct"]) / span, 0.0), 1.0)
            desired = p["min_ratio"] + (1.0 - p["min_ratio"]) * level
            self.reason = "busy" if level >= 0.99 else ("quiet" if level <= 0.01 else "moving")
        if desired > self.ratio + 0.02:                     # up: at once
            self.ratio = desired
            self.below_since = None
        elif desired < self.ratio - 0.02:                   # down: after hold_s of calm, in steps
            if self.below_since is None:
                self.below_since = now
            if now - self.below_since >= p["hold_s"]:
                self.ratio = max(desired, self.ratio - p["down_step"])
        else:
            self.below_since = None
        out = {}
        for name in self.adapt:
            target = int(round(self.max[name] * self.ratio / 25.0)) * 25     # the encoder control has 25 kbit/s steps
            target = min(max(target, int(self.max[name] * p["min_ratio"] / 25) * 25), self.max[name])
            if abs(target - self.cur[name]) >= p["min_change_kbps"] or (target == self.max[name] != self.cur[name]):
                out[name] = target
        return out

    def applied(self, name: str, kbps: int) -> None:
        self.cur[name] = int(kbps)
        self.changes += 1

    def status(self) -> dict:
        return {"enabled": True, "adapt": self.adapt, "activity_pct": round(self.activity, 2), "ratio": round(self.ratio, 2),
                "state": self.reason, "bitrate_kbps": dict(self.cur), "changes": self.changes}
