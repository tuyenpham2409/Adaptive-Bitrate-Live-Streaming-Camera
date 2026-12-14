# Adaptive-Bitrate Live Streaming Camera: Final Report

Course: Embedded Multimedia Systems (HUST), project #1
Members: Do Dai Doanh (20233837), Pham Minh Tuyen (20233885), Le Ha Hai Van (20233886)
Period: week 1 to week 7 (November to December 2026). Repository: https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera

## Abstract

We built a camera appliance on a Raspberry Pi 4 that streams live video and sound over Wi-Fi to a web browser and keeps the picture running when the viewer's bandwidth changes. A USB webcam and microphone feed a GStreamer daemon that decodes the camera's MJPEG on the CPU, then scales and encodes the video three times (720p, 540p, 360p) on the Pi's hardware video block, encodes the audio once, and writes HLS segments to RAM. A web player with our own "Hybrid" adaptive-bitrate controller selects the rendition. With the final ladder the player went through a nine-step bandwidth sweep from 5 Mbit/s down to 0.7 Mbit/s and back with **0 stalls and a latency of 3.3-3.4 s**, while the same sweep with a single 720p stream gave **46 stalls and a frozen picture for 43 % of the time**. The daemon needs 79-87 % of one CPU core (91 % with the hardware JPEG decoder) instead of 225 % for the first FFmpeg version. The system starts at boot, is served over HTTPS with a login, and recovers from a crash in 4 s. The design was modelled with UML, SystemC and Python, and the models predicted the measured segment rates to within 2.2 %. One reliability problem appeared late: in a one-hour soak the camera pipeline stopped three times for about 13 s. A stage monitor added in week 7 showed that the hardware JPEG decoder was the first stage to go silent in both stalls it recorded, and with the decoder moved to the CPU the daemon ran for two hours (two runs of 60 minutes, 122 minutes of continuous uptime) without a stall. Why the hardware decoder stops has not been analysed.

## 1. Goal and requirements

The project goal is a live camera whose stream adapts to the viewer's bandwidth. The requirements below are the ones the weekly reports worked against; please check them against the course project sheet before submission.

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| R1 | Capture video and sound from a USB webcam and microphone | Done | T9, T19, T28 |
| R2 | Hardware H.264 and AAC encoding on the Pi 4 | Done: hardware scaling and H.264 encoding; JPEG decode on the CPU since week 7 | T8, T21, T24, T40 |
| R3 | Several renditions as HLS, served by a web server | Done: 720p, 540p, 360p, HTTPS | T9, T25 |
| R4 | Web player that switches rendition with the bandwidth | Done: Hybrid ABR controller | T10, T15, T30, T33 |
| R5 | Bitrate-versus-bandwidth test report, with a single-bitrate baseline | Done | Section 4.2, T33 and T34 |
| R6 | Starts at boot; recovers from faults; long-run stability | Done, one open issue | T12, T22, T27, T32, Section 7 |
| R7 | Models in UML, SystemC and Python, compared with measurements | Done | Section 3 |
| R8 | Tests of latency, A/V sync, quality, several viewers | Done | T11, T19, T21, T18 |

## 2. System architecture

### 2.1 Overview

![Level-3 hardware pipeline of the GStreamer daemon on the Raspberry Pi 4 (UML component diagram of weeks 5-6; since week 7 the decoder box `v4l2jpegdec` is the CPU `jpegdec` by default).](../models/uml/06_level3_component.png)

The MJPEG stream of the camera (1280x720 at 30 fps) is decoded on the CPU by `jpegdec` (the hardware decoder `v4l2jpegdec` is the option `jpeg_decoder: hw`, see Section 7), scaled three times by the hardware scaler (`v4l2convert`) and encoded by three `v4l2h264enc` instances; scaling and encoding run on the Broadcom V4L2 memory-to-memory block. One AAC encoder serves all three renditions. Three `hlssink2` elements write one-second MPEG-TS segments and playlists to `/dev/shm/hls` (RAM). Nginx serves the player and the segments over HTTPS with HTTP/2 and Basic Auth and forwards `/api/` to the daemon. The browser runs hls.js with our controller. A copy of the raw MJPEG frame is taken before the decoder for JPEG snapshots, which costs no CPU.

### 2.2 How the design developed

| Week | Pipeline | Result |
|---|---|---|
| 2 | One FFmpeg process, hardware encoder, fMP4 HLS, 2 s segments | Latency about 9 s |
| 3 | FFmpeg, three renditions on the hardware encoder, 1 s segments, live sync 3 | CPU 209 %, latency 3.2 s, 0 stalls, up-switch 64 s |
| 4 | Same, plus our Hybrid ABR controller and a set of measurement tools | Up-switch 6 s, CPU 225 % |
| 5 | GStreamer daemon: hardware decode, scale and encode (Level 3), one shared AAC, HTTPS, offline UI | CPU 91 %, 40 C |
| 6 | 360p lowered to 400 kb/s with BANDWIDTH that includes the TS overhead, live catch-up, self-reloading player | 0 stalls in the 700 kbit/s step (13 before) |
| 7 | Stage flow monitor, 5 s stall detection, stall log; JPEG decode moved to the CPU | Stalls traced to the hardware JPEG decoder; two hours without a stall, CPU 79-87 % (Section 7) |

![CPU, temperature and memory: FFmpeg (week 4) against the GStreamer hardware path (week 5), measured on the Pi 4.](../results/week5/fig_w5_ffmpeg_vs_gst.png)

### 2.3 Encoding ladder

| Rendition | Size | Video | Playlist BANDWIDTH | Rate on the wire (T31) |
|---|---|---|---|---|
| 720p | 1280x720 | 2500 kb/s | 3043 kb/s | 2723 kb/s |
| 540p | 960x540 | 1200 kb/s | 1575 kb/s | 1423 kb/s |
| 360p | 640x360 | 400 kb/s | 670 kb/s | 622 kb/s |

Audio is AAC 128 kb/s mono at 48 kHz. The GOP is 30 frames and the segment is 1 s; the daemon sets the encoder GOP to 29 because the webcam delivers 29.37 fps, so that a segment never overruns. The SystemC model (Section 3.2) shows that the three renditions use 80.6 % of the hardware encoder budget and that a fourth 480p rendition would take it to 100.3 %, which is why the ladder has three steps.

The lowest rendition is the critical one. MPEG-TS adds 13 to 15 % to the elementary streams at 360p because fixed costs (PAT/PMT tables, a partly filled packet for each frame) do not shrink with the bitrate. With the first ladder (360p at 500 kb/s) the 360p stream needed about 720 kb/s on the wire and could not fit the 700 kbit/s step of our test, which caused 13 stalls in T30. At 400 kb/s it needs 622 kb/s, 89 % of the link, and the step runs without a stall (T33).

### 2.4 Daemon, API and recovery

`daemon/abrcam_daemon.py` builds the GStreamer pipeline from `/etc/abrcam/config.json`, finds the camera and microphone itself, falls back to video only when no microphone is present, and offers a REST API on 127.0.0.1:8080 (health, telemetry, allow-listed camera controls, on-screen clock, snapshot, restart). Recovery works in layers:

| Layer | What it catches | Time to recover |
|---|---|---|
| GstBus error or end of stream, `/api/restart` | element failure | restart inside the process; player playing again after 4 s (T32 test) |
| Stage flow monitor (week 7) | camera, decoder, encoder or microphone delivers no buffer for 5 s | about 5 s to detect, then restart |
| Playlist age above 10 s (week 5) | anything that stops the muxer | 10-13 s to detect, then restart |
| systemd `Type=notify`, `WatchdogSec=15` | crash or hang of the whole process | 4 s (T27) |
| Player reload (week 6) | video ended or no fragment for 10 s | within the 4 s above |

![State diagram of the daemon recovery.](../models/uml/07_daemon_state.png)

### 2.5 Web player and Hybrid ABR controller

The player (`web/app.js`, `web/hybrid_abr.js`) runs hls.js 1.7.4 from a local file (no CDN) and replaces hls.js's controller with ours. The default hls.js controller is conservative: it needed 64 s to switch up after a bandwidth recovery. Our controller makes one decision for every downloaded segment:

- **Estimate:** exponential average of the segment throughput, weight 0.7 when the sample is lower and 0.35 when it is higher, with the real time to first byte taken into account.
- **Down:** at once, any number of steps, to the highest rendition whose BANDWIDTH is at most 0.9 x estimate; if the buffer is under 1 s, 0.7 x the smaller of estimate and last sample.
- **Up:** one step when 0.85 x estimate reaches the next BANDWIDTH for 3 segments in a row, the buffer is at least 1.1 s (measured after the segment is appended) and 6 s have passed since the last down-switch.
- **Start:** at 360p, or higher when the player remembers a bandwidth from the last 15 minutes (halved for safety); presets `low_latency`, `balanced` (used in all tests), `quality`.
- **Live catch-up:** after a stall the player plays up to 1.1x until the latency is back at 3 segments, which removed the 2 s of extra latency left after the T30 stalls.

The JavaScript controller and the Python reference give the same decision on all 4000 test vectors (T23, run in CI).

## 3. Modelling

The models were built before the board tests and then checked against them. Three tools were used: UML (PlantUML, 8 diagrams in `models/uml/`), SystemC 2.3.4 (`models/abr_pipeline_v3.cpp`, `models/abr_pipeline_v4.cpp`) and Python (`models/*.py`).

### 3.1 UML

Component diagrams of the FFmpeg and of the GStreamer pipeline, sequence diagrams of the ABR loop and of several viewers sharing one uplink, the state machine of the daemon recovery, and diagrams of the test set-ups (activity diagram of the test loop in week 3, measurement set-ups and owners in weeks 4 and 6). The week-7 flow monitor is described in Section 7 and is not yet in the diagrams.

### 3.2 SystemC

Version 3 models the camera, a FIFO of 8 frames, one hardware encoder shared by the three renditions (time = pixels / 62.2 Mpx/s), the segmenter, the audio branch and an HLS client that joins 300 times at random moments. Version 4 adds the exact MPEG-TS and fMP4 packing of every frame and a link check against the `tc` rate.

| Scenario (v3, 60 s simulated) | Encoder load | Dropped frames | Join latency, min / mean / max (s) | Board |
|---|---|---|---|---|
| Planned ladder, 2 s segments, sync 3 | 80.6 % | 0 / 1736 | 6.26 / 7.24 / 8.25 | 6.6 s |
| Planned ladder, 1 s segments, sync 3 (chosen) | 80.6 % | 0 / 1736 | 3.13 / 3.61 / 4.12 | 3.2 s |
| Planned ladder, 1 s segments, sync 2 | 80.6 % | 0 / 1736 | 2.13 / 2.61 / 3.12 | 2.4 s |
| With an extra 1080p rendition | 180.6 % | 767 / 1736 | 3.74 / 4.60 / 5.53 | not run |
| With an extra 480p rendition | 100.3 % | 0 / 1736 | 3.19 / 3.75 / 4.31 | not run |

| Scenario (v4) | 360p video | 360p on the wire | Load at 0.7 Mbit/s | Board (T31) |
|---|---|---|---|---|
| Week-5 ladder, TS | 500k | 712 kb/s | 1.07, does not fit | 720.3 kb/s (+1.2 %) |
| Week-5 ladder, TS with SDT table | 500k | 727 kb/s | 1.09 | -0.9 % |
| Week-5 ladder, fMP4 | 500k | 639 kb/s | 0.96 | not possible, `hlssink3` not packaged |
| Week-6 ladder, TS (chosen) | 400k | 609 kb/s | 0.92 | 622.1 kb/s (+2.2 %) |

The model has no CPU part (CPU is only measured) and assumes that an IDR frame is four times a P frame.

### 3.3 Python

`abr_sim.py` is a copy of the hls.js v1 controller (two EWMA estimators, 0.95 and 0.7 factors). Replayed on the logs of week 3 it reproduces the browser's estimate with a median error of 3.1 to 4.4 %. `abr_custom.py` is the Hybrid controller and the closed-loop player model, `multi_viewer_sim.py` shares an uplink between 1 to 8 viewers, and `w6_ladder_sim.py` runs the exact T30 schedule with the wire rates of SystemC v4.

![Closed-loop model on the week-3 schedule: link rate and rendition of the hls.js controller and the Hybrid controller.](../results/week4/fig_hybrid_timeline.png)

| Model result | Value | Board result |
|---|---|---|
| Hybrid, down-switch / up-switch after a step | 1.2 s / 3.3 s | 4-6 s / 6 s (T15, T33) |
| hls.js default, up-switch | 69-74 s | 64 s (T10) |
| Week-5 ladder on the T30 schedule | stalls only in the 700 kbit/s step | 13 stalls, only in that step (T30) |
| Week-6 ladder on the same schedule | 0 stalls, latency 2.95 s | 0 stalls, 3.35 s (T33) |
| Single 720p stream | stalls in every step at or below 2.5 Mbit/s | 46 stalls, frozen 43 % of the time (T34) |
| Latency, 1 s segments, sync 3 | 3.13-4.12 s | 3.2 s (T11) |

The models predict the pattern (which step stalls, which switches happen) and the segment rates well. They are optimistic about reaction times: the board needs 4 to 6 s where the model says 1.2 s. We did not analyse the difference further; the model has no request latency, no TCP dynamics and no time for the browser to append a segment. Its buffer is more pessimistic than the board's (0.8 s against 0.98 s in T15). Neither model includes Wi-Fi contention between different client devices.

![Closed-loop model on the T30 schedule for the week-5 and week-6 ladders.](../results/week6/fig_w6_ladder_sim.png)

## 4. Test results

Tests T1-T7 (weeks 1-2: camera, microphone and the first hardware-encoded stream) are described in the week 1 and 2 reports, which are not part of this repository. T8 to T38 are in the weekly reports in `docs/reports/`; T39 and T40 are new in week 7.

### 4.1 Overview of T8 to T40

| ID | Week | Test | Result | Pass |
|---|---|---|---|---|
| T8 | 3 | Three hardware encoders at once, 4.5 min | CPU 209 % of a core, 46-55 C, 0 dropped frames | yes |
| T9 | 3 | Playback of each rendition | 1280x720, 960x540, 640x360 with sound | yes |
| T10 | 3 | ABR under `tc` steps, 3 latency settings | 1 s, sync 3: 0 stalls, min buffer 1.49 s, down 9 s, up 64 s | yes |
| T11 | 3 | Latency | 2 s: 6.6 s; 1 s, sync 3: 3.2 s; sync 2: 2.4 s | yes |
| T12 | 3 | Start after reboot | Video after 53 s, no login (FFmpeg version) | yes |
| T13 | 3 | Python model against logs | Estimate error 3.1-4.4 % | yes |
| T14 | 3 | SystemC scenarios | Board latency inside the simulated range | yes |
| T15 | 4 | Hybrid ABR on the board, `tc` 9 x 60 s | 0 stalls, down 6/4 s, up 6 s, latency 3.11 s | yes |
| T16 | 4 | hls.js default on the board (week-3 run B) | Down 9/8 s, up 64 s, 0 stalls | yes |
| T17 | 4 | 10-minute stability run | CPU 225 %, 62.5-65.2 C, throttled 0x0, RSS flat | yes |
| T18 | 4 | 1, 2, 3, 5 viewers | 100 % 720p up to 5 viewers (12.44 Mbit/s), 0 HTTP errors | yes |
| T19 | 4 | A/V sync of three renditions | 0.0 ms between renditions, flash-beep -83.5 ms, 95 % inside ITU-R BT.1359 | yes |
| T20 | 4 | Missing and duplicated frames, dynamic frame rate | 29.37 fps, 0 % missing or duplicated, same with the control on or off | yes |
| T21 | 4 | PSNR, SSIM per rendition, hardware against x264 | 43.0 / 42.1 / 40.1 dB, bitrate within 0.2 %, 3.1-3.7x real time | yes |
| T22 | 4 | Hang watchdog (FFmpeg stopped) | Detected at 15 s, running again at 21 s | yes |
| T23 | 4 | JavaScript against Python controller | 4000 / 4000 equal decisions | yes |
| T24 | 5 | GStreamer Level-3 pipeline, 60 s | CPU 90.9 %, 39.9-41.8 C, RSS 79-85 MB | yes |
| T25 | 5 | HTTPS, login, cache headers | 301 to HTTPS, 401 without login, 200 with | yes |
| T26 | 5 | JPEG snapshot with no extra CPU | Valid 132.5 KB JPEG | yes |
| T27 | 5 | Daemon killed with SIGKILL | New process and playlists after 4 s | yes |
| T28 | 5 | Device discovery | Camera and microphone found, nothing hard-coded | yes |
| T29 | 5 | CI, E2E and parity tests | 4000/4000, 4/4 tests, `bash -n` | yes |
| T30 | 5 | Upgraded Hybrid ABR, `tc` 9 x 60 s | Switches clean, up 8 s; 13 stalls at 0.7 Mbit/s | yes, with finding |
| T31 | 6 | Segment rate on the wire per rendition | Within 2.2 % of the SystemC prediction | yes |
| T32 | 6 | One-hour soak, 30 s Wi-Fi drop | CPU 93 %, 40.9 C, never throttled; 3 pipeline stalls | partial |
| T33 | 6 | `tc` 9 x 60 s with the 400k ladder | 0 stalls, min buffer 1.18 s, latency 3.35 s | yes |
| T34 | 6 | `tc` 9 x 60 s, single 720p | 46 stalls, frozen 231 of 540 s | yes (baseline) |
| T35 | 6 | Clean clone and `install.sh` on the Pi | Exit 0 in 49 s, 3 renditions, login asked | yes |
| T36 | 6 | SystemC v4 scenarios | See Section 3.2 | yes |
| T37 | 6 | Python closed loop with SystemC rates | 0 stalls for the new ladder | yes |
| T38 | 6 | Regression and CI | 4000/4000, tools 10/10, `bash -n`, `py_compile` | yes |
| T39 | 7 | Stage flow monitor, stall log tool, decoder option and stall recovery, mock pipeline on the laptop | 14 of 14; a frozen pipeline is detected in about 2 s (timeout set to 2 s), logged and restarted | yes (laptop only) |
| T40 | 7 | Board: stage monitor with the hardware JPEG decoder (17 min), then with software `jpegdec` (two runs of 60 min) | hardware: 2 stalls, the decoder first silent both times; software: 0 stalls and 0 restarts in both runs, CPU 87 % and 79 %, 38.9 C, RSS flat | yes |

### 4.2 Bitrate against bandwidth (the main result)

The same nine-step `tc` schedule (none, 5, 2.5, 1.2, 0.7, 1.2, 2.5, 5 Mbit/s, none; 60 s each) was run with the adaptive stream (T33) and with a single 720p stream (T34), and in week 5 with the first ladder (T30). The player was Chrome on a laptop over Wi-Fi to the Pi.

| `tc` step | Model: Hybrid | Model: fixed 720p stalls | Board T33: rendition, stalls | Board T34 (720p only): stalls, frozen | T33 median latency |
|---|---|---|---|---|---|
| none | 720p | 0 | 720p, 0 | 0 | 3.41 s |
| 5 Mbit/s | 720p | 0 | 720p, 0 | 0 | 3.37 s |
| 2.5 Mbit/s | 540p | 19 | 540p, 0 | 20 (16 s) | 3.34 s |
| 1.2 Mbit/s | 360p | 24 | 360p, 0 | 2 (58 s) | 3.33 s |
| 0.7 Mbit/s | 360p | 14 | 360p, 0 | 0 (60 s) | 3.40 s |
| 1.2 Mbit/s | 360p | 24 | 360p, 0 | 0 (60 s) | 3.31 s |
| 2.5 Mbit/s | 540p | 48 | 540p, 0 | 23 (37 s) | 3.33 s |
| 5 Mbit/s | 720p | 0 | 720p, 0 | 1 | 3.35 s |
| none | 720p | 0 | 720p, 0 | 0 | 3.35 s |

![T30 (week 5), T33 (week 6, 400k ladder with live catch-up) and T34 (720p only) on the Pi 4 with the same schedule: rendition, buffer and latency.](../results/week6/fig_t33_t34_pi.png)

| Run | Stalls | Min buffer | Median latency | Mean level (playlist kb/s) | Down 540p / 360p | Up 540p / 720p |
|---|---|---|---|---|---|---|
| T30, week-5 ladder | 13 | 0.00 s | 4.38 s | 1822 kb/s | 5 s / 5 s | 9 s / 8 s |
| **T33, week-6 ladder** | **0** | **1.18 s** | **3.35 s** | 1919 kb/s | **4 s / 4 s** | **6 s / 6 s** |
| T34, 720p only | 46 | 0.00 s | 5.07 s (9.1 s max) | 3043 kb/s | none | none |

At 2.5 Mbit/s the adaptive stream plays 540p without a stall, while 720p alone needs 2.72 Mbit/s on the wire and cannot be sustained. The T34 stall count (hls.js events) understates the freezes: the picture was frozen for 231 of 540 s because long freezes count only once or twice.

### 4.3 Other board results

![Aggregate Nginx throughput and segment download time for 1, 2, 3 and 5 viewers (T18).](../results/week4/fig_t18_viewers_pi.png)

![Objective quality and encoding speed of the hardware encoder against libx264 (T21).](../results/week4/fig_t21_quality_pi.png)

The hardware encoder reached the target bitrates within 0.2 % and ran 2.5x faster than libx264 at 720p; software encoding of all three renditions would need 1/1.26 + 1/1.86 + 1/3.19 = 1.64 times real time and cannot run on the Pi.

## 5. Hardware acceleration

Week 3 and 4 ran at Level 1: the CPU decoded the MJPEG, scaled the picture three times and encoded the audio three times, and only the H.264 encoding was in hardware (225 % of one core). Week 5 moved decoding and scaling to the V4L2 block (Level 3) and encoded the audio once. With Amdahl's law, S = 1 / ((1 - p) + p/s + c), the larger accelerated fraction p and the smaller overhead gave a 2.48x lower CPU load (225 % to 90.9 %), 22.6 C lower temperature (62.5 to 39.9 C) and 35.7 % less memory (129 to 79-85 MB). The T32 soak confirmed this over an hour: mean 93 % of a core, 40.9 C at most, never throttled.

In week 7 the JPEG decoding went back to the CPU (decode in software, scaling and encoding in hardware), because the hardware decoder was the stage that stopped (Section 7). This is not a step back in CPU: over two clean hours the daemon needs 87 % and 79 % of one core (95th percentile 96 % and 92 %, 38.9 C at most), against 93 % in T32 and 99 % in a 17-minute run with the stage monitor, both with the hardware decoder. The two software runs differ by 8 points, so one figure is not precise. We did not isolate why the software path is lighter; the hardware path may cost more in system calls, and the monitor's own probes are an unmeasured part of both numbers.

## 6. Reliability

| What | Result |
|---|---|
| Start at boot | video after 53 s with the FFmpeg version (T12); not re-timed with the daemon |
| FFmpeg hang | detected at 15 s, recovered at 21 s (T22) |
| Daemon crash (SIGKILL) | recovered in 4 s (T27) |
| Viewer Wi-Fi off for 36 s (T32) | picture frozen 47 s, back 11 s after the access point returned; the Pi pipeline was not affected |
| One hour of streaming with the hardware JPEG decoder (T32) | 1625 samples with no gap; 3 pipeline stalls (Section 7) |
| Two hours with software JPEG decode (T40, two runs of 60 min) | 1657 and 1656 samples, no gap, 0 stalls, 0 restarts, RSS 85 to 87 MB and 87 to 88 MB (+1.3 and +1.5 MB/h): the first clean runs longer than 30 min, so `stability_report.py` gives its verdict: no leak trend, no restart, no throttling |
| Player after a daemon restart | froze until F5 because `hlssink2` writes `#EXT-X-ENDLIST` while stopping; fixed in week 6, player reloads itself, restart at 17:48:13 and playing again at 17:48:17 |

## 7. The camera pipeline stops by itself: traced to the hardware JPEG decoder

### 7.1 Evidence from T32

In the one-hour soak T32 (16:36 to 17:36) the pipeline stopped at 16:53:59, 17:23:07 and 17:34:19 (18, 29 and 11 minutes apart; `results/week7/t32_stall_events.csv`). Each time:

- the CPU of the daemon fell from about 90 % to 6-10 % within one 2 s sample and stayed there until the restart;
- no new segment appeared, so the playlist age rose from 0 to 11-13 s; the watchdog (limit 10 s, checked every 4 s) then restarted the pipeline, and new segments appeared about 3 s after the restart;
- nothing else moved: temperature 37 C, free memory 3.3 GB, `/dev/shm/hls` 6.4 MB, `throttled` 0x0, one connection;
- the journal had no kernel or service message, and there was no timer or cron job at those times.

![The three stalls of T32: CPU of the daemon over the hour and a 60 s window around each stall.](../results/week7/fig_w7_t32_stalls.png)

That rules out overheating, under-voltage, memory pressure or a leak, a full RAM disk, a periodic job and the Wi-Fi drop (17:06, between the stalls). What remained was a complete stop at the source or in the shared hardware, and the soak log could not say where. The journal of the Pi showed two more stalls later that day (18:33:11 and 19:54:15), again with no kernel message.

### 7.2 What was added in week 7

- **Stage flow monitor** (`FlowMonitor` in `daemon/abrcam_daemon.py`): a pad probe on the camera (`cam`), the JPEG decoder (`dec`), each of the three encoders (`enc0` to `enc2`) and the microphone (`mic`) records the time of the last buffer.
- **Stall detection after 5 s** (`stall_timeout_s`) instead of 10-13 s, and **a stall record**: the daemon writes one line to the journal (`STALL DIAG`) and to `/dev/shm/abrcam_stalls.jsonl` with the stage that went silent first, the silence of every stage, the playlist age, the throttle flags and the kernel messages of the last two minutes. `tools/stall_summary.py` turns this file into a verdict. The diagnosis runs in a thread so that it does not delay the restart.
- **Camera control at every start** (`camera_controls`): `exposure_dynamic_framerate = 0`. It was already active in the run that stalled (7.3), so it is not the fix; it is kept because it keeps the frame rate, and with it the 1 s segments, constant in a dim scene (not measured yet).
- **Decoder option** `jpeg_decoder`: `hw` (`v4l2jpegdec`) or `sw` (CPU `jpegdec` followed by the same `capssetter` colorimetry fix; scaling and encoding stay in hardware).
- `/api/health` and `/api/telemetry` show `stalls`, `jpeg_decoder` and the per-stage flow. Tests T39 (`tests/test_week7.py`) cover the monitor, the stall tool, the option and the recovery with the mock pipeline.

### 7.3 Board runs (T40, 14 December, Pi 4, same camera and scene, Wi-Fi, no `tc`)

| Run | JPEG decoder | Length | Stalls | First silent stage | CPU mean (p95) | Max temperature |
|---|---|---|---|---|---|---|
| 1 | hardware `v4l2jpegdec` | 17 min, stopped on purpose | 2 (20:15:42 after 13.4 min, 20:18:25 after 2.7 min) | `dec` both times | 99 % (118 %) | 39.4 C |
| 2 | software `jpegdec` | 60.0 min | 0, no restart, no gap | none | 87 % (96 %) | 38.9 C |
| 3 | software `jpegdec`, same daemon, no restart | 60.0 min (21:22 to 22:22) | 0, no restart, no gap | none | 79 % (92 %) | 38.9 C |

![CPU of the daemon in run 1 (hardware decoder, two stalls) and run 2 (software decoder, one hour without a stall; run 3 repeated it with the same result).](../results/week7/fig_w7_decoder_hw_vs_sw.png)

In both stalls of run 1 the camera and the microphone kept delivering buffers (silent for 0.0 s) while the decoder had been silent for 5.9 and 6.8 s, followed by the three encoders behind it. The daemon noticed after 5.9-6.8 s, instead of 11-13 s before. The kernel logged nothing about USB, the codec or power. Pictures from the software path were checked: a frame taken from the 720p segment has the same colours as a snapshot taken straight from the camera. The camera control was already set in run 1, so the only difference between the runs is the decoder. Settings, data and notes: `data/week7/pi/b2/`.

### 7.4 What this shows and what it does not

The decoder is the stage where both recorded stalls began, and with software decoding the daemon ran an hour clean while the hardware decoder had stopped every 3 to 29 minutes. At the rate of run 1 and T32 (about one stall every 15-20 minutes) the chance of one hour without a stall by luck is a few percent, and two hours in a row (122 minutes of continuous uptime) make it much smaller; this is strong evidence, not a proof. Not shown: why the hardware decoder stops (nothing in the kernel log; a defect of the Pi's `bcm2835-codec` JPEG decoder with our camera's frames is a suspect, not a finding), and that the software path stays clean over many hours or on another camera or scene. Nobody ran the hardware decoder again for comparison after the 17 minutes of run 1.

## 8. Limitations and future work

- The JPEG decoding is on the CPU. It costs nothing measurable in total CPU (79-87 %), but the pipeline is no longer "Level 3" as in week 5, and the reason the hardware decoder stops has not been found (candidates: the codec driver, or a frame from the camera that it cannot take).
- MPEG-TS costs 13 to 15 % at 360p and `hlssink3` (fMP4) is not packaged for Raspberry Pi OS, so the margin at 0.7 Mbit/s is about 8 % (it can be raised with `gstreamer1.0-plugins-rs` or a lower 360p rate such as 350k).
- A fourth 240p rendition (model: 456 kb/s, encoder load 85.5 %) was not built.
- A/V sync (T19) and the frame statistics (T20) were measured on the FFmpeg pipeline and not repeated on the daemon; the number includes about 50 ms of phone delay.
- All viewers in T18 ran on one laptop, so Wi-Fi contention between several devices was not isolated.
- The certificate is self-signed and the default login must be changed; the SD card is not read-only.
- WebRTC for latency below 300 ms was not built; HLS gives 3.3-3.4 s.

## 9. Who did what

Work packages: WP1 capture and hardware encoding (Doanh), WP2 segmenting, server and reliability (Tuyen), WP3 player, ABR and models (Van). The weekly reports in `docs/reports/` list every test with its owner. Summary:

| Week | Doanh (WP1) | Tuyen (WP2) | Van (WP3) |
|---|---|---|---|
| 3 | personal contribution not written in the week-3 report | personal contribution not written in the week-3 report | three-rendition pipeline, tc tests, systemd start, Python and SystemC models, UML (T8-T14) |
| 4 | A/V sync, frame statistics, quality (T19-T21); also ran T15, T18 and T22 on the board | watchdog and health timer, monitor and stability tools (T17), viewer load tool and model, README and demo | Hybrid controller in Python and JavaScript, E2E test, tool suite, runbook (T15, T23) |
| 5 | GStreamer Level-3 daemon, board benchmark (T24-T28) | Nginx HTTPS and login, systemd notify watchdog, installer | Hybrid upgrades, offline UI, 4000-vector parity (T29) |
| 6 | segment rates T31, single-bitrate baseline T34 with Van | soak T32, Wi-Fi drop, player self-reload fix, laptop access-point script, clean install T35 | SystemC v4, ladder fix, catch-up, T33 and T34, tools, Report week 6 (T30b, T36-T38) |
| 7 | planned: dim-light T20, A/V sync on the daemon | planned: boot time with the daemon | flow monitor, stall tools, decoder option, board soaks (T40), README, final report and slides (T39, T40) |

## 10. Conclusion

The final system meets the requirements: a Raspberry Pi 4 produces three hardware-encoded renditions with one shared audio encode, serves them over HTTPS, and the web player follows the bandwidth with no stall in a nine-step sweep from 5 to 0.7 Mbit/s at a latency of 3.3-3.4 s, where a single-bitrate stream freezes for 43 % of the time. The SystemC and Python models predicted the segment rates to 2.2 % and the pattern of stalls and switches, and they found the cause of the one stall problem of week 5 before the board did. The camera pipeline stopped by itself every 10-30 minutes in long runs; the stage monitor traced it to the hardware JPEG decoder, and with software decoding the daemon ran two hours without a stall at 79-87 % CPU. Why the hardware decoder stops is still not analysed.

## Appendix A: Reproduce

    git clone https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera.git && cd Adaptive-Bitrate-Live-Streaming-Camera
    sudo ./scripts/install.sh admin 'your-password'             # on the Pi
    node tests/test_abr_port.js && python3 tests/test_week5.py && python3 tests/test_week7.py   # on a laptop
    sudo scripts/tc_steps.sh wlan0 60                           # T33 / T34 sweep, viewer open on ?abr=custom&sync=3&rc=0
    python3 tools/abr_run_summary.py --run "T33=data/week6/pi/t33/abr_log_*.csv,data/week6/pi/t33/tc_steps_*.csv"
    python3 models/make_figs_w7.py                              # Figure of Section 7

## Appendix B: Where the data is

| Folder | Content |
|---|---|
| `data/week3` to `data/week6` | raw logs of every board test (CSV, text) |
| `results/week3` to `results/week7` | summaries and figures |
| `models/` | models, figure scripts, UML sources and images |
| `docs/reports/` | the weekly reports (Word) |
