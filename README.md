# Adaptive-Bitrate Live Streaming Camera

Raspberry Pi 4 camera appliance: a USB webcam and microphone are encoded **three times at once on the Pi's hardware
H.264 block** (720p / 540p / 360p + one shared AAC), published as live HLS, and a web player with the team's
**Hybrid ABR controller** picks the rendition that fits the viewer's network.
Course project *Embedded Multimedia Systems* (HUST), project #1.
Team: Lê Hà Hải Vân (20233886), Phạm Minh Tuyên (20233885), Đỗ Đại Doanh (20233837).

```
USB webcam (MJPEG 720p30) ──> jpegdec (CPU) ─> 3 x v4l2convert ─> 3 x v4l2h264enc   (scale + encode on the Pi 4 V4L2 M2M hardware)
USB mic ──> one AAC encoder ────────────────────────────┐                          │
                                                        v                          v
                                   GStreamer daemon (daemon/abrcam_daemon.py) ─> 3 x hlssink2, 1 s MPEG-TS segments
                                   REST API on 127.0.0.1:8080, sd_notify watchdog   in RAM (/dev/shm/hls)
                                                                                    │
                               Nginx: HTTPS / HTTP2, Basic Auth, /api/ proxy <──────┘
                                                        │
                               browser: hls.js + web/hybrid_abr.js (Hybrid ABR), live catch-up, self-healing
```

## Results (all measured on the Pi 4, raw data in `data/`, figures in `results/`)

| What | Result | Test |
|---|---|---|
| CPU for 3 renditions, FFmpeg (week 4) -> GStreamer hardware path (week 5) | 225 % -> 91 % of one core, 62.5 -> 39.9 °C | T17, T24 |
| tc sweep 5 Mbit/s ... 0.7 Mbit/s ... 5 Mbit/s, Hybrid ABR, 400k 360p ladder | **0 stalls**, min buffer 1.18 s, latency 3.3-3.4 s, down-switch 4 s, up-switch 6 s | T33 |
| Same sweep, one 720p stream, no ABR | 46 stalls, picture frozen 231 of 540 s (43 %), latency up to 9.1 s | T34 |
| hls.js default ABR instead of Hybrid (week 3) | up-switch 64 s instead of 6 s | T10, T15 |
| Segment rate on the wire vs SystemC v4 model | within 2.2 % (360p 622 vs 609 kb/s) | T31 |
| 5 simultaneous 720p viewers | 12.4 Mbit/s, 0 HTTP errors | T18 |
| One-hour soak with the hardware JPEG decoder | CPU 93 %, 40.9 °C max; **3 pipeline stalls** of ~13 s | T32 |
| Two one-hour soaks with software JPEG decode (default since week 7) | **0 stalls, 0 restarts** in both, CPU 79-87 %, 38.9 °C max, RSS flat | T40 |
| Crash of the daemon (SIGKILL) | live again in 4 s (systemd `Type=notify`, `WatchdogSec=15`) | T27 |
| Quality HW encoder 720p / 540p / 360p | 43.0 / 42.1 / 40.1 dB PSNR, bitrate within 0.2 % | T21 |

Tests T8-T39 with their conditions: `docs/reports/` (weekly reports) and `docs/final_report.md`.

## Install on a Raspberry Pi 4 (Raspberry Pi OS Bookworm / Trixie)

Hardware: Pi 4 (4 GB), 5 V / 3 A supply, a UVC webcam that outputs MJPEG 1280x720 @ 30 (ours: Sonix "CyberTrack H3"),
a USB microphone or the webcam's own. Device names are discovered automatically.

    git clone https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera.git
    cd Adaptive-Bitrate-Live-Streaming-Camera
    sudo ./scripts/install.sh admin 'choose-a-password'      # apt packages, TLS cert, Nginx, systemd unit, web UI

`install.sh` installs the GStreamer / V4L2 / Nginx packages, copies `daemon/config.json` to `/etc/abrcam/config.json`
(an existing file is kept), copies `web/` to `/var/www/abrcam`, creates a self-signed certificate and the Basic-Auth
user, and enables `abrcam-daemon.service` for the user who ran `sudo` (it points at the checkout, so keep the folder).
Without a password argument `install.sh` generates a random one and prints it once (step 3 of its output): write it down. The repo is public, so it has no default password. To change it later: `sudo ./scripts/setup_tls_auth.sh admin 'new-password'`.
Then open `https://abr-cam.local/` (or the Pi's IP) and accept the certificate warning. The stream starts at boot, with no login on the Pi.

### Player URL options

| Option | Meaning |
|---|---|
| `?abr=default` | hls.js built-in ABR instead of the Hybrid controller (default `custom`) |
| `?abr=q` | experimental: tabular Q-learning policy (`web/q_policy.js`, trained in `models/abr_ml_bench.py`) instead of the Hybrid rules; falls back to Hybrid if the ladder differs from the training ladder by more than 15 % |
| `&preset=low_latency\|balanced\|quality` | Hybrid presets (default `balanced`, `buf_up` = 1.1 s) |
| `&sync=3` | live sync of 3 segments (about 3.2 s latency); 2 stalls in our tests |
| `&catchup=1` | disable live catch-up (default plays up to 1.1x after a stall) |
| `&rc=0` | disable the self-reload (default: reload after 10 s without a fragment or when the video ends). Use `rc=0` for measurements |
| `&src=URL` | other master playlist; `&cap=1` limits the rendition to the player size |

The page shows level, bandwidth estimate, buffer, latency, stalls, switches and Pi telemetry (CPU, temperature), and
can download its log as CSV (the input of `tools/abr_run_summary.py`). Below the player the **Session log** panel shows the same rows live (newest at the bottom, "follow" keeps it scrolled, "events only" lists the rendition changes and stalls; all 20 000 rows stay fast because only the visible ones are drawn). The panel has its own **Download CSV** and **Clear Log**, which do exactly what the buttons of the Stream Diagnostics card do; the **Log** button in the toolbar hides the panel. Since 20/12 every row also holds the network quality (`ttfb_ms`: time to first byte of the last segment; `load_pct`: its download time as a percentage of its playing time, over 100 means it arrives slower than it plays) and what the Hybrid controller will do (`down_below_kbps`: the level is left at once when the estimate falls below this, BANDWIDTH of the level / 0.9; `up_above_kbps`: the next level is considered from this estimate on, BANDWIDTH of the next level / 0.85; `up_streak`: segments in a row that met the up conditions, 3 are needed; `hold_left_s`: seconds left of the 6 s hold after a down-switch; `why`: the reason, filled in the row where the level changed). A line above the table says the same in words. Three more columns show what the player is waiting for: `wait_s` (seconds since the last segment finished; as long as `buffer_s` and the picture stops), `req_s` (age of the segment request that is open now, `-` when none is) and `dl_level` (rendition of the newest downloaded segment: it leads `level` by about the buffer, because a switch shows on the screen only after the video ahead has played; an up-switch also needs the 6 s hold after a down-switch and 3 good segments in a row). The new columns are at the end of the CSV, the old ones are unchanged; `?abr=q`, `?abr=mlp` and the hls.js default show `-` for the thresholds.

### Configuration `/etc/abrcam/config.json`

Edit, then `sudo systemctl restart abrcam-daemon`. `daemon/config.json` is the reference (3 renditions, 1 s segments,
GOP 30); `daemon/config_single720.json` is the single-bitrate baseline used in T34.

| Key | Meaning |
|---|---|
| `renditions[]` | `name`, size, `bitrate_kbps` (video) and `bandwidth_kbps` (BANDWIDTH in `master.m3u8`, includes the 5-15 % MPEG-TS overhead; without it `(video + audio) x 1.1`) |
| `segment_duration_s`, `playlist_length`, `fps` | 1 s, 6, 30. GOP = `segment_duration_s x fps` |
| `jpeg_decoder` | `sw` (default): CPU `jpegdec`; `hw`: V4L2 `v4l2jpegdec`, which stalled the pipeline every 10-30 min on our board (T40) |
| `stall_timeout_s` | restart when a pipeline stage delivers no buffer for this long (default 5, week 7) |
| `camera_controls` | V4L2 controls applied at every start, e.g. `{"exposure_dynamic_framerate": 0}` |
| `content_aware` | content-aware bitrate (week 7), see below. `{"enabled": true, "adapt": ["720p", "540p", "360p"], "min_ratio": {"720p": 0.4, "540p": 0.4, "360p": 0.65}, "quiet_pct": 0.3, "busy_pct": 3.0, "hold_s": 3.0}` |
| `video_device`, `audio_device` | `auto` or an explicit device (`/dev/video0`, `plughw:CARD=...`) |

### Content-aware bitrate (week 7)

A quiet scene needs fewer bits than a busy one for the same picture. With `"content_aware": {"enabled": true}` (on in `daemon/config.json`, off in `config_single720.json`, which is the single-bitrate baseline; `install.sh` does not overwrite an existing `/etc/abrcam/config.json`) the daemon taps the decoded video (10 frames/s, 160x90 gray), computes the share of pixels that changed (`activity_pct`) and sets the target bitrate of every encoder in `adapt` between its floor (`min_ratio` x its configured rate: 720p 2500 -> 1000, 540p 1200 -> 480, 360p 400 -> 250 kbit/s) and its configured rate: up at once, down only after `hold_s` seconds of calm and in steps of a third of the range per second. No motion data for 3 s means full bitrate. `quiet_pct` / `busy_pct` are the activity at which the rate is lowest / full: read `activity_pct` in `GET /api/health` (`content_aware` block) with the scene still and with somebody moving, and set them for your room (a flickering light or a busy background raises the quiet level; the controller then simply stays near the full rate). The floors come from measured quality curves of a quiet and a busy scene for each rendition (`tools/content_probe.py`, `docs/final_report.md` Section 4.5); `min_ratio` is a number for all or a dict per rendition. The playlist keeps the declared `BANDWIDTH`, so the player's ABR is unchanged. The change uses only the encoder control `video_bitrate`: sending the GOP controls too inserts an extra keyframe and `hlssink2` then cuts a 0.03 s segment (measured, see `docs/final_report.md` Section 4.4).

### REST API (through Nginx at `/api/`, same login)

`POST` bodies must be JSON with `Content-Type: application/json` and, when the browser sends an `Origin`, it must match the host (a cross-site form cannot restart the pipeline). `GET /api/health`, `GET /api/telemetry` (CPU, temperature, throttling, RSS, RAM disk, viewers, restarts, stalls, per-stage flow),
`GET/POST /api/camera/controls` (allow-listed V4L2 controls), `POST /api/osd` (clock overlay: only in the `--mock` pipeline; the real-camera pipeline has none and answers `ok: false`), `GET /api/snapshot` (JPEG taken before the decoder, no CPU), `POST /api/restart`.
Week 7, several viewers: `POST /api/clientlog` (each open page sends its player numbers every 5 s; `?rep=0` turns it off), `GET /api/clients` (latest row of every viewer, shown in the **Viewers** table under the session log) and `GET /api/clients.csv` (every row of every viewer, daemon clock, in `/dev/shm/abrcam_clients.csv`, capped at 20 MB; `client_log` in the configuration).

## Develop on a laptop (no Pi)

    sudo apt install python3-gi gir1.2-gstreamer-1.0 gstreamer1.0-plugins-{base,good,bad,ugly} gstreamer1.0-libav nodejs
    python3 daemon/abrcam_daemon.py --mock --hls-dir /tmp/abrcam_hls --serve-web web --port 8080   # then http://127.0.0.1:8080/

`--mock` uses test video and audio and a software encoder; the HLS output and API are the same.

## Tests

| Test | Command | Needs |
|---|---|---|
| Hybrid ABR: JavaScript = Python (4000 vectors) | `node tests/test_abr_port.js` | node |
| Daemon unit + mock end-to-end, web UI offline | `python3 tests/test_week5.py` | python3-gi, GStreamer |
| Stage flow monitor and stall recovery | `python3 tests/test_week7.py` | python3-gi, GStreamer |
| Measurement tools self-test | `python3 tests/test_tools.py` | ffmpeg, numpy, pandas |
| Shell scripts parse | `bash -n scripts/*.sh` | bash |
| Page in headless Chrome | see `e2e/README.md` | Chrome, playwright |
| Bandwidth steps (none, 5M, 2.5M, 1.2M, 0.7M and back) | `sudo scripts/tc_steps.sh wlan0 60`, then `python3 tools/abr_run_summary.py` | Pi + viewer |
| Segment rate per rendition | `scripts/seg_rates.sh 60 > seg_rates.csv` | Pi |
| One-hour soak | `scripts/soak_log.sh out.csv 3600`, then `python3 tools/stability_report.py out.csv` | Pi |
| Stall causes | `python3 tools/stall_summary.py /dev/shm/abrcam_stalls.jsonl` | Pi |
| FFmpeg against GStreamer on the same job (CPU, memory, frame rate, segments) | `sudo python3 tools/bench_pipeline.py --sequence ffmpeg-4a,gstreamer,ffmpeg-1a,gstreamer --duration 150 --out DIR` (stops and restarts the daemon service) | Pi, camera |
| Supply voltage and throttling | `abrcam-powerlog.service` writes `/var/log/abrcam/power_log.csv`; `python3 tools/power_summary.py` | Pi |
| Content-aware bitrate curves per rendition | `python3 tools/content_probe.py cap.mkv --out DIR --size 960x540 --tag 540p --rates 300,500,700,900,1200` | Pi, a camera recording |
| Viewers, A/V sync, frames, quality | `tools/viewer_load.py`, `av_sync.py`, `frame_stats.py`, `quality_eval.py` | see `docs/week4_runbook.md` |

Step-by-step board plans: `docs/week4_runbook.md`, `docs/week6_runbook.md`, final checks `docs/final_checklist.md`. Demo script: `docs/DEMO.md`.

## Operate

    systemctl status abrcam-daemon nginx          # both active
    journalctl -u abrcam-daemon -f                # 'STALL DIAG' lines name the stage that stopped
    cat /dev/shm/hls/master.m3u8                  # 3 renditions
    vcgencmd get_throttled                        # 0x0 = power and temperature fine
    sudo tc qdisc del dev wlan0 root              # remove a left-over bandwidth limit

Recovery layers: GstBus error or EOS and a silent stage (5 s) or a playlist older than 10 s restart the pipeline inside the process
(about 6-15 s); a crash or a hang of the process itself is restarted by systemd (4 s); the player reloads itself after a restart.

## Known issues

- **Hardware JPEG decoder stalls (T32, T40):** with `v4l2jpegdec` the whole pipeline went idle for ~13 s every 10-30 min. The week-7 stage monitor showed the decoder as the first stage to go silent
  (2 of 2 recorded stalls), and with software `jpegdec` the daemon ran two hours (2 x 60 min, no restart) without a stall (`data/week7/pi/b2`). Why the hardware decoder stops is not analysed;
  `docs/final_report.md` section 7. Software decode keeps the camera's MJPEG on the CPU (79-87 % of one core in total).
- **MPEG-TS overhead:** `hlssink2` writes TS (+13-15 % at 360p). `hlssink3` (fMP4) is not packaged on Raspberry Pi OS, so 360p is 400k and the margin at 0.7 Mbit/s is about 8 %.
- Self-signed certificate (browser warning); the default web password must be changed.
- Audio / video sync was measured on the FFmpeg pipeline (T19: -83.5 ms, inside ITU-R BT.1359) and not repeated on the GStreamer daemon.
- The legacy FFmpeg pipeline (`scripts/run_abr.sh`, `systemd/abr-hls.service`) is kept for the week 3-4 comparison; `install.sh` disables it.

## Repository layout

    daemon/    abrcam_daemon.py (GStreamer pipeline, REST API, watchdog, flow monitor), config.json, config_single720.json
    web/       index.html, app.js, styles.css, hybrid_abr.js (ABR controller), logview.js (live session log), clients.js (per-viewer report and Viewers table), vendor/hls.min.js (offline)
    nginx/ systemd/ scripts/   deployment (install.sh, setup_tls_auth.sh), measurement scripts (tc_steps, seg_rates, soak_log, monitor ...)
    tools/     analysis: abr_run_summary, stability_report, stall_summary, av_sync, frame_stats, quality_eval, viewer_load, bench_pipeline (FFmpeg vs GStreamer), power_log / power_summary, content_probe
    models/    UML (PlantUML), SystemC v3/v4, Python ABR models and figure scripts; see models/README.md
    tests/ e2e/ data/ results/ docs/

| Package | Owner | Main files |
|---|---|---|
| WP1 A/V capture, hardware H.264 + AAC | Đỗ Đại Doanh | `daemon/` (pipeline), `scripts/capture_check.sh`, `tools/av_sync.py`, `frame_stats.py`, `quality_eval.py` |
| WP2 HLS segmenting, server, reliability | Phạm Minh Tuyên | `nginx/`, `systemd/`, `scripts/install.sh`, `monitor.sh`, `soak_log.sh`, `tools/stability_report.py`, `viewer_load.py` |
| WP3 adaptive switching in the web player | Lê Hà Hải Vân | `web/`, `models/`, `scripts/tc_steps.sh`, `tests/`, `e2e/` |

Who did what in each week: `docs/reports/`.
