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
measured. Week 7, second step: 540p and 360p were measured too (data/week7/pi/content_aware), each rendition has its own floor.
"""
from __future__ import annotations

from collections import deque

try:                                  # optional: 20 times cheaper on the Pi 4 (0.14 ms against 3.1 ms per frame)
    import numpy as np
except ImportError:                   # the daemon must run without it
    np = None

DEFAULTS = {
    "enabled": False,
    "adapt": ["720p", "540p", "360p"],   # renditions that may adapt (all three were measured, week 7)
    # lowest bitrate as a share of the configured one: a number for every rendition or a dict per rendition; a rendition that is not in
    # the dict uses 0.4. 2500 -> 1000, 1200 -> 480, 400 -> 250 kbit/s. Measured minimum (quiet scene within 2.6 dB / 0.005 SSIM of its
    # full-rate quality): 535, 395 and 210 kbit/s; the floors are above that because it is one 12 s window of one scene.
    "min_ratio": {"720p": 0.4, "540p": 0.4, "360p": 0.65},
    "quiet_pct": 0.3,         # activity (% of changed pixels) at or below which the scene counts as quiet
    "busy_pct": 3.0,          # activity at or above which the full bitrate is used
    "pixel_threshold": 12,    # gray-level difference (0-255, 160x90 image) that counts as "changed"
    "hold_s": 3.0,            # seconds of calm before the bitrate goes down
    "down_step": 1 / 3,        # largest decrease per second, as a share of the range between the floor and the full bitrate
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
    """One shared "busy level" (0 = quiet, 1 = busy) with the hold / step logic; every adapting rendition maps it between its own floor
    (min_ratio x configured bitrate) and its configured bitrate."""

    def __init__(self, renditions: list[dict], cfg: dict | None = None):
        self.p = settings(cfg)
        self.max = {r["name"]: int(r["bitrate_kbps"]) for r in renditions}
        self.adapt = [n for n in self.p["adapt"] if n in self.max]
        mr = self.p["min_ratio"]
        self.floor_ratio = {n: float(mr.get(n, 0.4) if isinstance(mr, dict) else mr) for n in self.adapt}
        self.cur = dict(self.max)                 # what the encoders were last told
        self.level = 1.0
        self.samples: deque[tuple[float, float]] = deque()
        self.last_sample = None
        self.below_since: float | None = None
        self.activity = 0.0
        self.reason = "start"
        self.changes = 0

    @property
    def ratio(self) -> float:                     # for the first adapting rendition (status / compatibility)
        n = self.adapt[0] if self.adapt else None
        return self.level if n is None else self.floor_ratio[n] + (1.0 - self.floor_ratio[n]) * self.level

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
            desired = min(max((peak - p["quiet_pct"]) / span, 0.0), 1.0)
            self.reason = "busy" if desired >= 0.99 else ("quiet" if desired <= 0.01 else "moving")
        if desired > self.level + 0.03:                      # up: at once
            self.level = desired
            self.below_since = None
        elif desired < self.level - 0.03:                    # down: after hold_s of calm, in steps
            if self.below_since is None:
                self.below_since = now
            if now - self.below_since >= p["hold_s"]:
                self.level = max(desired, self.level - p["down_step"])
        else:
            self.below_since = None
        if desired == 0.0 and self.level < 0.05:             # the dead band must not leave the level just above the floor
            self.level = 0.0
        out = {}
        for name in self.adapt:
            fr = self.floor_ratio[name]
            target = int(round(self.max[name] * (fr + (1.0 - fr) * self.level) / 25.0)) * 25   # the encoder control has 25 kbit/s steps
            target = min(max(target, int(self.max[name] * fr / 25) * 25), self.max[name])
            floor_kbps = int(self.max[name] * fr / 25) * 25
            if abs(target - self.cur[name]) >= min(p["min_change_kbps"], max(25, self.max[name] // 10)) or \
               (target in (floor_kbps, self.max[name]) and target != self.cur[name]):       # always reach the end points
                out[name] = target
        return out

    def applied(self, name: str, kbps: int) -> None:
        self.cur[name] = int(kbps)
        self.changes += 1

    def status(self) -> dict:
        return {"enabled": True, "adapt": self.adapt, "activity_pct": round(self.activity, 2), "level": round(self.level, 2),
                "ratio": round(self.ratio, 2), "state": self.reason, "bitrate_kbps": dict(self.cur), "changes": self.changes}
