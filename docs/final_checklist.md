# Danh sách việc cuối (tuần 7): code freeze 22/12/2026, nộp trước 31/12/2026

Tình trạng ngày 14/12: phần việc trên laptop xong (mục A), SSH vào Pi và việc tìm nguyên nhân pipeline đứng xong (mục B). Phần còn lại cần Pi, cần tài khoản của nhóm
hoặc cần cả ba người (mục B3–B7, C–E). Mỗi dòng ghi rõ ai làm được và làm bằng lệnh gì.

## A. Đã có trong repo

| Việc | File |
|---|---|
| README viết lại cho bản GStreamer (cài, URL, cấu hình, API, test, vận hành, tồn tại) | `README.md` |
| Báo cáo cuối (Markdown + Word 15 trang) | `docs/final_report.md`, `docs/reports/Final report.docx` |
| Slide 12 phút, 13 trang, lời thoại và mốc giờ trong ghi chú từng trang | bản Slides trên claude.ai (tải về .pptx hoặc PDF từ nút Export) |
| Theo dõi từng khâu của pipeline, phát hiện đứng sau 5 s, ghi `STALL DIAG`; tuỳ chọn `jpeg_decoder` (mặc định `sw`) | `daemon/abrcam_daemon.py` (`FlowMonitor`, `check_stall`, `record_stall`) |
| Đọc log stall và đưa ra kết luận | `tools/stall_summary.py` |
| Test cho phần trên (14 test, pipeline giả trên laptop) | `tests/test_week7.py` |
| Hình và bảng 3 lần đứng trong T32 | `models/make_figs_w7.py` -> `results/week7/` |
| Đổi Markdown sang Word | `tools/md_to_docx.py` (cần `pip install python-docx`) |

## B. Việc trên Pi

Ghi kết quả vào `data/week7/pi/<bước>/ghi_chu.txt` (giờ, ai đo, mạng, lệnh). Ngày 14/12 đã làm B0, B1, B2 (Pi đang chạy bản code cuối, `jpeg_decoder: sw`); còn B3–B7.

**B0. SSH bằng khoá: xong** (`ssh-copy-id g1pi@192.168.83.104`; IP đổi theo mạng, hostname `abr-cam`). `sudo` trên Pi đang **không đòi mật khẩu**: gỡ khi xong việc (runbook tuần 6 chỉ cho cấp tạm).

**B1. Daemon mới trên Pi: xong.** Unit systemd chạy từ `/home/g1pi/abrcam_clean` (không phải `Adaptive-Bitrate-Live-Streaming-Camera`); bản cũ nằm ở `~/backup_before_week7`. `install.sh` không ghi đè `/etc/abrcam/config.json`, nên mỗi lần đổi khoá cấu hình phải chép tay:

```bash
rsync -ai --exclude __pycache__ daemon tools tests scripts g1pi@192.168.83.104:/home/g1pi/abrcam_clean/
ssh g1pi@192.168.83.104 'sudo cp ~/abrcam_clean/daemon/config.json /etc/abrcam/config.json && sudo systemctl restart abrcam-daemon'
curl -s 127.0.0.1:8080/api/health | python3 -m json.tool | grep -E 'jpeg_decoder|stalls|"cam"|"dec"'   # trên Pi
```

**B2. Nguyên nhân pipeline tự đứng: đã khoanh được (T40).** Kết quả 14/12 (`data/week7/pi/b2/`, `results/week7/`):

| Lần | Bộ giải mã JPEG | Thời gian | Kết quả |
|---|---|---|---|
| 1 | phần cứng `v4l2jpegdec` | 17 phút, dừng chủ động | 2 lần đứng (20:15:42, 20:18:25), cả hai lần `dec` im lặng trước, camera và mic vẫn có buffer |
| 2 | phần mềm `jpegdec` | 60,0 phút | 0 đứng, 0 restart, CPU 87 %, 38,9 °C, RSS phẳng (+1,3 MB/giờ) |
| 3 | phần mềm `jpegdec`, không restart | 60,0 phút (21:22–22:22) | 0 đứng, 0 restart, CPU 79 %, 38,9 °C, RSS phẳng (+1,5 MB/giờ). Daemon chạy liền 122 phút không đứng |

Mặc định trong repo đã là `"jpeg_decoder": "sw"`. Còn mở: vì sao khối giải mã phần cứng dừng (log kernel không có gì); nếu muốn tìm tiếp, chạy `GST_DEBUG=v4l2*:5` ở lần đứng sau với `jpeg_decoder: hw`. Lần 3 sạch nên mục 7.4 và slide soak ghi "hai giờ sạch". Chưa có: so lại với giải mã phần cứng sau lần 1, và chạy nhiều giờ hơn hoặc với cảnh/camera khác.

**B3. T20 trong ánh sáng yếu** (việc dở từ tuần 4, dừng stream ~2 phút): che nửa ống kính, `scripts/capture_check.sh` với `exposure_dynamic_framerate` bật rồi tắt, ghi fps. Kết quả cho biết điều khiển này có làm giảm fps trong cảnh tối không.

**B4. Đo lại thời gian khởi động với daemon** (T12 hiện chỉ có số của bản FFmpeg, 53 s): rút nguồn, cắm lại, bấm giờ đến khi `https://abr-cam.local/` có hình, không đăng nhập SSH.

**B5. Xem hình sau cài sạch** (T35 chưa mở trình duyệt): có hình, có tiếng, đủ 3 mức trong menu.

**B6. Đổi mật khẩu web mặc định** trước khi nộp hoặc demo ở nơi công cộng: `sudo ./scripts/setup_tls_auth.sh admin '<mật khẩu mới>'` rồi `sudo systemctl reload nginx`.

**B7. (Tuỳ chọn) lặp lại T19 (A/V sync) và T20 trên daemon** bằng `docs/week4_runbook.md`; hiện hai số đó là của bản FFmpeg.

Trước khi rời Pi: `sudo tc qdisc show dev wlan0` không còn `tbf`; `systemctl is-active abrcam-daemon nginx` đều `active`; không còn `soak_log.sh` chạy (`pgrep -fc soak_log`).

## C. Phát hành v1.0 (cần người có quyền push, hạn 22/12)

`main` trên GitHub mới đến tuần 3; `week6` là một chuỗi commit thẳng từ đó nên hợp nhất không xung đột.

```bash
git status -sb                                   # commit mọi file tuần 7 trên week6 trước
git push -u origin week6
# cách an toàn: mở Pull Request week6 -> main trên GitHub, đợi CI xanh, rồi merge
git checkout main && git pull && git tag -a v1.0 -m "ABR live streaming camera, final" && git push origin v1.0
```
Sau khi merge, kiểm tra bản sạch đúng như README:

```bash
rm -rf /tmp/abr-clean && git clone https://github.com/tuyenpham2409/Adaptive-Bitrate-Live-Streaming-Camera.git /tmp/abr-clean && cd /tmp/abr-clean
bash -n scripts/*.sh && node tests/test_abr_port.js && python3 tests/test_week5.py && python3 tests/test_week7.py
```
Lưu ý CI hiện chỉ chạy `node tests/test_abr_port.js`, `py_compile` và `bash -n`. Hai bộ test GStreamer (`test_week5.py`, `test_week7.py`) cần `python3-gi` nên chạy ở laptop, chưa ở CI.

## D. Báo cáo

- `docs/reports/Final report.docx` sinh từ `docs/final_report.md`: sửa Markdown rồi chạy lại `python3 tools/md_to_docx.py docs/final_report.md "docs/reports/Final report.docx"`.
- **Phải người làm:** (1) đối chiếu bảng yêu cầu R1–R8 (mục 1) với đề của môn, vì đề gốc không nằm trong repo; (2) điền "Personal contribution" tuần 3 của Doanh và Tuyên, báo cáo tuần 3 để trống hai ô này nên bảng mục 9 ghi "chưa viết"; (3) T1–T7 (tuần 1–2) không có trong repo, nếu cần thì thêm bảng từ báo cáo tuần 1–2; (4) nếu B2–B5 có số mới, sửa mục 7, mục 6 và bảng T39, nhớ bỏ chữ "pending / not yet confirmed" cho đúng sự thật; (5) xuất PDF để nộp.
- Báo cáo tuần 7 theo mẫu progress report: viết sau khi có số của B.
- Figma và Jira (tuần 5–6) chưa cập nhật: cần tài khoản nhóm.

## E. Thuyết trình 12 phút (cả ba người trình bày)

Slide có lời thoại và mốc giờ ở ghi chú từng trang. Phân vai theo mốc: Vân 0:00–2:10 (bìa, bài toán, hệ thống), Doanh 2:10–4:20 (phần cứng, ladder), Tuyên 4:20–6:40 (server, soak), Vân 6:40–10:10 (bộ điều khiển, mô hình, kết quả), cả ba 10:10–12:00 (demo, phân công, kết).

- [ ] Đọc ghi chú, chỉnh lời cho đúng giọng từng người; bỏ trang demo nếu quay video không có demo trực tiếp.
- [ ] Diễn tập demo hai lần với `docs/DEMO.md` (6 phút), ghi lại chỗ nào hỏng.
- [ ] Quay bản 12 phút, cả ba người xuất hiện; nghe lại một lần.
- [ ] Trang soak và trang phần cứng đã ghi kết quả T40 (giải mã mềm); sau khi B2 lần 3 xong, sửa nếu số khác.

## F. Mốc gợi ý

| Ngày | Việc |
|---|---|
| 15/12 | B0, B1; bắt đầu soak B2 lần 1 |
| 16/12 | B2 kết quả, B3, B4, B5, B6 |
| 17–18/12 | cập nhật báo cáo và slide theo số mới, diễn tập demo |
| 19–21/12 | quay video, PDF báo cáo, PR week6 -> main |
| 22/12 | code freeze, tag v1.0, kiểm tra bản clone sạch |
| trước 31/12 | nộp |
