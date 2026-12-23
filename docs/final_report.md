# Adaptive-Bitrate Live Streaming Camera: Final Report

Course 20261 - Multimedia Embedded Systems (HUST). Period: week 1 to week 7 (November to December 2026).

| Item | Information |
|---|---|
| 1. Project code / number | Project #1 |
| 2. Project title | Adaptive-Bitrate Live Streaming Camera |
| 3. Project webpage | https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera (repository page with the README); the live player runs on the Pi at https://abr-cam.local/ and is reachable on the same Wi-Fi only |
| 4. Group members (MSSV) | Do Dai Doanh (20233837), Pham Minh Tuyen (20233885), Le Ha Hai Van (20233886) |
| 5. Task allocation and completion | Table below |
| 6. Progress reports submitted | 7 (one per week, weeks 1 to 7) |
| 7. Technical requirements met | 94 % of the project prompt (basis in Section 1.1) |
| 8. Public GitHub link with runnable source | https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera (public). Submitted version: branch `main`; install and run commands in Appendix A |

**Task allocation and completion** (completion of the member's work package; the percentages are the group's own estimate, made with the method of Section 1.1)

| Member and work package | Main deliverables | Done | Still open |
|---|---|---|---|
| **Do Dai Doanh**, WP1: capture and hardware encoding | USB camera and microphone capture, hardware H.264 and AAC, A/V sync, frame statistics and quality tests (T19-T21), the GStreamer Level-3 daemon and its board benchmark (T24-T28), segment rates (T31), single-bitrate baseline (T34) | 100 % | A/V sync and dim-light frame statistics (T20) on the final pipeline |
| **Pham Minh Tuyen**, WP2: segmenting, server and reliability | HLS with three renditions, nginx with HTTPS and login, systemd start, watchdogs, monitor and stability tools (T17), viewer load tool, installer, soak T32, Wi-Fi drop test, laptop access-point script, clean install (T35), README and demo | 100 % | Boot time with the final daemon |
| **Le Ha Hai Van**, WP3: player, ABR and models | Hybrid ABR controller in JavaScript and Python (4000-vector parity), web player and offline UI, UML, SystemC and Python models, bandwidth sweeps T33 and T34, stall tracing and decoder option, content-aware bitrate, session and viewer logs, security audit, learned-ABR evaluation | 100 % | None |

## Abstract

We built a camera appliance on a Raspberry Pi 4 that streams live video and sound over Wi-Fi to a web browser and keeps the picture running when the viewer's bandwidth changes. A USB webcam and microphone feed a GStreamer daemon that decodes the camera's MJPEG on the CPU, then scales and encodes the video three times (720p, 540p, 360p) on the Pi's hardware video block, encodes the audio once, and writes HLS segments to RAM. A web player with our own "Hybrid" adaptive-bitrate controller selects the rendition. With the final ladder the player went through a nine-step bandwidth sweep from 5 Mbit/s down to 0.7 Mbit/s and back with **0 stalls and a latency of 3.3-3.4 s**, while the same sweep with a single 720p stream gave **46 stalls and a frozen picture for 43 % of the time**. The daemon needs 79-87 % of one CPU core (91 % with the hardware JPEG decoder) instead of 225 % for the first FFmpeg version. The system starts at boot, is served over HTTPS with a login, and recovers from a crash in 4 s. The design was modelled with UML, SystemC and Python, and the models predicted the measured segment rates to within 2.2 %. One reliability problem appeared late: in a one-hour soak the camera pipeline stopped three times for about 13 s. A stage monitor added in week 7 showed that the hardware JPEG decoder was the first stage to go silent in both stalls it recorded, and with the decoder moved to the CPU the daemon ran for two hours (two runs of 60 minutes, 122 minutes of continuous uptime) without a stall. Why the hardware decoder stops has not been analysed. Week 7 also added a content-aware bitrate for all three renditions (in a quiet scene 720p is encoded at 1.0 to 2.5 Mbit/s instead of a fixed 2.5 Mbit/s, 540p at 0.48 to 1.2 and 360p at 0.25 to 0.4; the encoder follows the change within 1 to 2 s and the segments stay 1.02 s long; a 30-minute soak with it on had 0 stalls and 0 restarts), a live session-log panel in the web page, and a same-job benchmark that shows why we use GStreamer: FFmpeg needed 165 to 191 % of one core for the three renditions, GStreamer 82 % and evaluated two learned ABR controllers on the board: a tabular Q-learning policy gave 19 % less bitrate than the rule-based Hybrid controller in the T33 sweep, and a small neural-network policy gave 52 % more bitrate but stalled nine times against once on a fast-changing bandwidth profile (one run each), so Hybrid stays. The Pi 4 has no power sensor; the supply-voltage flags stayed clear in every test, including a run with all cores busy.

## 1. Goal and requirements

The project goal is a live camera whose stream adapts to the viewer's bandwidth. R1 to R8 below are the requirements the weekly reports worked against; they come from the project prompt (three work packages and the minimum results, listed in Section 1.1) and add the checks of reliability, models and tests.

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

### 1.1 Share of the prompt's technical requirements met

The prompt lists ten items (the minimum hardware and software, three work packages and the minimum results). Each was rated by the group from the evidence in this report; the items count equally, so the share is the mean of the ten ratings.

| Prompt item | Met | Basis |
|---|---|---|
| Raspberry Pi 4 (4 GB), USB camera, USB microphone, Wi-Fi | 100 % | 3.7 GB of RAM available; camera and microphone found automatically (T28) |
| Hardware H.264 encoder (V4L2) | 100 % | `v4l2h264enc` in GStreamer, `h264_v4l2m2m` in FFmpeg (T8, T21, T24) |
| FFmpeg (libavcodec, libavformat) | 60 % | The FFmpeg version was built and measured in weeks 3 and 4; the final pipeline is GStreamer (Section 4.8) and uses libavcodec only for AAC |
| WP1: capture with hardware H.264 and AAC | 100 % | 720p30, AAC 128 kb/s; sound 83.5 ms early, inside ITU-R BT.1359 (T19, on the FFmpeg version) |
| WP2: HLS with several renditions | 100 % | 720p, 540p, 360p, master playlist, nginx over HTTPS; DASH not done (the prompt allows HLS or DASH) |
| WP3: player that switches rendition with the bandwidth | 100 % | Own Hybrid controller; the same decision in JavaScript and Python on 4000 vectors (T15, T33) |
| Minimum result, hardware: camera node with microphone | 90 % | Runs and starts at power-on; no enclosure; boot time with the final daemon not re-measured (53 s is the FFmpeg figure, T12) |
| Minimum result, software: encoding and segmenting pipeline | 100 % | GStreamer daemon; two clean hours in the final configuration (T40) |
| Minimum result, software: web player | 100 % | hls.js 1.7.4 served offline, live statistics, CSV download |
| Minimum result, software: bitrate-versus-bandwidth test report | 88 % | Data, tables and figures in Section 4.2, not a separate document |

Mean of the ten ratings: **94 %**.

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

**Session log panel (week 7).** The player has always kept one row per second (rendition, bandwidth estimate, segment rate, buffer, latency, stalls, switches) and offered it as a CSV download. Below the video the page now also shows the same rows live (`web/logview.js`): the newest row at the bottom with a "follow" switch, an "events only" filter that lists rendition changes (up or down) and stalls, red rows for stalls, and its own Download CSV and Clear Log buttons that press the buttons of the Stream Diagnostics card, so the CSV is exactly as before. Only the rows in view are drawn (fixed row height), so the 20 000 rows that the log can hold stay fast (Section 4.1, T53). To explain *when* the player switches, each row also carries the network quality of the last segment (time to first byte; download time as a percentage of the segment's playing time, which passes 100 when the segment arrives slower than it plays) and the thresholds of the Hybrid rule at the current level: the estimate below which it leaves the level at once (BANDWIDTH of the level / 0.9), the estimate from which it considers the next one (BANDWIDTH of the next level / 0.85), how many of the 3 segments needed for an up-switch have passed, the seconds left of the 6 s hold after a down-switch, and in the row where the level changed the reason in words, for example `est 4754 >= 3580 kb/s (3043/0.85) for 3 segments; buffer 1.1 s >= 1.1 s`. A line above the table gives the same in a sentence. Three more columns show what the player is waiting for: `wait_s` (seconds since the last segment finished; when it reaches `buffer_s` the picture stops), `req_s` (age of the segment request that is open now, `-` when none is open) and `dl_level` (rendition of the newest downloaded segment). They tell two kinds of stall apart: with `req_s` growing together with `wait_s` the segment is on its way but slowly (slow link), with `req_s` at `-` nothing new has arrived at all (the source stopped, or the link is cut before the request). A switch is decided when a segment arrives and the next segment is already requested at the new rendition, but the picture (`level`) changes only after the `buffer_s` seconds ahead have played, so `dl_level` leads `level` by about the buffer (board run of 20/12, 16:47: the thresholds moved to 720p at 16:47:23, the picture showed 720p at 16:47:26). An up-switch is later still, by design: after a down-switch it waits for the 6 s hold, then for 3 good segments in a row, and one bad segment restarts the count. The numbers of the thresholds come from `describe()` in `web/hybrid_abr.js`, which only reads the controller after it has decided (the decision code and its 4000 test vectors are unchanged; `tests/test_abr_describe.js` checks the thresholds, the reasons and that nothing is modified); the new columns are appended at the end of the CSV. Checked in the page against the mock daemon (the up-switch to 720p shows its reason); a down-switch with its reason has also been seen on the board (20/12, 18:26, 720p to 540p: `est 2939 < 3381 kb/s (3043/0.9)`); the waiting columns were checked in the page against a synthetic live stream with a rate-limited link (`e2e/serve.py`), not yet on the board.

### 2.6 Content-aware bitrate (week 7)

A quiet scene needs fewer bits than a busy one for the same picture, and the hardware encoder spends its whole target bitrate either way (Section 4.5). `daemon/content_aware.py` lets the 720p encoder follow the scene:

- **Measure:** a tap behind the decoder delivers 10 frames/s of 160x90 gray to an appsink (leaky queue, it cannot block the video path). `MotionMeter` gives the share of pixels whose gray level changed by more than 12 (`activity_pct`). A subject that fills part of the picture counts, sensor noise does not.
- **Decide (once a second):** the peak of the last second is mapped linearly from `quiet_pct` (0.3 %) to `busy_pct` (3 %) onto the range between a floor and the configured bitrate of each rendition (floors 0.4, 0.4 and 0.65 of the configured rate: 2500 -> 1000, 1200 -> 475 and 400 -> 250 kbit/s; Section 4.5). Up at once; down only after `hold_s` = 3 s of calm and by at most 20 % per second. No motion data for 3 s means full bitrate (fail safe), and so does every pipeline restart.
- **Apply:** `set_rendition_bitrate()` sets the `video_bitrate` control of the running `v4l2h264enc`. Nothing else is sent (Section 4.5 shows why).
- **Scope:** all three renditions adapt by default, each with its own floor taken from its measured quality curves (`adapt` and `min_ratio` in the configuration); the master playlist keeps the declared `BANDWIDTH`, so the player's ABR sees the same ladder as before. The loop is wrapped so that an exception cannot touch the video path, and `GET /api/health` shows `content_aware` (activity, ratio, state, current bitrates, number of changes).
- **Cost:** the frame difference takes 3.2 ms in pure Python on the Pi and 0.3 ms with numpy, which the meter uses when it is installed (optional). The daemon process used 84 % and 87 % of one core with the feature off and 90 % and 90 % with it on (four 60 s measurements, numpy active): about 5 points, most of it the software scaling of the tap, not the difference. 18 unit tests (`tests/test_content_aware.py`) cover the meter, the controller (hold, steps, partial motion, fail safe) and the wiring with a running mock pipeline.

### 2.7 Log of every viewer (week 7)

The session log of Section 2.5 lives in one browser tab, so it shows only what that machine saw. With viewers on several machines, each page now also reports its player numbers to the daemon (`web/clients.js`, `daemon/client_log.py`): rendition, bandwidth estimate, segment rate, buffer, latency, dropped frames, stalls, switches, browser, screen and connection type. The Viewers table under the session log shows the latest row of every viewer, and one CSV holds all rows on the daemon's clock, so that machines with different clocks line up. A post is about 1.2 KB every 5 s per viewer. Every field is checked on the daemon (numbers clamped, text stripped of commas and formula signs, 30 rows per post, 64 viewers, 20 MB file in RAM). A web page cannot read the CPU load, battery or Wi-Fi signal of the viewer's machine; the connection type exists only in Chromium browsers; a hidden tab is throttled by the browser (the table marks it). The old session log, its CSV download and the CSV columns are unchanged, and the ABR code is not touched.

It was tested with unit tests, the mock daemon and two browser tabs (both appeared in the table within 5 s, 48 CSV rows with the right columns); it has not yet run on the Pi with viewers on other machines (Section 8).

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

Tests T1-T7 (weeks 1-2: camera, microphone and the first hardware-encoded stream) are described in the week 1 and 2 reports, which are not part of this repository. T8 to T38 are in the weekly reports in `docs/reports/`; T39 to T56 are new in week 7.

### 4.1 Overview of T8 to T62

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
| T41 | 7 | Segment rates on the second Pi (software JPEG decode, 63 segments per rendition) | 620 / 1421 / 2722 kbit/s, within 2 % of SystemC v4 (609 / 1432 / 2766) and equal to T31 on the first Pi | yes |
| T42-T45 | 7 | Nine-step sweeps on the second Pi in a cafe (public Wi-Fi), `sync=3` and `sync=4` | 0 / 2 / 3 / 1 stalls; see Section 4.4; T33 (home) stays the reference | partly |
| T46 | 7 | Supply voltage and load: six phases, 90 s each, up to all four cores busy (`tools/power_log.py`) | 0 under-voltage, frequency-cap or throttle samples; 44 C at most; daemon 0 restarts | yes |
| T47 | 7 | Board: tabular Q-learning ABR (`?abr=q`) in the T33 sweep | 0 stalls, but 19 % less bitrate than Hybrid, 10 switches against 4, stays at 540p with an unlimited link | no (not adopted) |
| T48 | 7 | Board: runtime bitrate change on the hardware encoder, rate against quality of a quiet and a busy scene | the encoder follows `video_bitrate` within 1-2 s; a quiet scene at 1.2 Mbit/s equals a busy one at 2.5 Mbit/s | yes |
| T49 | 7 | Board: three controllers on the same fast-changing bandwidth profile (8 min each) | Hybrid 915 kbit/s, 1 stall; Hybrid `responsive` 1086, 3; tiny-MLP RL policy 1389, 9 stalls | Hybrid kept |
| T50 | 7 | Board: content-aware bitrate in the daemon (live camera, 10-minute run with a viewer) | 589 segments of 1.02 s in 10 minutes (none shorter than 0.5 s), 0 stalls, 0 restarts, 4 to 17 % less 720p bitrate with a person in view, CPU +5 points | yes |
| T51 | 7 | Board: rate-quality curves of a quiet and a busy scene for all three renditions (60 s recording, hardware encoder, PSNR and SSIM on a 720p screen) and the content-aware bitrate for all three in the daemon (100 s trace) | floors 1000 / 475 / 250 kbit/s; live: segments 1.02 s, 26 / 24 / 11 % less bitrate, 0 stalls, 0 restarts | yes |
| T52 | 7 | Board: FFmpeg against GStreamer on the same job (two FFmpeg variants, the daemon, 2 runs of 120 s each) | CPU of the process 191 / 165 % (FFmpeg) against 82 % (GStreamer) of one core, memory 127 / 126 against 96 MB, 38.9 / 37.2 against 32.6 C | yes |
| T53 | 7 | Live session-log panel in the page (mock daemon, browser), CSV unchanged | 20 042 rows updated in 10 ms with 27 DOM rows; CSV 20 043 lines with the old header; Clear resets; 2 markup tests | yes |
| T54 | 7 | Board: 30-minute soak with content-aware bitrate on all renditions and one headless 720p viewer | 827 samples, 0 stalls, 0 restarts, no throttling, CPU 85 %, 34 C at most; 1766 segments per rendition of 1.016-1.027 s, none short; 49 / 45 / 21 % less bitrate in a quiet scene | yes |
| T55 | 7 | Nine-step sweep at home on the second Pi with the cafe code (content-aware off), `sync=3` | 0 stalls, minimum buffer 0.39 s, 21 level changes (T33: 4) | partly |
| T56 | 7 | The same sweep at home with the final code (content-aware on) | 0 stalls, minimum buffer 1.12 s, 22 level changes | partly |
| T57 | 7 | Viewer log on the board: four browser tabs, API through nginx with the login | 4 viewers listed with address, browser, level, estimate, buffer, stalls and state; 892 rows in the CSV; a second device (phone) not tried | yes |
| T58 | 7 | Session log on the board: thresholds and reasons of the switches | 720p to 540p at 18:26:14 with `est 2939 < 3381 kb/s (3043/0.9)`, back to 720p 8 s later; an up-switch decided at 16:47:22 shows on the screen 4 s later (buffer ahead) | yes |
| T59 | 7 | The stalls of 20/12 traced with the Pi's power log, nginx log, clock and viewer file | 16:48:47 the Pi was off (log ends 16:48:44, next boot 18:24:16); 18:27:46 a network hang of about 6 s in three viewers at once (Pi Wi-Fi transmit 1.06 and 0.79 Mbit/s, no 720p request finished for 6 s), longer than the 3 s buffer | yes |
| T60 | 7 | Waiting columns (`wait_s`, `req_s`, `dl_level`) against a synthetic stream with a rate-limited link | `req_s` as long as `wait_s` on a slow link; `dl_level` leads `level` by the buffer (4 s); a source that stops and the Pi's own page not yet tried | partly |
| T61 | 7 | Three players on one shared link (laptop, synthetic stream, constant-rate limiter), one run each | No stall; the estimates add up to 133-139 % of the link; at 2.5 Mbit/s each one player went to 720p and two stayed at 540p | partly |
| T62 | 7 | Three players, each on its own link (1.0, 2.2 and 6.0 Mbit/s), then two links swapped | 360p, 540p and 720p at the same time; after the swap only the two players moved (720p after 11 s, 360p after 7 s with 2 stalls); the third did not react | partly |

### 4.2 Bitrate against bandwidth (the main result)

The same nine-step `tc` schedule (none, 5, 2.5, 1.2, 0.7, 1.2, 2.5, 5 Mbit/s, none; 60 s each) was run with the adaptive stream (T33) and with a single 720p stream (T34), and in week 5 with the first ladder (T30). The player was Chrome on a laptop over Wi-Fi to the Pi.

What the shaping stands for: `tc` limits the outgoing rate of the Pi's `wlan0` (Pi to browser) with one constant-rate limiter and a 400 ms queue, for all viewers together. The player cannot see where a bottleneck is. It decides from the size and download time of each segment and from its buffer, so a slow link in front of the Pi looks to it like a slow link in front of the viewer. The limiter is a clean, repeatable stand-in for such a link and not a copy of a real one: a real link varies, loses packets and carries other traffic, as the cafe runs (Section 4.4) show. These sweeps had one viewer; several players are in Section 4.9.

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

### 4.4 The second Pi in a cafe (T41 to T45)

After the first Pi was replaced, the same software ran on a new board (software JPEG decode). T41 measured the segment rates (above) and T42 to T45 repeated the nine-step sweep of T33, but in a cafe on its public Wi-Fi, while T33 had been run at home. The Wi-Fi link itself was good (5 GHz, 433 Mbit/s, -55 dBm, 1 failed transmission in 798 000), but throughput and ping varied much more than at home.

| Run | Stalls | Median latency | Minimum buffer | Mean level | Switches |
|---|---|---|---|---|---|
| **T33, old Pi, home, `sync=3`** | **0** | **3.35 s** | **1.18 s** | **1919 kb/s** | **4** |
| T42, cafe, `sync=3` | 0 | 5.64 s | 3.64 s | 1916 kb/s | 4 |
| T43, cafe, `sync=3` | 2 | 3.21 s | 0.07 s | 1846 kb/s | 14 |
| T44, cafe, `sync=3`, forced-level guard | 3 | 3.49 s | 0.07 s | 1897 kb/s | 7 |
| T45, cafe, `sync=4`, guard | 1 | 4.40 s | 0.06 s | 1907 kb/s | 4 |
| T55, home, second Pi, `sync=3`, content-aware off | 0 | 2.98 s | 0.39 s | 1717 kb/s | 21 |
| T56, home, second Pi, `sync=3`, content-aware on | 0 | 3.55 s | 1.12 s | 1719 kb/s | 22 |

What the logs show: single segments that took 2.8 s or more (one 720p segment at 967 kbit/s while its neighbours ran at 6-12 Mbit/s; one 360p segment at 206 kbit/s), which no controller can hide with a buffer of 2.5 s; and a thin margin at the 0.7 Mbit/s step, where the 360p stream needs about 620 kbit/s on a link of 665 kbit/s. The Pi was not the cause: its daemon reported 0 stalls, Nginx 0 errors, and the segments left once a second. The sweeps also exposed a defect in the player. On a load error hls.js searches for another level starting from `(i + loadLevel) mod n`, which from the lowest level makes the highest one the first candidate, and writes it to `nextAutoLevel`; in T43 the controller jumped from 360p to 720p on the 1.2 Mbit/s step and the buffer drained. `web/hybrid_abr.js` now accepts a forced level only when it is at or below the current target (5 checks in `tests/test_abr_port.js`; they fail on the old code). It has not been confirmed in the browser in a case that triggered the original error. We keep T33 as the reference result, because it was measured at home.

![T55 and T56 (second Pi, at home) with T33 (first Pi, home) and T43 (cafe): rendition, buffer and latency over the nine steps.](../results/week7/fig_t55_t56_home.png)

To test the Wi-Fi explanation we repeated the sweep at home on the second Pi, once with the code of the cafe runs (T55, content-aware bitrate off) and once with the final code (T56). Both had 0 stalls (minimum buffer 0.39 s and 1.12 s; in the 0.7 Mbit/s step 0.39 s and 1.66 s), so the stalls of T43-T45 did not come back at home. The switching did: 21 and 22 level changes instead of 4, mostly 720p / 540p flapping at the 5 Mbit/s steps (and 540p / 360p at the 2.5 Mbit/s step in T56). At the 5 Mbit/s steps the bandwidth estimate was about 4500 kbit/s, 33 % above the 3381 kbit/s that Hybrid needs to stay at 720p, and, because a lower sample has weight 0.7 in the estimate, one slow segment is enough to pull it below that (the slowest tenth of the segments in the first 5 Mbit/s step ran at 3412 kbit/s or less). So the noisy cafe link explains the stalls, but not all of the switching: the second Pi at home varies more from segment to segment than the first Pi did in T33, and we did not find out why (a different Pi and Wi-Fi chip, JPEG decoding on the CPU at 85 % load, and the tbf burst are candidates; one run each). The higher buffer in T56 at the 0.7 Mbit/s step fits the smaller 360p stream of content-aware bitrate, but the state of the scene was not logged and one run cannot separate it from noise.

### 4.5 Content-aware bitrate (T48, T50 and T51)

**Can the encoder do it?** With the real camera, a `video_bitrate` change made while the pipeline was PLAYING was followed within 1 to 2 s: 2350 kbit/s at the 2.5 Mbit/s target, then 957-1108 at 1.0, 558-619 at 0.6 and 1916-2023 at 2.0 Mbit/s. (A first test with a synthetic noise source ("snow") seemed to show that the encoder ignores the change; that source hits the encoder's quantiser limit and says nothing about the camera, so the result was discarded.) The encoder spends its whole target for any content (803-806 kbit/s for a target of 800, 2506 for 2500), so a lower rate for a quiet scene must be set.

**What does a quiet scene need?** A 60 s recording (still for about 35 s, waving for about 24 s) was cut into its quietest and busiest 12 s (motion energy 0.39 against 10.5) and encoded at five rates by the hardware encoder (GOP 29, no B-frames, as in the daemon); PSNR and SSIM are measured against the original frames (this ffmpeg has no VMAF).

| Target | Quiet scene PSNR / SSIM | Busy scene PSNR / SSIM |
|---|---|---|
| 500 kbit/s | 42.43 dB / 0.9795 | 38.43 dB / 0.9659 |
| 800 kbit/s | 43.53 dB / 0.9826 | 40.73 dB / 0.9746 |
| 1200 kbit/s | 44.30 dB / 0.9844 | 42.40 dB / 0.9796 |
| 1800 kbit/s | 45.86 dB / 0.9867 | 44.29 dB / 0.9837 |
| 2500 kbit/s | 46.47 dB / 0.9878 | 45.34 dB / 0.9858 |

![Quality against bitrate for a quiet and a busy scene, and the controller replayed on the recording.](../results/week7/fig_content_aware.png)

The quiet scene reaches the quality of the busy scene at 2.5 Mbit/s with about 1.6 Mbit/s (36 % less). Replaying the controller on the recorded motion trace and reading the quality from these curves gives a mean of 1763 kbit/s instead of 2500 (29 % less) for 1.2 dB less PSNR (44.8 against 46.0 dB) and 0.002 less SSIM; in the 35 quiet seconds 1257 kbit/s (50 % less, 2.1 dB less). This is an estimate from measured curves, not an encoded stream.

**A defect found on the way.** The first integration sent `video_bitrate`, `video_gop_size` and `repeat_sequence_header` at every change, as at start-up. Every change then made the encoder insert an extra IDR frame, and `hlssink2` cut a 0.03 s segment after it: in a test with the real camera 16 of 39 segments were shorter than 0.5 s and the playlist alternated 0.036 s and 0.985 s. Sending `video_bitrate` alone left all 21 segments at 1.020-1.024 s, and the segment size followed the target (target 2500 -> 1000: 1067, 1051, 1032 kbit/s; -> 600: about 650; -> 2500: about 2580; -> 1500: about 1550, one segment late each time). The daemon sends only `video_bitrate`. The first test measured bytes only and could not have found this; the playlist had to be looked at.

**In the daemon (T50, cafe, 720p).** With a person moving all the time (activity 1 to 15 %) 85 consecutive segments were 1.019-1.025 s long, 0 shorter than 0.5 s, and the mean segment rate was 2255 kbit/s against 2722 kbit/s with the fixed rate (17 % less); the activity stayed in the moving or busy range, so this is the hard case. In a 10-minute run with one headless viewer pulling the 720p stream, the daemon wrote 589 consecutive 720p segments of 1.018-1.026 s (0 shorter than 0.5 s); the controller spent 65 % of the time in the busy, 35 % in the moving and 0 % in the quiet state, the mean 720p segment rate was 2604 kbit/s against 2722 with the fixed rate (4 % less) and the lowest segment rate was 1326 kbit/s. The viewer fetched 590 segments without an error, the daemon reported 0 stalls and 0 restarts (127 bitrate changes), the journal had no stall, watchdog or error line, and `get_throttled` stayed 0x0. Somebody sat in front of the camera and the background had people moving, so the quiet state was never reached and the saving was small; the saving depends on the scene, as the quiet-scene estimate above shows. Not tried: a run of an hour or more.

**All three renditions (T51).** 540p and 360p needed their own floors, so the camera was recorded again (60 s, much more motion than before: only 12 % of the seconds are quiet) and each rendition was encoded at five rates with the same hardware encoder (the clip scaled to 960x540 or 640x360, then the decoded result scaled back to 1280x720 and compared with the original, i.e. what a viewer sees on a 720p screen). PSNR / SSIM:

| Rate (kbit/s) | 720p quiet | 720p busy | Rate | 540p quiet | 540p busy | Rate | 360p quiet | 360p busy |
|---|---|---|---|---|---|---|---|---|
| 500 | 44.32 / 0.9814 | 37.70 / 0.9636 | 300 | 41.80 / 0.9734 | 35.27 / 0.9166 | 150 | 39.48 / 0.9680 | 33.55 / 0.9060 |
| 800 | 44.99 / 0.9825 | 40.14 / 0.9707 | 500 | 42.77 / 0.9765 | 38.09 / 0.9399 | 200 | 40.06 / 0.9705 | 35.34 / 0.9185 |
| 1200 | 45.41 / 0.9833 | 42.10 / 0.9747 | 700 | 43.09 / 0.9774 | 39.92 / 0.9497 | 250 | 40.46 / 0.9724 | 36.56 / 0.9282 |
| 1800 | 46.60 / 0.9847 | 44.01 / 0.9777 | 900 | 43.96 / 0.9791 | 41.21 / 0.9582 | 300 | 40.73 / 0.9736 | 37.41 / 0.9390 |
| 2500 | 46.99 / 0.9856 | 44.86 / 0.9795 | 1200 | 44.18 / 0.9798 | 42.07 / 0.9638 | 400 | 41.46 / 0.9757 | 38.86 / 0.9492 |

![Quality against bitrate of a quiet and a busy scene for the three renditions; the dotted line is the chosen floor.](../results/week7/fig_content_aware_all.png)

In every rendition the quiet scene at a fraction of the rate is better than the busy scene at the full rate (720p quiet at 800 kbit/s: 44.99 dB, busy at 2500: 44.86 dB; 540p quiet at 500: 42.77 dB against busy at 1200: 42.07; 360p quiet at 150: 39.48 against busy at 400: 38.86). The floor of each rendition was chosen with a rule: the lowest rate at which the quiet scene stays within 2.6 dB PSNR and 0.005 SSIM of its own quality at the full rate. The rule gives 535, 395 and 210 kbit/s; we set the floors higher, at 1000, 475 and 250 kbit/s (0.4, 0.4 and 0.65 of the configured rate), because each curve comes from one 12 s window of one scene. Replaying the controller on the recorded motion trace (a busy recording, 44 % of the seconds with energy above 5) and reading the quality from the curves gives 15 %, 15 % and 9 % less bitrate for 0.41, 0.37 and 0.28 dB less PSNR (SSIM 0.0007 to 0.0014 less): 4100 to 3515 kbit/s of encoder targets for the whole ladder (14 % less). This is an estimate from measured curves.

In the daemon (100 s on the board, a person moving about, activity in the quiet, moving and busy ranges 11, 73 and 15 % of the time) all segments of the three renditions were 1.020-1.024 s long, none shorter than 0.5 s, the mean segment rates were 2018, 1080 and 554 kbit/s against 2722, 1421 and 620 with fixed rates (26, 24 and 11 % less), 0 stalls and 0 restarts. In the quiet state the 360p stream needs 464 kbit/s on the wire instead of 620: at the 0.7 Mbit/s step (a link of about 665 kbit/s, where the margin was only 8 % in T43 and T45) that is 70 % of the link instead of 93 %. This follows from the segment sizes; it was not tested with `tc` in a quiet scene.

**30-minute soak (T54).** With all three renditions adapting and one headless 720p viewer on the laptop, the daemon ran 29.9 minutes (827 samples) with 0 stalls, 0 restarts, no throttling and no gap above 6 s; CPU 85 % of one core (95th percentile 91 %, maximum 96 %), 32.2 C (34.0 C at most), resident memory 97 -> 98 MB (+0.9 MB/h; a run under 30 minutes gives no leak verdict). All 1766 segments of each rendition were 1.016-1.027 s long and none was shorter than 0.5 s, with 253 bitrate changes. There was little motion in the picture (quiet state 84 % of the time), so the mean segment rates were 1388, 777 and 488 kbit/s against 2722, 1421 and 620 with fixed rates (49, 45 and 21 % less). The viewer fetched 1750 segments (310 MB) with 1 request error (a segment that Nginx had already deleted, after the viewer fell 10 s behind) and 37 downloads (2.1 %) slower than a segment, the slowest 5.6 s; the playlist on the Pi was never older than 1.0 s, so this was the laptop's Wi-Fi.

Limits: two recordings of one place; PSNR and SSIM, no VMAF; one 12 s window per rendition decides each floor; the thresholds `quiet_pct` and `busy_pct` depend on the room (flicker or people in the background raise the quiet level, and the controller then stays near the full rate, which is safe but saves nothing); the declared `BANDWIDTH` in the playlist is not lowered, so the saving does not change the player's decisions, only the bytes on the link and the quality it gets at a given rate. Using it to let the player choose a higher rendition on a slow link would need the real segment size in the playlist or in the ABR, which we did not build.

### 4.6 Learned ABR controllers (T47 and T49): evaluated, not adopted

We asked whether a learned controller beats the fixed constants of Hybrid. The closed-loop simulator of week 4 was extended (`models/abr_ml_bench.py`, `abr_mlp.py`, `abr_mlp_eval.py`) and four candidates were compared on the live ladder (declared 670/1575/3043, real 620/1422/2725 kbit/s): RobustMPC (no learning), a gradient-boosting throughput predictor with the same look-ahead planner (the idea of Fugu), a tabular Q-learning policy and a 16-32-32-3 MLP trained with DQN (the idea of Pensieve), all with the reward bitrate - mu x stall seconds - switch cost. Two first runs were wrong and were thrown away: with a small stall penalty the learned controllers looked best by QoE while stalling 150 times, and a look-ahead planner with only a terminal buffer penalty plans "one more 720p segment, then drop" forever. The browser versions (`QCore`, `MLPCore` in `web/hybrid_abr.js`, tables in `web/q_policy.js`, `web/mlp_policy.js`, selected with `?abr=q` and `?abr=mlp`) give the Python decisions on 6000 test vectors each, 0 differences.

**T47, Q-learning in the T33 sweep (cafe, `sync=3`):** 0 stalls, but a mean level of 1552 kbit/s against 1916-1919 for Hybrid (T42, T33), 10 switches against 4, and it stayed at 540p in the unlimited steps (100 % and 97 %). The cause is in the table: in that state "stay at 540p" scores 13.4 and "go to 720p" 10.4, and the buffer at the decision was 3.25-3.7 s in the simulator but 3.0-3.4 s on the board, which puts the decision into a neighbouring bin where the learned values prefer staying: the policy is sensitive to a 0.3 s offset. The simulator had predicted the same stall count as Hybrid and 1 % more bitrate in this sweep.

**T49, the same fast-changing bandwidth profile for three controllers** (`scripts/tc_profile.sh`, `scripts/profiles/volatile_777.csv`: a 5 s random walk between 0.9 and 6 Mbit/s with a 3 s dip to 0.7 Mbit/s about every 40 s, 480 s; cafe, `sync=3`; one run each):

| | Hybrid `balanced` (current) | Hybrid `responsive` | Tiny-MLP RL policy |
|---|---|---|---|
| Mean level | 915 kbit/s | 1086 kbit/s (+19 %) | 1389 kbit/s (+52 %) |
| Time at 720p / 540p / 360p | 1 / 24 / 75 % | 6 / 29 / 64 % | 19 / 30 / 51 % |
| **Stalls** | **1** | 3 | **9** |
| Seconds with an empty buffer | 0 | 2 | 7 |
| Switches | 29 | 42 | 41 |
| Minimum buffer | 0.26 s | 0.03 s | 0.03 s |
| Time on a level whose BANDWIDTH exceeds the link | 16 % | 19 % | 26 % |

![The three runs on the same bandwidth profile; red markers are stalls.](../results/week7/fig_t49_volatile.png)

`responsive` is Hybrid with `n_up` 1, `hold` 2 s, `m_up` 0.9 (a preset in `hybrid_abr.js`, not the default). The simulator had predicted 856, 987 and 1383 kbit/s and 2.3, 2.4 and 6.6 stalls per run for the three, so the bitrates agree with the board and the board stalled somewhat more than predicted. The learned policy buys 52 % more bitrate with nine times the stalls. For a live camera whose headline result is no stall (T33), we keep Hybrid `balanced`. Each cell is one run on a noisy link, so the 1 / 3 / 9 stall counts are an indication, not statistics; `responsive` in particular needs repeated runs before it could be called better or worse.

### 4.7 Supply voltage and load (T46, logged through T50)

The Pi 4 has no current or power sensor and no ADC on its 5 V input (`vcgencmd pmic_read_adc` exists only on the Pi 5), so watts and the real input voltage cannot be measured on the board. What the firmware reports, and what `tools/power_log.py` records every 2 s (running on the board as a service since 19 December, 3474 samples by 16:56), is `get_throttled` (bit 0 input under 4.63 V now, bit 1 frequency capped, bit 2 throttled, bit 3 soft temperature limit, and the same events since boot), the SoC rail voltages (they show the clock changing between 0.85 and 0.92 V, not the supply), temperature, clock, CPU, memory and Wi-Fi throughput. T46 marked six phases (a 40 s cool-down is not in the table):

| Phase (about 90 s) | CPU (share of all four cores) | Temperature (max) | ARM clock | Under-voltage / cap / throttle samples |
|---|---|---|---|---|
| Stream, one browser viewer (720p) | 23 % | 31.6 C | 1761 MHz mean | 0 |
| Plus two headless viewers (8.9 Mbit/s Wi-Fi tx) | 26 % | 31.1 C | 1800 MHz | 0 |
| Plus four busy processes (nice 19) | **99.4 %** | **44.3 C** | 1800 MHz | 0 |
| Daemon stopped, camera idle | 0.5 % | 30.1 C | 666 MHz | 0 |
| Daemon restarted, one viewer | 24 % | 31.1 C | 1742 MHz | 0 |

Over the whole log (14:58 to 16:56: 3474 samples, including the sweeps T47 and T49, the camera session, the encoding probe at up to 89 % CPU and the content-aware tests T50) the under-voltage, frequency-cap, throttle and hwmon alarm flags never rose, the sticky flags since boot stayed 0 (`get_throttled = 0x0`), and the highest temperature was 63.7 C (during the encoding probe; 29-32 C in T47, 53-58 C in T49 and T50, when the room was warmer). The supply therefore never fell under 4.63 V and the board never throttled, but this proves only the absence of a dip below that threshold; it says nothing about the margin. A USB-C power meter between the supply and the Pi is needed for watts, which would also give the energy per hour of streaming. In the evening of 19 December the Pi was restarted on another network and the temporary logger was lost, so it became a service (`systemd/abrcam-powerlog.service`, installed by `install.sh`, writing `/var/log/abrcam/power_log.csv` and surviving reboots). In its first 34 minutes (991 samples, 21:15 to 21:49) it recorded the camera sessions, the probe encodes (up to 90 % of all four cores) and the FFmpeg-against-GStreamer runs (the FFmpeg runs used about 200 % of one core, the highest temperature was 40.4 C): again no under-voltage, frequency-cap or throttle flag, `get_throttled = 0x0`. (The phase labels of the second half were not written because root may not write a file that another user owns in `/dev/shm`, so the log has one long label for the probe and benchmark runs.)

(A first version of the logger had the Wi-Fi tx and rx columns swapped; it was caught because 90 kbit/s was impossible during 5.6 Mbit/s of viewers, fixed, and the 281 rows already written were corrected.)

### 4.8 Why GStreamer and not FFmpeg (T52)

The first versions (weeks 2 to 4) used FFmpeg; from week 5 the daemon uses GStreamer. The week-5 comparison was made on the first Pi with the pipelines of that time (209 to 225 % of a core against 91 %). For the final system we repeated it as a controlled test on the second Pi: `tools/bench_pipeline.py` runs one pipeline at a time with the camera and microphone, 30 s warm-up and 120 s of measurement, and reads the CPU time of the process from `/proc`, the system CPU, the resident memory, temperature, clock, frames per second, and the duration, size and arrival of every segment of the three renditions. The job is the same in all runs: MJPEG 1280x720 at 30 fps and AAC from the USB devices, three renditions of 2500, 1200 and 400 kbit/s with the hardware H.264 encoder (GOP 29, no B-frames), AAC 128 kbit/s, HLS with MPEG-TS segments of 1 s. Three variants, run in the order FFmpeg-4a, GStreamer, FFmpeg-1a, GStreamer, FFmpeg-4a, FFmpeg-1a (FFmpeg 7.1.5, GStreamer 1.26.2):

- **FFmpeg-4a:** one process built like `scripts/run_abr.sh` of week 4: software MJPEG decoding, software scaling, three hardware encoders, the audio encoded three times (HLS muxer with `var_stream_map`).
- **FFmpeg-1a:** the best we could make with FFmpeg: the same video chain, but the audio encoded once and the three HLS outputs fed through the `tee` muxer.
- **GStreamer:** `daemon/abrcam_daemon.py` as shipped (software JPEG decoding, hardware scaling `v4l2convert`, hardware encoders, one AAC encoder, `hlssink2`), content-aware bitrate off so that all variants have fixed rates.

| | FFmpeg-4a | FFmpeg-1a | GStreamer |
|---|---|---|---|
| CPU of the process (% of one core) | 190.8 (189.8-191.7) | 164.9 (164.5-165.3) | **82.4** (80.9-84.0) |
| CPU of the whole system (% of one core, 400 = all four) | 202.1 | 175.4 | **92.2** |
| Resident memory | 127.5 MB | 126.4 MB | **95.9 MB** |
| Highest temperature | 38.9 C | 37.2 C | **32.6 C** |
| Frames per second out of the pipeline | 30.0 (76 duplicated in 120 s) | 30.0 (76 duplicated) | 29.4 (none duplicated) |
| Segment duration (720p / 540p / 360p) | 1.000 s | 1.000 s | 1.021 s (std 0.002 s) |
| Segment rate 720p / 540p / 360p (kbit/s) | 2730 / 1402 / 584 | 2764 / 1435 / 617 | 2721 / 1421 / 620 |
| Time to the first segment of all three | 2.2 s | 2.2 s | 3.6 s |
| Short segments (< 0.5 s), dropped frames, throttling | 0, 0, none | 0, 0, none | 0, 0 (flow counters equal), none |

![CPU of the process, CPU of the system and memory of the three variants (bars: mean of two runs, dots: the runs).](../results/week7/fig_bench_ffmpeg_vs_gstreamer.png)

GStreamer needs 57 % less CPU than the FFmpeg pipeline of week 4 and 50 % less than the best FFmpeg version, uses a quarter less memory and runs 5 to 6 C cooler; the two runs of each variant agree within 2 points. Of the 26 points between FFmpeg-4a and FFmpeg-1a, all come from encoding the audio once instead of three times; the remaining 83 points between FFmpeg-1a and GStreamer are in the video chain: FFmpeg scales in software (this build has no MJPEG hardware decoder and no hardware scale filter) while the daemon hands the scaling to the V4L2 block. Both use the same hardware H.264 encoder and the same software JPEG decoder, so this is the part of the difference that the framework makes. We did not measure the scaling cost separately. With all four cores in use at 200 % FFmpeg leaves two cores for the system; the daemon leaves three. The camera delivers 29.37 frames/s, so FFmpeg's constant-rate output duplicates a frame about every 1.6 s (76 in 120 s) while the daemon passes the frames on and sets the GOP to 29; the one corrupt MJPEG frame seen in a run (FFmpeg run 5) was skipped without a stall.

Other reasons, from the repository and not from this benchmark: (1) the bitrate of a running encoder can be changed in GStreamer (`set_property` on the live element, Section 4.5) but not in a running FFmpeg process, so the content-aware bitrate is not possible with FFmpeg; (2) pad probes on every stage gave the stage monitor that traced the stalls to the hardware JPEG decoder (Section 7), FFmpeg shows only the output; (3) the daemon is one process with a notify watchdog (recovery in 4 s) and a REST API for controls, snapshots and telemetry; with FFmpeg we needed an extra watchdog that detected a hang after 15 s and recovered after 21 s (T22). In favour of FFmpeg: it is far simpler (one command against a daemon of about 1100 lines with tests), starts 1.4 s faster, produces exactly 1.000 s segments (by duplicating frames), and writes fragmented MP4, which `hlssink3` would need `gstreamer1.0-plugins-rs` for on Raspberry Pi OS. Limits of the test: two runs per variant, scene with people moving about that was not the same in each run, the GStreamer figure is for software JPEG decoding as shipped, the time of the hardware codec itself is in neither CPU number.

### 4.9 Several players: one shared link and separate links (T61, T62)

The sweeps of Section 4.2 had one viewer. To see what the controller does when several players are present we ran three real players of `web/` side by side on the laptop against a synthetic live stream with the same three rungs (BANDWIDTH 2891, 1461 and 691 kbit/s) behind a server that limits the rate (`e2e/serve_perclient.py`, `e2e/viewers.html`; numbers in `results/week7/t61_t62_several_players.csv`). It is not the Pi: the limiter is a constant rate without loss, and each case was run once, for about 100 s (T61) and 130 s (T62), start-up left out.

**T61, one shared link.** The players compete for one rate, as viewers do for the Wi-Fi of the Pi when `wlan0` is limited.

| Run | Link | Level of each viewer | Switches | Stalls | Sum of the mean estimates |
|---|---|---|---|---|---|
| 1 viewer | 2.2 Mbit/s | 540p | 0 | 0 | 2124 kbit/s |
| 3 viewers | 6.6 Mbit/s (2.2 each) | 540p, 540p, 540p | 0, 0, 0 | 0 | 8772 kbit/s (133 %) |
| 3 viewers | 7.5 Mbit/s (2.5 each) | 720p, 540p, 540p | 1, 0, 0 | 0 | 10390 kbit/s (139 %) |

No player stalled; the minimum buffer was 1.5 s with one viewer and 2.3 s or more with three. The estimates add up to more than the link (133 and 139 %), because the downloads of the players are interleaved and at any moment one of them sees most of the link; and under equal conditions one player went up to 720p while the other two stayed at 540p. The result was sustainable here (the declared BANDWIDTH of the three choices adds up to 5.8 Mbit/s of the 7.5), but a link just below what such optimistic choices need could stall. We did not find such a case, and one run does not exclude it.

**T62, one link for each player.** Three players, each behind its own limiter; at 78 s the links of viewers 1 and 3 were swapped.

| Viewer | Own link | Steady level | After the swap | Reaction | Stalls |
|---|---|---|---|---|---|
| 1 | 1.0, then 6.0 Mbit/s | 360p | 720p | 540p after 8 s, 720p after 11 s | 0 |
| 2 | 2.2 Mbit/s, unchanged | 540p | 540p | none | 0 |
| 3 | 6.0, then 1.0 Mbit/s | 720p | 360p | 540p after 5 s, 360p after 7 s | 2 (minimum buffer 0.65 s) |

Each player took the rung that fits its own link (360p, 540p and 720p at the same time, without a switch or a stall), and when the two links were swapped only those two players moved; the third did not react. The sixfold fall at once cost viewer 3 two stalls, which the gradual steps of Section 4.2 did not.

**What it shows and what it does not.** The adaptation is a property of each player and follows its own link; players that share a link compete for it and do not split it evenly. Not tried: the same on the Pi (a `tc` class for each viewer address), a phone or another device, a link only just below the demand, and runs longer than two minutes. The real link of a viewer also varies and loses packets, which a constant-rate limiter does not (the cafe runs of Section 4.4 do).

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
| 30 minutes with content-aware bitrate on all renditions (T54) | 827 samples, 0 stalls, 0 restarts, no throttling, CPU 85 %, memory +0.9 MB/h (too short for a leak verdict), 1766 segments per rendition all 1.02 s |
| Two hours with software JPEG decode (T40, two runs of 60 min) | 1657 and 1656 samples, no gap, 0 stalls, 0 restarts, RSS 85 to 87 MB and 87 to 88 MB (+1.3 and +1.5 MB/h): the first clean runs longer than 30 min, so `stability_report.py` gives its verdict: no leak trend, no restart, no throttling |
| Player after a daemon restart | froze until F5 because `hlssink2` writes `#EXT-X-ENDLIST` while stopping; fixed in week 6, player reloads itself, restart at 17:48:13 and playing again at 17:48:17 |

### 6.1 Security and robustness audit (week 7)

Before the freeze the code base was read for mistakes. Ten of the twelve new tests in `tests/test_week7.py` fail on the committed version and pass now.

| Finding | Change |
|---|---|
| A web page on another site could send a form POST to the API and restart the pipeline (CSRF), and `OPTIONS` answered with a CORS header | POST needs `Content-Type: application/json` (415 otherwise), an `Origin` header must match the host (403), no CORS header; other devices on the LAN that open the page by IP or `abr-cam.local` are not affected (200) |
| Path check by string prefix accepted a sibling such as `hls_evil` | `os.path.commonpath` (`_inside()`) |
| A repeated `/api/telemetry` poll ran `vcgencmd` and `ss` every time | one sampler with a lock, at most one measurement per 1.5 s |
| `/api/snapshot` could return a picture from before a stall | picture older than 5 s answers "not ready" |
| `restart()` could run twice at once (bus error and watchdog) | non-blocking `_restart_lock` |
| Default web password in the repository | none: `install.sh` and `setup_tls_auth.sh` generate a random password when none is given, shown once |
| Service ran with full privileges | systemd sandbox (`NoNewPrivileges`, `ProtectSystem=full`, `ProtectHome=read-only`, kernel and cgroup protection, `RestrictAddressFamilies`, ...): `systemd-analyze security` 9.2 UNSAFE -> 6.9 MEDIUM, camera, microphone, API, telemetry and snapshot unchanged on the Pi |
| hls.js error recovery could raise the level from the lowest to the highest (T43) | forced rises ignored (Section 4.4) |

A correction to an earlier figure: the 40.1 dB PSNR in T21 belongs to the 360p stream at 500 kbit/s; the final ladder has 400 kbit/s and was not measured again.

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
- The certificate is self-signed (its name does not follow the Pi's IP) and the SD card is not read-only. The login password is random unless chosen at install time; it must be kept private.
- The cafe runs (T42 to T45) did not repeat the zero-stall result of T33. At home on the second Pi (T55, T56) the stalls did not come back, but the sweep had 21-22 level changes instead of 4 (one run each, cause not found): a more stable controller at links only 1.5 times the 720p rate (for example a slower down-switch, or the `quality` preset) was not tried.
- Content-aware bitrate: two recordings of one place, no VMAF, one 12 s window per rendition decides each floor, thresholds per room; the playlist keeps the declared BANDWIDTH; the gain at the 0.7 Mbit/s step was derived from segment sizes, not tested with `tc` (Section 4.5). The longest run with it on is 30 minutes (T54).
- The FFmpeg-against-GStreamer test has two runs per variant and a changing scene; the cost of the scaling alone was not separated (Section 4.8).
- The learned ABR controllers were tested on one fast-changing profile, one run each, and not trained on real traces; `responsive` was not repeated.
- Watts and the real 5 V input voltage were not measured (no sensor on the Pi 4, no USB-C meter used).
- WebRTC for latency below 300 ms was not built; HLS gives 3.3-3.4 s.
- The per-viewer log (Section 2.7) ran on the Pi with four tabs of one laptop (T57); viewers on other devices (a phone) and its CPU cost on the Pi were not measured.
- Several players were tried only on a laptop with a synthetic stream and constant-rate limiters (T61, T62, one run each, Section 4.9): the estimates of players that share a link add up to 133-139 % of it and their levels were uneven. Not tried: the Pi with a `tc` class for each viewer address, a phone, a link just below the demand, runs longer than two minutes.

## 9. Who did what

Work packages: WP1 capture and hardware encoding (Doanh), WP2 segmenting, server and reliability (Tuyen), WP3 player, ABR and models (Van). The weekly reports in `docs/reports/` list every test with its owner. Summary:

| Week | Doanh (WP1) | Tuyen (WP2) | Van (WP3) |
|---|---|---|---|
| 3 | personal contribution not written in the week-3 report | personal contribution not written in the week-3 report | three-rendition pipeline, tc tests, systemd start, Python and SystemC models, UML (T8-T14) |
| 4 | A/V sync, frame statistics, quality (T19-T21); also ran T15, T18 and T22 on the board | watchdog and health timer, monitor and stability tools (T17), viewer load tool and model, README and demo | Hybrid controller in Python and JavaScript, E2E test, tool suite, runbook (T15, T23) |
| 5 | GStreamer Level-3 daemon, board benchmark (T24-T28) | Nginx HTTPS and login, systemd notify watchdog, installer | Hybrid upgrades, offline UI, 4000-vector parity (T29) |
| 6 | segment rates T31, single-bitrate baseline T34 with Van | soak T32, Wi-Fi drop, player self-reload fix, laptop access-point script, clean install T35 | SystemC v4, ladder fix, catch-up, T33 and T34, tools, Report week 6 (T30b, T36-T38) |
| 7 | planned: dim-light T20, A/V sync on the daemon | planned: boot time with the daemon | flow monitor, stall tools, decoder option, board soaks (T40), README, final report and slides (T39, T40); cafe sweeps, security audit, supply-voltage logging, content-aware bitrate for all renditions, the live log panel, FFmpeg-against-GStreamer benchmark and the evaluation of learned ABR controllers (T41-T53) |

## 10. Conclusion

The final system meets the requirements: a Raspberry Pi 4 produces three hardware-encoded renditions with one shared audio encode, serves them over HTTPS, and the web player follows the bandwidth with no stall in a nine-step sweep from 5 to 0.7 Mbit/s at a latency of 3.3-3.4 s, where a single-bitrate stream freezes for 43 % of the time. The SystemC and Python models predicted the segment rates to 2.2 % and the pattern of stalls and switches, and they found the cause of the one stall problem of week 5 before the board did. The camera pipeline stopped by itself every 10-30 minutes in long runs; the stage monitor traced it to the hardware JPEG decoder, and with software decoding the daemon ran two hours without a stall at 79-87 % CPU. Why the hardware decoder stops is still not analysed.

## Appendix A: Reproduce

    git clone https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera.git && cd Adaptive-Bitrate-Live-Streaming-Camera
    sudo ./scripts/install.sh admin 'your-password'             # on the Pi
    node tests/test_abr_port.js && python3 tests/test_week5.py && python3 tests/test_week7.py   # on a laptop
    sudo scripts/tc_steps.sh wlan0 60                           # T33 / T34 sweep, viewer open on ?abr=custom&sync=3&rc=0
    python3 tools/abr_run_summary.py --run "T33=data/week6/pi/t33/abr_log_*.csv,data/week6/pi/t33/tc_steps_*.csv"
    python3 models/make_figs_w7.py                              # Figure of Section 7
    python3 -m unittest tests.test_content_aware                # Section 2.6 (laptop, GStreamer needed for the mock pipeline)
    python3 models/abr_ml_bench.py --ladder live --episodes 4000 --mu-stall 25 --buf-lambda 5   # Section 4.6 simulation
    sudo scripts/tc_profile.sh wlan0 scripts/profiles/volatile_777.csv 480                    # T49 profile
    python3 tools/power_summary.py data/week7/pi/power/power_log.csv                         # Section 4.7
    sudo python3 tools/bench_pipeline.py --sequence ffmpeg-4a,gstreamer,ffmpeg-1a,gstreamer --duration 120 --out DIR   # Section 4.8 (on the Pi)
    python3 models/make_figs_bench.py data/week7/pi/bench; python3 models/make_figs_content_aware.py                    # figures of 4.8 and 4.5

## Appendix B: Where the data is

| Folder | Content |
|---|---|
| `data/week3` to `data/week6` | raw logs of every board test (CSV, text) |
| `results/week3` to `results/week7` | summaries and figures |
| `data/week7/pi/` | T40 soaks, T41-T45 (second Pi), T47, T49 (`t49_*`), `power/` (supply-voltage log), `content_aware/` and `content_aware2/` (T48 and T51 probes), `bench/` (T52) |
| `models/` | models, figure scripts, UML sources and images; `abr_ml_bench.py`, `abr_mlp.py`, `abr_mlp_eval.py` (learned ABR) |
| `docs/reports/` | the weekly reports (Word) |
