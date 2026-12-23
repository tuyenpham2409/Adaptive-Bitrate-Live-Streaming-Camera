# Danh sách việc cuối (tuần 7): code freeze 22/12/2026, nộp trước 31/12/2026

Tình trạng tối 19/12: phần việc trên laptop xong và đã push (`origin/week6`, commit `425cef3`, mục A); trên Pi đã xong B0–B2 (14/12) và các phép đo T41–T53 của 15–19/12 (mục B, bảng "Đã đo"). Còn lại: B3–B5 và B7 (việc cũ), B8–B11 (việc mới), phát hành (C) và phần báo cáo cần người (D). Mỗi dòng ghi rõ ai làm được và làm bằng lệnh gì.

## A. Đã có trong repo (đã push lên `origin/week6`)

| Việc | File |
|---|---|
| README cho bản GStreamer: cài, URL, cấu hình, API, test, vận hành, bitrate động, panel log | `README.md` |
| Báo cáo cuối (Markdown + Word), gồm T41–T53: quán cà phê (4.4), bitrate động cho 3 luồng (2.6, 4.5), ML ABR đã thử và không dùng (4.6), điện áp (4.7), FFmpeg so với GStreamer (4.8), kiểm toán bảo mật (6.1) | `docs/final_report.md`, `docs/reports/Final report.docx` |
| Theo dõi từng khâu pipeline, phát hiện đứng sau 5 s, ghi `STALL DIAG`; tuỳ chọn `jpeg_decoder` (mặc định `sw`) | `daemon/abrcam_daemon.py` (`FlowMonitor`, `check_stall`, `record_stall`), `tools/stall_summary.py` |
| Sửa lỗi bảo mật và độ bền (CSRF/Origin, đường dẫn, telemetry, snapshot, khoá restart, mật khẩu ngẫu nhiên, systemd sandbox) | `daemon/abrcam_daemon.py`, `scripts/install.sh`, `scripts/setup_tls_auth.sh`, `systemd/abrcam-daemon.service` |
| **Bitrate động theo nội dung cho 720p, 540p, 360p** (sàn 0,4 / 0,4 / 0,65 mức cấu hình; chỉ đổi `video_bitrate` lúc chạy) | `daemon/content_aware.py`, mục `content_aware` trong `daemon/config.json`, `tools/content_probe.py`, `tools/content_trace.py` |
| **Panel log trực tiếp** trong trang (cùng các hàng với CSV; nút Download CSV và Clear Log giữ nguyên) | `web/logview.js`, `web/index.html`, `web/styles.css` |
| **Benchmark FFmpeg so với GStreamer** (CPU, bộ nhớ, nhiệt, khung hình, segment) | `tools/bench_pipeline.py`, `models/make_figs_bench.py` |
| **Đánh giá ML ABR** (Q-learning bảng, MLP DQN): mô phỏng, mã trình duyệt chế độ thử `?abr=q`, `?abr=mlp`, preset `responsive`; **không dùng**, Hybrid `balanced` vẫn mặc định | `models/abr_ml_bench.py`, `abr_mlp.py`, `abr_mlp_eval.py`, `web/hybrid_abr.js`, `web/q_policy.js`, `web/mlp_policy.js` |
| **Ghi điện áp / throttling** (Pi 4 không có cảm biến công suất, chỉ có cờ `get_throttled`): dịch vụ chạy lại sau khi khởi động | `tools/power_log.py`, `tools/power_summary.py`, `systemd/abrcam-powerlog.service` (ghi `/var/log/abrcam/power_log.csv`) |
| Profile mạng biến động cho tc | `scripts/tc_profile.sh`, `scripts/profiles/volatile_777.csv`, `tools/abr_volatile_summary.py` |
| Test: 53 test Python (`test_week5`, `test_week7`, `test_content_aware`) và test tương đương JS (4000 vector Hybrid, 6000 Q, 6000 MLP) | `tests/` |
| Hình và bảng của T32, T40–T53 | `models/make_figs_*.py` -> `results/week7/`, dữ liệu thô `data/week7/pi/` |
| Đổi Markdown sang Word | `tools/md_to_docx.py` (cần `pip install python-docx`) |

## B. Việc trên Pi

Ghi kết quả vào `data/week7/pi/<bước>/ghi_chu.txt` (giờ, ai đo, mạng, lệnh). Pi chạy bản code cuối, `jpeg_decoder: sw`, bitrate động bật cho 3 luồng.

**B0. SSH bằng khoá: xong.** IP đổi theo mạng: tối 19/12 là `192.168.83.104` (ở quán là `192.168.1.212`), hostname `abr-cam`, `abr-cam.local` cũng tìm được. `sudo` trên Pi đang **không đòi mật khẩu**: gỡ khi xong việc (runbook tuần 6 chỉ cho cấp tạm):

```bash
ssh g1pi@abr-cam.local 'sudo rm /etc/sudoers.d/90-abrcam-week6'
```

**B1. Daemon trên Pi: xong và đã cập nhật 19/12.** Unit systemd chạy từ `/home/g1pi/abrcam_clean`; `install.sh` **không ghi đè** `/etc/abrcam/config.json`, nên khoá cấu hình mới phải chép tay (đã làm cho `content_aware`; `scripts/install.sh` cài thêm `abrcam-powerlog.service`, trên Pi đã bật tay):

```bash
rsync -ai --exclude __pycache__ daemon tools tests scripts web g1pi@abr-cam.local:/home/g1pi/abrcam_clean/
ssh g1pi@abr-cam.local 'sudo cp -r ~/abrcam_clean/web/* /var/www/abrcam/ ; sudo cp ~/abrcam_clean/daemon/config.json /etc/abrcam/config.json && sudo systemctl restart abrcam-daemon'
curl -s 127.0.0.1:8080/api/health | python3 -m json.tool | grep -E 'jpeg_decoder|stalls|content_aware|"cam"|"dec"'   # trên Pi
```

**B2. Nguyên nhân pipeline tự đứng: đã khoanh được (T40).** Kết quả 14/12 (`data/week7/pi/b2/`, `results/week7/`): bộ giải mã JPEG phần cứng `v4l2jpegdec` im lặng trước ở cả 2 lần đứng; với `jpegdec` phần mềm: hai lần 60 phút, 0 đứng, 0 restart, CPU 87 % và 79 %, 38,9 °C, RSS phẳng; daemon chạy liền 122 phút. Mặc định trong repo là `"jpeg_decoder": "sw"`. Còn mở: vì sao khối giải mã phần cứng dừng (log kernel không có gì); nếu muốn tìm tiếp, chạy `GST_DEBUG=v4l2*:5` với `jpeg_decoder: hw`.

**Đã đo 15–19/12 (không cần làm lại):**

| Test | Nội dung | Dữ liệu |
|---|---|---|
| T41 | tốc độ segment trên Pi mới, khớp SystemC trong 2 % | `data/week7/pi/t41` |
| T42–T45 | quét 9 bậc ở quán cà phê (T33 ở nhà vẫn là kết quả chính) | `data/week7/pi/t42` ... `t45` |
| T46 | điện áp và tải, 6 pha, tới khi cả 4 nhân bận: 0 cờ sụt áp | `data/week7/pi/power/` |
| T47 | Q-learning trong quét T33: không tốt hơn Hybrid | `data/week7/pi/t47` |
| T48, T51 | đổi bitrate lúc chạy, đường cong chất lượng 3 luồng | `data/week7/pi/content_aware`, `content_aware2` |
| T49 | Hybrid, `responsive`, MLP trên cùng profile biến động | `data/week7/pi/t49_*` |
| T50 | bitrate động trong daemon (12 phút, 0 stall) | `data/week7/pi/content_aware` |
| T52 | FFmpeg so với GStreamer: 191 / 165 % so với 82 % một nhân | `data/week7/pi/bench` |
| T54 | soak 30 phút với bitrate động: 0 stall, 0 restart | `data/week7/pi/t54_soak30` |
| T55, T56 | quét T33 ở nhà trên Pi mới, bitrate động tắt / bật: 0 stall, 21-22 lần đổi mức | `data/week7/pi/t55_home_off`, `t56_home_on` |

**B3. T20 trong ánh sáng yếu** (việc dở từ tuần 4, dừng stream ~2 phút): che nửa ống kính, `scripts/capture_check.sh` với `exposure_dynamic_framerate` bật rồi tắt, ghi fps. Cho biết điều khiển này có làm giảm fps trong cảnh tối không. Lưu ý bitrate động đọc chuyển động từ ảnh: cảnh tối có nhiễu cảm biến có thể làm `activity_pct` cao hơn.

**B4. Đo lại thời gian khởi động với daemon** (T12 hiện chỉ có số của bản FFmpeg, 53 s): rút nguồn, cắm lại, bấm giờ đến khi `https://abr-cam.local/` có hình, không đăng nhập SSH. Kiểm tra luôn: `systemctl is-active abrcam-powerlog` và `/var/log/abrcam/power_log.csv` vẫn ghi sau khi khởi động (dịch vụ này đã bật, nhưng chưa thử qua một lần khởi động lại có chủ ý).

**B5. Xem hình sau cài sạch** (T35 chưa mở trình duyệt): có hình, có tiếng, đủ 3 mức trong menu, panel Session log hiện hàng, `content_aware` có trong `/api/health`.

**B6. Mật khẩu web: đã đổi ngày 19/12** (mật khẩu do bạn chọn, lưu ở `~/.config/abr-cam/web_login.txt` trên laptop, ngoài repo, không có trong git). Mật khẩu ngắn: nếu demo ở nơi công cộng nên đổi bằng `sudo ./scripts/setup_tls_auth.sh admin '<mật khẩu mới>'` rồi `sudo systemctl reload nginx` và cập nhật tệp ghi chú.

**B7. (Tuỳ chọn) lặp lại T19 (A/V sync) và T20 trên daemon** bằng `docs/week4_runbook.md`; hiện hai số đó là của bản FFmpeg (báo cáo mục 8 đã ghi rõ).

**B8. Soak với bitrate động bật cho cả 3 luồng: 30 phút xong (T54, 19/12 23:21: 0 stall, 0 restart, CPU 85 %, segment đều 1,02 s). Muốn kết luận về rò rỉ bộ nhớ thì chạy từ 1 giờ trở lên** (tuỳ chọn). Trên Pi: `scripts/soak_log.sh out.csv 3600`, sau đó `python3 tools/stability_report.py out.csv` và `python3 tools/stall_summary.py /dev/shm/abrcam_stalls.jsonl`; trong lúc chạy `python3 tools/content_trace.py 600 > trace.csv` một lần để kiểm tra mọi segment vẫn dài ~1,02 s (không có segment ngắn) và số lần đổi bitrate. Nếu có stall hoặc segment ngắn: đặt `"enabled": false` trong `content_aware` rồi khởi động lại daemon (`/etc/abrcam/config.json`).

**B9. Quét T33 ở nhà với code cuối: xong 19/12 (T55 bitrate động tắt, T56 bật).** Cả hai 0 stall (buffer tối thiểu 0,39 s và 1,12 s), nhưng đổi mức 21 và 22 lần (T33: 4), chủ yếu 720p/540p ở bậc 5 Mbit/s: stall ở quán là do Wi-Fi, còn việc đổi mức nhiều hơn T33 chưa tìm ra nguyên nhân (báo cáo mục 4.4). Nếu còn thời gian: thử `?preset=quality` hoặc hạ `m_down` để xem có bớt đổi mức không (`models/abr_custom.py` có mô hình để thử trước). Mở trang không có `rc=0` thì tự tải lại khi daemon khởi động lại; có `rc=0` thì phải F5.

**B10. (Tuỳ chọn) 360p ở bậc 0,7 Mbit/s với bitrate động**, cảnh yên: so quét với `content_aware.enabled` bật và tắt (cùng profile, `scripts/tc_profile.sh`). Báo cáo mục 4.5 chỉ suy ra từ kích thước segment (464 thay vì 620 kbit/s) rằng biên tăng từ 8 % lên khoảng 30 %.

**B11. (Tuỳ chọn) đồng hồ đo USB-C** giữa nguồn và Pi để có số watt (Pi 4 không đo được): đọc ở nhàn rỗi, đang stream, cả 4 nhân bận; điền vào báo cáo mục 4.7.

Trước khi rời Pi: `sudo tc qdisc show dev wlan0` không còn `tbf`; `systemctl is-active abrcam-daemon nginx abrcam-powerlog` đều `active`; không còn `soak_log.sh` chạy (`pgrep -fc soak_log`); đã gỡ sudo không mật khẩu (B0).

## C. Phát hành v1.0 (cần người có quyền push, hạn 22/12)

`main` trên GitHub mới đến tuần 3; `week6` là chuỗi commit thẳng từ đó nên hợp nhất không xung đột. Ngày 19/12 `week6` đã được push (commit mới nhất `425cef3`). Chưa làm: Pull Request, merge, tag.

```bash
git status -sb                                   # phải sạch, trừ các file riêng của bạn (không đưa vào repo)
# mở Pull Request week6 -> main trên GitHub, đợi CI xanh, rồi merge
git checkout main && git pull && git tag -a v1.0 -m "ABR live streaming camera, final" && git push origin v1.0
```
Lưu ý khi commit: `.gitignore` đang có dòng `// docs/on_tap_bao_ve.md` không có tác dụng (`//` không phải chú thích; muốn ẩn tài liệu riêng thì viết `docs/on_tap_bao_ve.md`); `docs/on_tap_bao_ve.md` và `docs/reports/Report week 1.docx`, `Report week 2.docx` đang chưa theo dõi.

Sau khi merge, kiểm tra bản sạch đúng như README:

```bash
rm -rf /tmp/abr-clean && git clone https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera.git /tmp/abr-clean && cd /tmp/abr-clean
bash -n scripts/*.sh && node tests/test_abr_port.js && node tests/test_abr_q_port.js && node tests/test_abr_mlp_port.js
python3 tests/test_week5.py && python3 tests/test_week7.py && python3 tests/test_content_aware.py
```
CI hiện chỉ chạy `node tests/test_abr_port.js`, `py_compile` và `bash -n`. Hai test JS mới (Q, MLP) và các test GStreamer (cần `python3-gi`) chạy ở laptop, chưa ở CI. Bản CI có thêm job `daemon-tests` nằm ở nhánh cục bộ `week7-ci-backup`: token hiện tại không có quyền `workflow` nên không push được; muốn đưa lên thì dùng token có quyền đó hoặc sửa `.github/workflows/ci.yml` trực tiếp trên GitHub.

## D. Báo cáo

- `docs/reports/Final report.docx` sinh từ `docs/final_report.md` (đã dựng lại ngày 19/12 với T41–T53): sửa Markdown rồi chạy lại `python3 tools/md_to_docx.py docs/final_report.md "docs/reports/Final report.docx"` (cần `pip install python-docx`).
- **Phải người làm:** (1) đối chiếu bảng yêu cầu R1–R8 (mục 1) với đề của môn, vì đề gốc không nằm trong repo; (2) điền "Personal contribution" tuần 3 của Doanh và Tuyên (báo cáo tuần 3 để trống hai ô này nên mục 9 ghi "chưa viết"); (3) T1–T7 (tuần 1–2) không có trong repo, nếu cần thì thêm bảng từ báo cáo tuần 1–2; (4) nếu B3–B5, B8–B10 có số mới, sửa mục 4, mục 6, mục 8 và bảng T; (5) xuất PDF để nộp.
- **Báo cáo tuần 7 theo mẫu progress report: đã viết** (`docs/report_week7.md` -> `docs/reports/Report week 7.docx`, bắt đầu đúng chỗ báo cáo tuần 6 kết thúc: T35 và các vấn đề còn mở của tuần 6, Bảng 1). **Còn phải người làm:** điền mục 3 "Personal contribution" của Doanh và Tuyên (đang để trong ngoặc vuông), kiểm tra khoảng thời gian báo cáo (14/12 tối đến 20/12) và ghi lại tỷ lệ hoàn thành.
- `docs/status_vs_requirements.md` và bản Word còn số liệu 14/12: cập nhật tỷ lệ hoàn thành theo T41–T53 và các việc đã đóng.
- `docs/on_tap_bao_ve.md` (tài liệu riêng của bạn) còn vài dòng cũ: câu hỏi 15, mục 7, câu về path traversal (đã sửa trong code).
- Figma và Jira (tuần 5–6) chưa cập nhật: cần tài khoản nhóm.

## E. Vấn đáp (không cần nộp slide hay video trình bày)

Bạn xác nhận ngày 19/12 là không cần slide trình bày nên bản Slides trên claude.ai (cũ, trạng thái 14/12) không được cập nhật. Nếu có buổi hỏi đáp trực tiếp, chuẩn bị demo bằng `docs/DEMO.md` (diễn tập một lần, ghi chỗ nào hỏng) và biết câu trả lời nằm ở đâu trong báo cáo:

| Thầy có thể hỏi | Trả lời ở |
|---|---|
| Vì sao dùng GStreamer mà không dùng FFmpeg? | mục 4.8 (T52: 82 % so với 165-191 % một nhân; FFmpeg tốt hơn ở đâu) và mục 5 |
| Vì sao không dùng machine learning cho ABR? | mục 4.6 (T47, T49: tăng bitrate nhưng stall gấp 3-9 lần) |
| Bitrate động theo nội dung có lợi gì, giới hạn gì? | mục 2.6 và 4.5 (cảnh yên tiết kiệm nhiều, cảnh động thì không; chỉ một cảnh, không VMAF) |
| Vì sao pipeline từng đứng, đã sửa thế nào? | mục 7 (bộ giải mã JPEG phần cứng, giải mã phần mềm hai giờ sạch) |
| Số điện áp / công suất? | mục 4.7 (Pi 4 không đo được watt; cờ sụt áp luôn sạch) |
| Kết quả chính? | mục 4.2 (T33: 0 stall, 0,7 → 5 Mbit/s, so với 46 stall của một luồng 720p) |

## F. Mốc gợi ý

| Ngày | Việc |
|---|---|
| 19/12 | xong: T41–T53, báo cáo và README, push `week6` |
| 20–21/12 | B3–B5; điền phần của Doanh và Tuyên trong báo cáo tuần 7; cập nhật `status_vs_requirements`; (tuỳ chọn) soak ≥ 1 giờ |
| 21/12 | sửa báo cáo theo số mới, xuất PDF; gỡ sudo không mật khẩu (B0) |
| 22/12 | code freeze: Pull Request `week6` -> `main`, tag v1.0, kiểm tra bản clone sạch |
| trước 31/12 | nộp |
