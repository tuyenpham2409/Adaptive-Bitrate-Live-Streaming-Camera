# PROGRESS REPORT

Course: Embedded Multimedia Systems

Project #: 1

Project title: Adaptive-Bitrate Live Streaming Camera

Design thinking page (e.g. Figma): Figma

Task management page (e.g. JIRA): Jira

Members: Do Dai Doanh 20233837;  Pham Minh Tuyen 20233885;  Le Ha Hai Van 20233886

Reported working period: from 14/12/2026 (evening, directly after the last test of the week-6 report, T35) to 20/12/2026 (week 7; code freeze 22/12/2026)

## 1. Latest progress

### a. Overall summary

The week-6 report ended with the camera pipeline stalling three times in the one-hour soak T32 (cause unknown, "to be investigated with GStreamer debug logs in week 7"), four more open issues (MPEG-TS overhead and the 8 % margin at 0.7 Mbit/s, the SystemC frame-size assumption, the unmeasured effect of live catch-up, `main` on GitHub still at week 3), the unfinished final report, presentation, Figma and Jira, four tasks for the next period (merge and tag v1.0 and check a clean clone, final report draft, a 12-minute presentation, optionally a 240p rendition or `hlssink3`) and one milestone: v1.0 on `main` with the board results, a full report draft and a first recording by 22/12/2026. Week 7 starts there. Table 1 lists every item of that ending and where it stands now.

The first item was solved at once. A probe on every stage of the pipeline (`FlowMonitor` in the daemon) showed, on the board, that the hardware JPEG decoder (`v4l2jpegdec`) was the first stage to go silent in both stalls that it recorded (T40); with the JPEG decoded on the CPU the daemon ran two hours (two runs of 60 min, 122 min of continuous uptime) with 0 stalls and 0 restarts, at 79-87 % of one core, and software decoding is now the default. Then the system was moved to a second Pi and tested in a cafe (T41-T45): the nine-step sweep was not as clean as T33 at home (0 to 3 stalls), the logs pointed at single slow segments on the public Wi-Fi and at the thin margin at 0.7 Mbit/s, and they exposed a defect in the player (hls.js could force the highest level from 360p), which was fixed. The code base was audited (security and robustness, Section 2, Activity 3), and we added content-aware bitrate for all three renditions, a live session-log panel in the web page and a supply-voltage logger. Two questions that the project had left open were answered with measurements on the board: why GStreamer and not FFmpeg (T52: 82 % of one core against 165-191 %), and whether a learned ABR controller beats the rule-based Hybrid controller (T47, T49: it raises the bitrate but stalls 3 to 9 times as often, so Hybrid stays). The final report (Markdown and Word) was written, README and checklist updated, and the work is on `origin/week6`. The long-run and home checks that followed (a 30-minute soak with content-aware bitrate: 0 stalls, 0 restarts; the nine-step sweep at home: 0 stalls with and without content-aware bitrate, but 21-22 level changes against 4 in T33) are T54-T56 in Table 2.

Cumulative progress: about 97 % (all components, models, board tests and the final report are done; the pull request, the merge to `main`, tag v1.0 and the clean-clone check, the dim-light T20 and the boot-time measurement remain).

Table 1: the end of the week-6 report, item by item, and the state at the end of week 7.

| Item left by the week-6 report | State now | Where |
|---|---|---|
| Pipeline stopped 3 times in T32, cause unknown | **Solved.** Hardware JPEG decoder is the first stage silent in 2 of 2 recorded stalls; software decoding: 0 stalls in two runs of 60 min. Why the hardware decoder stops is still unknown | T39, T40; final report Section 7 |
| MPEG-TS costs 13-15 % at 360p; `hlssink3` not packaged; margin at 0.7 Mbit/s about 8 % | **Not removed.** The margin mattered: T43 and T45 stalled at the 0.7 Mbit/s step on a noisy link. In a quiet scene content-aware bitrate lowers the 360p stream to 464 kbit/s on the wire (70 % of the link instead of 93 %, from segment sizes; not yet tested with `tc`) | T42-T45, T51; Sections 4.4, 4.5 |
| SystemC v4 frame-size assumption checked by T31 only; no CPU part | Segment rates measured again on the second Pi: within 1.8 % of the model (T41). No CPU part was added; the closed-loop Python model was extended instead and predicted the board within 7 % (T49) | T41, T49 |
| Effect of live catch-up measured only in T33 | Seen again in T42-T45: median latency 3.2-3.5 s with `sync=3` (5.6 s in T42, whose player started 2.3 s late), 4.4 s with `sync=4`; in T43 the latency stayed at 4.0 s after the stall (catch-up did not bring it back to 3 s) | T42-T45 |
| `main` stops at week 3; merge week4-all, week5, week6 before the code freeze | `week6` is pushed (`origin/week6`, commit `7c57665`). **Pull request, merge and tag v1.0 still to do (planned 22/12)** | docs/final_checklist.md, section C |
| Task: merge, tag v1.0, check a clean clone | Not done yet (see the row above); the checks are written down | docs/final_checklist.md |
| Task: final report draft | **Done:** `docs/final_report.md` and `docs/reports/Final report.docx` (tests T8-T53) | final report |
| Task: 12-minute presentation, recording, demo rehearsal | Slides were drafted on 14/12 (13 slides with notes) but a presentation is not part of the submission, so they were not updated or recorded. `docs/DEMO.md` is kept for a live demonstration | docs/DEMO.md |
| Task (optional): 240p rendition or `hlssink3` | Not done | - |
| Figma and Jira for weeks 5-6 | Not updated (needs the team's accounts) | - |

### b. Specific technical development

- System design:

The pipeline of week 6 is unchanged in structure (USB webcam MJPEG -> decoder -> 3x `v4l2convert` -> 3x `v4l2h264enc` -> 3x `hlssink2`, one shared AAC encoder, Nginx with HTTPS and login). The week-7 changes are these:

1. **Stage monitor and decoder choice.** Pad probes on the camera, decoder, three encoders and microphone record when each last delivered a buffer; a stage silent for 5 s is logged with the state of every stage (`STALL DIAG`) and the pipeline is restarted. The new option `jpeg_decoder` selects `sw` (CPU `jpegdec`, default) or `hw` (`v4l2jpegdec`). Figure 1 shows the three stops of T32, where week 6 ended, and Figure 2 the two decoders.
2. **Content-aware bitrate** (`daemon/content_aware.py`). A tap behind the decoder gives 10 frames/s of 160x90 gray; the share of changed pixels (`activity_pct`) drives a controller that sets the `video_bitrate` of every running encoder between a floor and its configured rate (720p 1000-2500, 540p 475-1200, 360p 250-400 kbit/s): up at once, down after 3 s of calm in steps, full rate when there is no motion data. Only `video_bitrate` is sent: sending the GOP controls as well made the encoder insert an extra IDR frame and `hlssink2` cut a 0.03 s segment after every change (found on the board, Section 2, Activity 4). The playlist keeps the declared BANDWIDTH, so the player is unchanged.
3. **Web page.** Forced-level guard in the Hybrid controller (found in T43); a live **session-log panel** below the video that shows the same rows as the CSV (follow, events only, stall rows; the CSV buttons are unchanged); `responsive` preset and the experimental `?abr=q` and `?abr=mlp` controllers, not the default.
4. **Operation and security.** `abrcam-powerlog.service` records the throttle flags, rail voltages, temperature, clock and CPU every 2 s (the Pi 4 has no power sensor); a systemd sandbox for the daemon (`systemd-analyze security` 9.2 -> 6.9); a random web password instead of a default; stricter API (JSON and a matching Origin for every POST, path check by `commonpath`, cached telemetry, snapshot age check, restart lock).

![T32, the one-hour soak of week 6: three complete pipeline stalls, 18, 29 and 11 minutes apart; below, the CPU and the playlist age around each stall.](../results/week7/fig_w7_t32_stalls.png)

Figure 1: T32, the last test of the week-6 report. Data: data/week6/pi/t32.

![T40: with the hardware JPEG decoder the pipeline stopped twice in 17 minutes and the decoder was the first stage silent; with the software decoder 60 minutes without a stall.](../results/week7/fig_w7_decoder_hw_vs_sw.png)

Figure 2: T40, hardware against software JPEG decoding. Data: data/week7/pi/b2.

- System modeling:

UML, SystemC and the Python closed loop of weeks 3-6 were reused. SystemC v4 was checked against the second Pi (T41): 360p 620 kb/s measured against 609 predicted (+1.8 %), 540p 1421 against 1432 (-0.8 %), 720p 2722 against 2766 (-1.6 %). The closed-loop player model (`models/abr_custom.py`) was extended with a benchmark of learned controllers (`models/abr_ml_bench.py`, `abr_mlp.py`): RobustMPC, a gradient-boosting throughput predictor with look-ahead, tabular Q-learning and a small neural network trained with DQN, evaluated on the live ladder (declared 670/1575/3043, real 620/1422/2725 kbit/s). Two first versions of this model were wrong and were thrown away (a small stall penalty made the learned controllers look best while they stalled 150 times; a look-ahead without a per-step buffer penalty plans "one more 720p segment, then drop" for ever); the final model predicted the board within 7 % for the bitrate of the Hybrid and the MLP controller on the fast-changing profile (856 and 1383 kbit/s predicted, 915 and 1389 measured). The UML component diagram was not redrawn: it still shows the hardware decoder of week 5.

- Hardware and software development:

  - daemon/abrcam_daemon.py, daemon/content_aware.py, daemon/config.json: stage monitor, `jpeg_decoder`, API hardening, content-aware bitrate (all three renditions).
  - web/app.js, web/hybrid_abr.js, web/logview.js, web/index.html, web/styles.css, web/q_policy.js, web/mlp_policy.js: forced-level guard, session-log panel, experimental controllers.
  - scripts/install.sh, scripts/setup_tls_auth.sh, systemd/abrcam-daemon.service, systemd/abrcam-powerlog.service: random password, sandbox, power-log service.
  - tools/stall_summary.py, tools/power_log.py, power_summary.py, content_probe.py, content_trace.py, bench_pipeline.py, hls_pull.py, abr_volatile_summary.py, scripts/tc_profile.sh: measurement tools for T40-T55.
  - models/abr_ml_bench.py, abr_mlp.py, abr_mlp_eval.py, export_q_policy.py, export_mlp_policy.py, make_figs_*.py: learned-controller benchmark and figures.
  - tests/test_week7.py, test_content_aware.py, test_abr_q_port.js, test_abr_mlp_port.js: 53 Python tests in total with test_week5 (all pass) and JavaScript parity tests of 4000 + 6000 + 6000 vectors (0 differences).
  - docs/final_report.md (+ Word), README.md, docs/final_checklist.md, docs/report_week7.md.

- Testing:

Table 2: week-7 tests (raw files in data/week7/pi/, results in results/week7/).

| ID | Test | Result |
|---|---|---|
| T39 | Stage monitor, stall log tool, decoder option, stall recovery, mock pipeline on the laptop | 14 of 14 at the time; a frozen pipeline is detected in about 2 s with a 2 s timeout |
| T40 | Board: monitor with hardware JPEG decoding (17 min), then with software decoding (2 x 60 min) | Hardware: 2 stalls, decoder silent first both times. Software: 0 stalls, 0 restarts, CPU 87 % and 79 %, 38.9 C, memory flat (+1.3 and +1.5 MB/h) |
| T41 | Segment rates on the second Pi (63 segments per rendition) | 620 / 1421 / 2722 kbit/s, within 2 % of SystemC v4 |
| T42-T45 | Nine-step sweeps in a cafe (public Wi-Fi), `sync=3` and `sync=4` | 0 / 2 / 3 / 1 stalls, 4-14 switches; T33 at home stays the reference (Table 3) |
| T46 | Supply voltage and load, 6 phases up to all cores busy | 0 under-voltage, frequency-cap or throttle samples; 44.3 C at most |
| T47 | Tabular Q-learning ABR in the T33 sweep | 0 stalls but 19 % less bitrate than Hybrid, 10 switches against 4: not adopted |
| T48, T51 | Runtime bitrate change on the hardware encoder; quality of a quiet and a busy scene for 720p, 540p, 360p | the encoder follows `video_bitrate` within 1-2 s; a quiet scene at about 40 % of the rate equals a busy scene at the full rate; floors 1000 / 475 / 250 kbit/s |
| T49 | Hybrid, Hybrid `responsive`, neural-network controller on one fast-changing bandwidth profile (8 min each) | 915 / 1086 / 1389 kbit/s and 1 / 3 / 9 stalls (Table 4) |
| T50 | Content-aware bitrate in the daemon on the live camera | segments stay 1.02 s, 0 stalls, 0 restarts; 26 / 24 / 11 % less bitrate with a person moving about |
| T52 | FFmpeg against GStreamer on the same job (6 runs of 120 s) | CPU 191 / 165 % (FFmpeg) against 82 % (GStreamer) of one core; memory 127 / 126 against 96 MB (Table 5) |
| T53 | Live session-log panel (browser, mock daemon) | 20 042 rows updated in 10 ms, 27 DOM rows; CSV unchanged (20 043 lines, same header) |
| T54 | 30-minute soak with content-aware bitrate on (all renditions) and one headless viewer | 29.9 min, 827 samples, 0 stalls, 0 restarts, 0 throttling (`get_throttled` 0x0), no gap above 6 s; daemon CPU 85 % of one core (p95 91, max 96), 32.2 C (34.0 C at most), memory 97 -> 98 MB (+0.9 MB/h); 1766 consecutive segments in each rendition of 1.016-1.027 s, none shorter than 0.5 s; 253 bitrate changes; little motion in the picture (quiet state 84 % of the time), mean segment rate 1388 / 777 / 488 kbit/s, 49 / 45 / 21 % less than with fixed rates. The viewer (laptop, Wi-Fi) fetched 1750 segments (310 MB) with 1 request error (a segment that was already deleted after the viewer had fallen 10 s behind) and 37 downloads (2.1 %) slower than a segment, the slowest 5.6 s; on the Pi the playlist was never older than 1.0 s |
| T55 | T33 sweep at home with the cafe code (content-aware bitrate off) | 0 stalls, minimum buffer 0.39 s (at the 0.7 Mbit/s step), median latency 2.98 s, mean level 1717 kbit/s, 21 level changes (T33: 4), mostly 720p / 540p flapping at the 5 Mbit/s steps (Table 3) |
| T56 | The same sweep at home with the final code (content-aware bitrate on) | 0 stalls, minimum buffer 1.12 s (1.66 s in the 0.7 Mbit/s step), median latency 3.55 s, mean level 1719 kbit/s, 22 level changes (Table 3) |

Table 3: the nine-step sweep, home against cafe (software JPEG decoding from T42 on).

| Run | Stalls | Median latency | Minimum buffer | Mean level | Switches |
|---|---|---|---|---|---|
| T33, old Pi, home, `sync=3` | 0 | 3.35 s | 1.18 s | 1919 kb/s | 4 |
| T42, cafe, `sync=3` | 0 | 5.64 s | 3.64 s | 1916 kb/s | 4 |
| T43, cafe, `sync=3` | 2 | 3.21 s | 0.07 s | 1846 kb/s | 14 |
| T44, cafe, `sync=3`, forced-level guard | 3 | 3.49 s | 0.07 s | 1897 kb/s | 7 |
| T45, cafe, `sync=4`, guard | 1 | 4.40 s | 0.06 s | 1907 kb/s | 4 |
| T55, second Pi, home, `sync=3`, content-aware off | 0 | 2.98 s | 0.39 s | 1717 kb/s | 21 |
| T56, second Pi, home, `sync=3`, content-aware on | 0 | 3.55 s | 1.12 s | 1719 kb/s | 22 |

![T55 and T56 at home against T33 and T43 (cafe): rendition, buffer and latency over the nine steps.](../results/week7/fig_t55_t56_home.png)

Figure 6: T55 and T56 (second Pi, home) with T33 and T43 for comparison.

Table 4: T49, the same fast-changing profile (a 5 s random walk between 0.9 and 6 Mbit/s with a 3 s dip to 0.7 Mbit/s every 40 s, 480 s), cafe, one run each.

| | Hybrid `balanced` (default) | Hybrid `responsive` | Neural-network policy |
|---|---|---|---|
| Mean level | 915 kbit/s | 1086 kbit/s | 1389 kbit/s |
| Time at 720p / 540p / 360p | 1 / 24 / 75 % | 6 / 29 / 64 % | 19 / 30 / 51 % |
| Stalls | 1 | 3 | 9 |
| Switches | 29 | 42 | 41 |
| Minimum buffer | 0.26 s | 0.03 s | 0.03 s |

![T49: the three controllers on the same bandwidth profile; red markers are stalls.](../results/week7/fig_t49_volatile.png)

Figure 3: T49 on the board.

![Quality against bitrate of a quiet and a busy scene for the three renditions; the dotted line is the chosen floor.](../results/week7/fig_content_aware_all.png)

Figure 4: T51, rate-quality curves (PSNR and SSIM on a 720p screen) and the floor of each rendition.

Table 5: T52, FFmpeg against GStreamer on the same job (camera and microphone to three hardware-encoded renditions and AAC in HLS; mean of two runs of 120 s).

| | FFmpeg, week-4 style | FFmpeg, best effort (one AAC, `tee`) | GStreamer daemon |
|---|---|---|---|
| CPU of the process (% of one core) | 190.8 | 164.9 | **82.4** |
| CPU of the whole system (400 = all four cores) | 202 | 175 | **92** |
| Resident memory | 127.5 MB | 126.4 MB | **95.9 MB** |
| Highest temperature | 38.9 C | 37.2 C | **32.6 C** |
| Time to the first segment | 2.2 s | 2.2 s | 3.6 s |

![CPU of the process, CPU of the system and memory of the three variants.](../results/week7/fig_bench_ffmpeg_vs_gstreamer.png)

Figure 5: T52. The 26 points between the two FFmpeg variants come from encoding the audio once instead of three times; the other 83 points are the video chain (FFmpeg scales in software, the daemon in the V4L2 block).

## 2. Review of technical activities

Activity 1: Stall root cause (the last open issue of week 6). Added a probe on every pipeline stage, ran the hardware-decoder pipeline for 17 min (2 stalls, decoder first silent) and the software-decoder pipeline for two hours (0 stalls); software decoding became the default. Output: T39, T40, `FlowMonitor`, `tools/stall_summary.py`, Figures 1-2.

Activity 2: Second Pi and the cafe sweeps. Re-measured the segment rates (T41) and the nine-step sweep (T42-T45); read the logs segment by segment (single slow segments of 2.8 s or more, the 8 % margin at 0.7 Mbit/s); found that hls.js error recovery can force the highest level from the lowest (T43) and added a guard. T33 at home stays the reference result. Output: Table 3, `web/hybrid_abr.js`, `tests/test_abr_port.js` (5 new checks that fail on the old code).

Activity 3: Audit, security and supply voltage. Read the whole code base for mistakes: a web page on another site could restart the pipeline with a form POST (CSRF), the path check accepted a sibling folder, telemetry ran system commands on every poll, snapshots could be stale, the installer used a default password. Ten of the twelve new tests fail on the previous commit. Added the systemd sandbox and the supply-voltage logger (the Pi 4 offers only the throttle flags; none was ever raised, also with all four cores busy). Output: T46, `tests/test_week7.py`, `abrcam-powerlog.service`.

Activity 4: Content-aware bitrate. Measured on the board that the hardware encoder follows a `video_bitrate` change while running, that a quiet scene needs far fewer bits (floors from the quality curves), built the controller and the tap, found and fixed the extra-IDR defect, and checked all three renditions live. Output: `daemon/content_aware.py`, T48, T50, T51, Figure 4, 18 unit tests.

Activity 5: Two design questions answered with measurements. A controlled FFmpeg-against-GStreamer benchmark (T52, `tools/bench_pipeline.py`) and a comparison of learned ABR controllers in simulation and on the board (T47, T49). Output: Tables 4-5, Figures 3 and 5, final report Sections 4.6 and 4.8.

Activity 6: Documentation. Final report (Markdown and Word, tests T8-T53), README (content-aware bitrate, session-log panel, tools), the final checklist, the live session-log panel for the page (T53) and this report. 

Activity 7: Long-run check and home validation. A 30-minute soak with content-aware bitrate on all renditions (T54) and the nine-step sweep at home on the second Pi, once with the cafe code (T55) and once with the final code (T56). No stall in any of the three, but the sweeps show 21 and 22 level changes (T33: 4), mostly 720p / 540p flapping at the 5 Mbit/s steps (and 540p / 360p at the 2.5 Mbit/s step in T56): at the 5 Mbit/s steps the bandwidth estimate was about 4500 kbit/s, 33 % above the 3381 kbit/s that the controller needs to stay at 720p, and, because a lower sample has weight 0.7 in the estimate, one slow segment is enough to pull it below that (the slowest tenth of the segments in the first 5 Mbit/s step ran at 3412 kbit/s or less). So the noisy cafe Wi-Fi explains the stalls of T43-T45, but not all of the switching; the cause of the larger variation compared with T33 (a different Pi and Wi-Fi chip, software JPEG decoding at 85 % CPU) was not found. Output: Table 3, Figure 6, data/week7/pi/t54_soak30, t55_home_off, t56_home_on.

## 3. Personal contribution

Member 1 (Do Dai Doanh) - WP1 capture and encoding: [to be completed by the member. The repository records no week-7 work for WP1. Planned for this week and still open: T20 in dim light and A/V sync on the daemon (items B3 and B7 of docs/final_checklist.md).]

Member 2 (Pham Minh Tuyen) - WP2 server and packaging: [to be completed by the member. The repository records no week-7 work for WP2. Planned and still open: the boot time with the daemon (B4), the picture check after a clean install (B5), the pull request from `week6` to `main` and tag v1.0, which need an account with push rights.]

Member 3 (Le Ha Hai Van) - WP3 player, ABR and models: Found the cause of the pipeline stalls (stage monitor, board soaks T40) and made software JPEG decoding the default; ran and analysed the cafe sweeps T42-T45 and fixed the forced-level defect; audited the code base and fixed the security and robustness findings; built content-aware bitrate for all three renditions, the session-log panel and the supply-voltage logger; ran the FFmpeg-against-GStreamer benchmark and the learned-ABR evaluation on the board (T47, T49, T52); wrote the final report, README, checklist and this report. Output: daemon/, web/, tools/, models/, tests/, docs/, data/week7/, results/week7/.

## 4. TODO

a) List of remaining issues:

- The pull request from `week6` to `main`, the merge, tag v1.0 and the clean-clone check are not done (`main` still stops at week 3).
- Why the hardware JPEG decoder stops is not known; the software path was tested for two hours, and for 30 minutes with content-aware bitrate (T54), not for many hours.
- Level changes: 21-22 per nine-step sweep on the second Pi (4 in T33) also at home; cause not found.
- Content-aware bitrate: two recordings of one place, PSNR and SSIM only (no VMAF), one 12 s window per rendition decides each floor, thresholds depend on the room; the gain at the 0.7 Mbit/s step was derived from segment sizes, not tested with `tc`.
- T20 in dim light, A/V sync on the daemon and the boot time with the daemon were measured only on the FFmpeg version or not at all.
- The learned controllers were tested on one profile with one run each; the `responsive` preset was not repeated. The model assumes the TS container; `hlssink3` (fMP4) is still not packaged.
- Watts and the real 5 V input voltage cannot be measured on the Pi 4 without a USB-C meter.
- Figma and Jira for weeks 5-7 are not updated; the personal contributions of Doanh (weeks 3 and 7) and Tuyen (weeks 3 and 7) are not written.

b) List of tasks to carry out in the next period:

- Open the pull request `week6` -> `main` (CI green), merge, tag v1.0, clone the repository into an empty folder and run the README steps (code freeze 22/12/2026); the CI needs a token with the `workflow` right to run the new tests.
- Measure T20 in dim light, the boot time with the daemon and the picture after a clean install (items B3-B5 of docs/final_checklist.md).
- Check the report against the requirement list of the course (R1-R8), write the missing personal contributions, export the PDF and submit before 31/12/2026.
- Optional: a soak of an hour or more with content-aware bitrate, a `tc` test of 360p at 0.7 Mbit/s in a quiet scene, a USB-C power meter for watts, a fourth 240p rendition or `hlssink3`.

c) Milestone (what to do more to reach the next milestone progress?):

Tag v1.0 on `main` with the week-6 and week-7 board results and a verified clean clone by 22/12/2026; final report as PDF, the three personal contributions and the weekly reports complete, submission before 31/12/2026.
