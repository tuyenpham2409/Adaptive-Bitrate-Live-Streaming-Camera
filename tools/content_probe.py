#!/usr/bin/env python3
"""Content-aware bitrate probe (runs on the Pi): does a quiet scene need fewer bits than a busy one for the same picture quality?

Input: a camera recording (MJPEG in mkv, 40-60 s, e.g. made by `ffmpeg -f v4l2 -input_format mjpeg -video_size 1280x720 -framerate 30 -i /dev/video0 -t 50 -c copy cap.mkv`).
1. motion energy per second (mean absolute difference of 160x90 gray frames, numpy) -> quietest and busiest WINDOW seconds
2. each window is encoded at several bitrates with the Pi hardware H.264 encoder (h264_v4l2m2m, GOP 29, no B-frames, like the daemon)
3. PSNR / SSIM of the decoded result against the original frames (VMAF is not in this ffmpeg build), achieved bitrate
Output: probe.csv (clip, target_kbps, actual_kbps, psnr_db, ssim) and probe_energy.csv.
For the smaller renditions (--size 960x540 or 640x360 --tag 540p) the clip is scaled to that size, encoded, and the decoded result is scaled back
to 1280x720 before PSNR / SSIM, i.e. the quality a viewer sees on a 720p screen (as in tools/quality_eval.py).
Usage: content_probe.py cap.mkv --out DIR [--window 12] [--rates 500,800,1200,1800,2500] [--size 1280x720 --tag 720p]"""
import argparse, os, re, subprocess, sys, csv
import numpy as np

def run(cmd, **kw): return subprocess.run(cmd, capture_output=True, text=True, **kw)

def energy(path):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-vf", "fps=10,scale=160:90,format=gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    raw = p.stdout.read(); p.wait()
    fr = np.frombuffer(raw, np.uint8).reshape(-1, 90, 160).astype(np.float32)
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))            # per 0.1 s
    n = len(d) // 10
    return d[: n * 10].reshape(n, 10).mean(axis=1)               # per second

def window(e, w, pick):
    sums = np.convolve(e, np.ones(w), "valid") / w
    i = int(np.argmin(sums) if pick == "min" else np.argmax(sums)); return i, float(sums[i])

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("clip"); ap.add_argument("--out", required=True)
    ap.add_argument("--window", type=int, default=12); ap.add_argument("--rates", default="500,800,1200,1800,2500")
    ap.add_argument("--size", default="1280x720"); ap.add_argument("--tag", default="")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    W, H = (int(x) for x in a.size.split("x")); small = (W, H) != (1280, 720); tag = a.tag or ("" if not small else f"{H}p")
    suffix = f"_{tag}" if tag else ""
    e = energy(a.clip)
    with open(os.path.join(a.out, "probe_energy.csv"), "w") as f: f.write("second,energy\n" + "".join(f"{i},{v:.3f}\n" for i, v in enumerate(e)))
    q0, qe = window(e, a.window, "min"); m0, me = window(e, a.window, "max")
    print(f"motion energy per second: min {e.min():.2f} median {np.median(e):.2f} max {e.max():.2f}; quiet window starts at {q0} s ({qe:.2f}), busy window at {m0} s ({me:.2f})")
    rows = []
    for name, t0 in (("quiet", q0), ("busy", m0)):
        ref = os.path.join(a.out, f"ref_{name}.y4m")
        run(["ffmpeg", "-v", "error", "-y", "-ss", str(t0), "-t", str(a.window), "-i", a.clip, "-vf", "scale=1280:720,fps=30,format=yuv420p", ref])
        for r in [int(x) for x in a.rates.split(",")]:
            enc = os.path.join(a.out, f"{name}_{r}.mp4")
            src = ref
            if small:                                                       # encode at the rendition size
                src = os.path.join(a.out, f"src_{name}_{tag}.y4m")
                if not os.path.exists(src):
                    run(["ffmpeg", "-v", "error", "-y", "-i", ref, "-vf", f"scale={W}:{H}:flags=lanczos,format=yuv420p", src])
            run(["ffmpeg", "-v", "error", "-y", "-i", src, "-c:v", "h264_v4l2m2m", "-b:v", f"{r}k", "-g", "29", "-bf", "0", "-an", enc])
            dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", enc]).stdout.strip() or a.window)
            kbps = os.path.getsize(enc) * 8 / 1000 / dur
            up = "[0:v]scale=1280:720:flags=bicubic[d];" if small else ""
            dec = "[d]" if small else "[0:v]"
            m = run(["ffmpeg", "-hide_banner", "-i", enc, "-i", ref, "-lavfi",
                     f"{up}{dec}split[p][q];[1:v]split[r][t];[p][r]psnr;[q][t]ssim", "-f", "null", "-"]).stderr
            psnr = re.findall(r"PSNR.*average:([\d.]+)", m); ssim = re.findall(r"SSIM.*All:([\d.]+)", m)
            rows.append(dict(size=a.size, clip=name, target_kbps=r, actual_kbps=round(kbps), psnr_db=float(psnr[-1]) if psnr else float("nan"), ssim=float(ssim[-1]) if ssim else float("nan")))
            print(rows[-1]); os.remove(enc)
        if small and os.path.exists(os.path.join(a.out, f"src_{name}_{tag}.y4m")): os.remove(os.path.join(a.out, f"src_{name}_{tag}.y4m"))
        os.remove(ref)
    with open(os.path.join(a.out, f"probe{suffix}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

if __name__ == "__main__": main()
