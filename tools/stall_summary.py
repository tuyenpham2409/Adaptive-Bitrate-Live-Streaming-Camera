#!/usr/bin/env python3
"""Summarise the daemon's stall log (/dev/shm/abrcam_stalls.jsonl, one JSON object per stall).

For every stall it prints which stage of the pipeline went silent first, how long each stage had been silent,
and the kernel messages seen around it. With several stalls it ends with a verdict line: the stage that was
first to go silent most often is where to look (camera, JPEG decoder, an encoder, or the microphone).

Usage (on the Pi, or after copying the file):
    python3 tools/stall_summary.py /dev/shm/abrcam_stalls.jsonl
    python3 tools/stall_summary.py stalls.jsonl --md stalls.md
"""
import argparse
import collections
import json
import sys

STAGES = {
    "cam": "USB camera / v4l2src (no MJPEG frames)",
    "dec": "hardware JPEG decoder (v4l2jpegdec)",
    "enc0": "720p hardware encoder",
    "enc1": "540p hardware encoder",
    "enc2": "360p hardware encoder",
    "mic": "ALSA microphone (alsasrc)",
    "playlist": "HLS muxer (all stages still flowed, playlist not updated)",
}


def load(path):
    events = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"line {n}: not JSON, skipped", file=sys.stderr)
    return events


def render(events):
    out = [f"stalls: {len(events)}"]
    first = collections.Counter()
    for i, e in enumerate(events, 1):
        where = e.get("first_silent_stage", "?")
        first[where] += 1
        out.append("")
        out.append(f"#{i}  {e.get('ts', '?')}  uptime {e.get('uptime_s', '?')} s  restarts so far {e.get('restarts', '?')}")
        out.append(f"    first silent stage: {where} = {STAGES.get(where, 'unknown')}  ({e.get('why', '')})")
        flow = e.get("flow", {})
        if flow:
            cells = [f"{k} {v['age_s']:.1f}s/{v['buffers']}buf" for k, v in flow.items()]
            out.append("    silent for (s) / buffers since start: " + ", ".join(cells))
        out.append(f"    playlist age {e.get('playlist_age_s')} s, throttled {e.get('throttled', 'n/a')}")
        k = e.get("kernel") or []
        out.append("    kernel: " + ("none matched" if not k else ""))
        out.extend("      " + ln for ln in k[-8:])
    if events:
        out.append("")
        top, n = first.most_common(1)[0]
        out.append(f"VERDICT: stage that went silent first: {', '.join(f'{k} x{v}' for k, v in first.most_common())}")
        if len(events) >= 3 and n == len(events):
            out.append(f"every stall began at '{top}': {STAGES.get(top, '')}")
        elif len(events) < 3:
            out.append("fewer than 3 stalls: no conclusion yet, keep the soak running")
        else:
            out.append("stalls start at different stages: suspect a shared cause (USB power or bus, V4L2 M2M block)")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--md", help="also write the summary to this file")
    a = ap.parse_args()
    try:
        events = load(a.log)
    except FileNotFoundError:
        print(f"{a.log}: not found (no stall since the last reboot?)", file=sys.stderr)
        return 1
    text = render(events)
    print(text)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write("```\n" + text + "\n```\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
