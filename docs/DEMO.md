# Demo script (about 6 minutes) — updated week 6 for the GStreamer daemon

Prepare: Pi powered (5 V/3 A), laptop on the same hotspot, `https://<pi-ip>/?abr=custom&sync=3` open full screen
(log in once, accept the certificate), a second terminal ssh'd to the Pi in the repo folder. Rehearse once; never rely on a first run.
Before starting: `systemctl is-active abrcam-daemon` (active), `cat /dev/shm/hls/master.m3u8` (3 renditions), `vcgencmd get_throttled` (0x0).

| min | What to show | What to say | If it goes wrong |
|---|---|---|---|
| 0:00 | Unplug and plug the Pi power, start a stopwatch | systemd starts the daemon at boot; no keyboard or login | Show the week-3 boot measurement (53 s) |
| 1:00 | The page: live video, telemetry bar (CPU ~80-87 %, temp ~38 C), level, buffer, latency ~3 s | Hardware scaling and encoding: 3 scalers and 3 H.264 encoders on the V4L2 M2M block, MJPEG decoded on the CPU (the hardware decoder stalled, T40); one AAC shared by 3 renditions. CPU 225 % (FFmpeg, week 4) -> 79-87 % | `journalctl -u abrcam-daemon -n 30` |
| 2:00 | `sudo scripts/tc_steps.sh wlan0 20`; watch the level fall to 540p/360p and come back | Hybrid controller: drops at once, rises one step after 3 good segments (8-9 s on the board vs 64 s with hls.js default); 360p sized for the MPEG-TS overhead (SystemC v4) so 700 kbit/s does not stall | `sudo tc qdisc replace dev wlan0 root tbf rate 1mbit burst 32kbit latency 400ms`, then `sudo tc qdisc del dev wlan0 root` |
| 3:30 | Snapshot button; a phone opens the page as a second viewer | Snapshot is tapped from the camera MJPEG before decoding (no CPU); viewers share the uplink (T18: 5 viewers, 12.4 Mbit/s); the Viewers table below the session log lists both machines with their own level, buffer and stalls (Section 2.7 of the report) | `tools/viewer_load.py -n 4 -t 30` |
| 4:30 | `sudo kill -9 $(systemctl show -p MainPID --value abrcam-daemon)`; page recovers | systemd Type=notify + WatchdogSec=15: crash or hang -> new process, live again in ~4 s (T27) | `sudo systemctl restart abrcam-daemon` |
| 5:30 | Models and reports: UML, SystemC v4 (TS overhead), Python ABR model vs board | Measured vs simulated, who did what | - |

Always end with `sudo tc qdisc del dev wlan0 root`.
