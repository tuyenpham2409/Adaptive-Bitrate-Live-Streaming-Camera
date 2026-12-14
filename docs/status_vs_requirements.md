# Đối chiếu tiến độ dự án với yêu cầu của đề

Dự án: Adaptive-Bitrate Live Streaming Camera (môn Embedded Multimedia Systems, project 1)

Nhóm: Đỗ Đại Doanh, Phạm Minh Tuyên, Lê Hà Hải Vân

Ngày lập: 14/12/2026, theo nhánh `week6` (commit `d9a9c9e` trên GitHub)

Mục đích: để cả nhóm cùng biết đã đạt bao nhiêu so với đề, còn thiếu gì, ai nên làm gì trước code freeze 22/12 và hạn nộp 31/12.

## 1. Tóm tắt

- **Yêu cầu kỹ thuật của đề: khoảng 95 %.** Cả ba work package và các kết quả tối thiểu đều đã làm và đo trên Pi 4 (bảng ở mục 3 cho ra 94 %).
- **Tính cả việc nộp bài ngoài đề: khoảng 85 %.** Phần thiếu là video thuyết trình, merge `main` và tag `v1.0`, Figma và Jira, rà soát báo cáo cuối.
- **Rủi ro lớn nhất:** đề ghi FFmpeg trong "Min Tec. Specs", nhưng hệ thống cuối chạy bằng GStreamer. Cần hỏi giảng viên (mục 4).
- **Kết quả nổi bật:** cùng một lịch giới hạn băng thông 5 → 0,7 → 5 Mbit/s, luồng thích ứng không stall lần nào, còn luồng 720p cố định stall 46 lần và đứng hình 43 % thời gian.
- **Lỗi pipeline tự đứng** (3 lần/giờ) đã khoanh được vào bộ giải mã JPEG phần cứng. Sau khi chuyển sang giải mã bằng CPU, daemon chạy 2 giờ liền không đứng.

Cách tính phần trăm là ước lượng của người viết, không phải điểm chấm: mỗi mục trong bảng ở mục 3 có trọng số bằng nhau (94 %), mục nộp bài ở mục 6 trung bình 54 %, rồi gộp theo tỉ lệ 75 % và 25 % (84 %, làm tròn 85 %). Tỉ lệ này là giả định, đổi tỉ lệ thì con số đổi theo.

## 2. Đề yêu cầu gì

| Mục | Nội dung của đề |
|---|---|
| Tên | Adaptive-Bitrate Live Streaming Camera |
| Mục tiêu | Stream camera và mic trực tiếp dưới dạng HLS/DASH, bitrate thay đổi theo điều kiện mạng |
| Phần cứng và phần mềm tối thiểu | Raspberry Pi 4 (4 GB), camera CSI/USB, mic USB, bộ mã hoá H.264 phần cứng V4L2, FFmpeg (libavcodec/libavformat), Wi-Fi |
| Work package | (1) Thu A/V với H.264 phần cứng và AAC; (2) cắt segment HLS/DASH nhiều rendition; (3) player web tự đổi rendition theo băng thông |
| Kết quả tối thiểu | Phần cứng: camera node có mic. Phần mềm: pipeline mã hoá và cắt segment, web player, báo cáo kiểm thử bitrate theo băng thông |

## 3. Đối chiếu từng yêu cầu

| Yêu cầu | Trạng thái | Ước tính | Bằng chứng và ghi chú |
|---|---|---|---|
| Pi 4 (4 GB), camera USB, mic USB, Wi-Fi | Xong | 100 % | Pi có 3,7 GB RAM khả dụng; camera và mic tự nhận thiết bị (T28) |
| Bộ mã hoá H.264 phần cứng V4L2 | Xong | 100 % | `v4l2h264enc` (GStreamer) và `h264_v4l2m2m` (FFmpeg); T8, T21, T24 |
| FFmpeg (libavcodec/libavformat) | Một phần | 60 % | Bản FFmpeg đã làm và đo (tuần 3–4), nhưng bản cuối là GStreamer; xem mục 4 |
| WP1: thu A/V, H.264 phần cứng và AAC | Xong | 100 % | 720p30, AAC 128 kb/s; T19: tiếng sớm 83,5 ms, nằm trong chuẩn ITU-R BT.1359 (đo trên bản FFmpeg) |
| WP2: HLS nhiều rendition | Xong (HLS) | 100 % | 720p, 540p, 360p, master playlist, Nginx HTTPS; DASH chưa làm (đề cho phép HLS hoặc DASH) |
| WP3: tự đổi rendition trong web player | Xong | 100 % | Bộ điều khiển Hybrid riêng; JavaScript và Python cho cùng quyết định trên 4000 vector; T15, T33 |
| Kết quả HW: camera node có mic | Xong phần lớn | 90 % | Chạy và tự khởi động khi cấp điện; chưa có vỏ máy; thời gian khởi động với daemon mới chưa đo lại (53 s là số của bản FFmpeg, T12) |
| Kết quả SW: pipeline mã hoá và cắt segment | Xong | 100 % | Daemon GStreamer, 2 giờ chạy sạch ở cấu hình cuối (T40) |
| Kết quả SW: web player | Xong | 100 % | hls.js 1.7.4 chạy offline, thống kê trực tiếp, tải CSV |
| Kết quả SW: báo cáo bitrate theo băng thông | Phần lớn | 88 % | Có số liệu, bảng và hình (mục 4.2 báo cáo cuối), nhưng chưa tách thành một tài liệu riêng |

Trung bình 10 mục: **94 %**.

## 4. Điểm lệch so với đề cần quyết định

### 4.1 FFmpeg và GStreamer

- Bản FFmpeg vẫn còn đủ trong repo (`scripts/run_abr.sh`, `systemd/abr-hls.service`) và các bài đo tuần 3–4 (T8–T22) làm trên nó.
- Từ tuần 5 pipeline chính chuyển sang GStreamer vì giảm CPU từ 225 % xuống khoảng 80–90 % (T17 so với T24).
- Bản cuối vẫn dùng libavcodec cho AAC (qua phần tử `avenc_aac` của gst-libav) nhưng không dùng libavformat: HLS do `hlssink2` ghi.
- Báo cáo đang trình bày đây là bước nâng cấp có đo ("Level 1" rồi "Level 3"), khớp với bài giảng về tăng tốc phần cứng.
- **Việc cần làm:** một người đại diện nhóm hỏi giảng viên xem GStreamer có được chấp nhận thay FFmpeg làm pipeline chính không.
- **Nếu giảng viên bắt buộc FFmpeg:** có thể demo bằng bản FFmpeg (tắt `abrcam-daemon`, bật `abr-hls`). Chúng tôi chưa thử lại thao tác này trên Pi sau các thay đổi tuần 5–7, nên cần chạy thử trước khi dựa vào.

### 4.2 DASH

Chưa làm DASH. Đề ghi "HLS/DASH" nên chỉ HLS là đủ, nhưng nên nói rõ trong báo cáo là đã chọn HLS.

## 5. Chưa làm hoặc làm chưa đủ (phần kỹ thuật)

1. **Đo lại trên pipeline cuối:** đồng bộ A/V (T19), thống kê khung hình (T20), thời gian khởi động (T12). Hiện là số của bản FFmpeg. T20 trong ánh sáng yếu chưa làm lần nào.
2. **Độ ổn định dài hạn:** mới có 2 giờ liền sạch với giải mã mềm. Chưa biết vì sao khối giải mã phần cứng dừng, và chưa chạy 24 giờ.
3. **Phạm vi thử nghiệm:** chỉ giả lập bằng `tc` trên Wi-Fi của Pi, một lịch 9 bước, một máy xem (Chrome trên laptop). Chưa thử điện thoại, nhiều thiết bị cùng Wi-Fi, hay tình huống đi lại thật.
4. **Giải mã JPEG hiện chạy trên CPU**, không còn trên phần cứng như tuần 5. Đề chỉ yêu cầu H.264 phần cứng nên không vi phạm, nhưng báo cáo cũ nói "Level 3" cần đọc kèm mục 5 và 7 của báo cáo cuối.
5. **Báo cáo bitrate theo băng thông** nằm trong báo cáo cuối và báo cáo tuần 6, chưa là một tài liệu 2–3 trang độc lập.
6. **Bài test tuần 1–2 (T1–T7)** không có trong repo; báo cáo cuối ghi chú điều này.

## 6. Việc nộp bài ngoài đề

| Việc | Trạng thái | Ước tính |
|---|---|---|
| Báo cáo cuối | Bản nháp đủ nội dung, 15 trang; nhóm chưa rà soát; thiếu phần đóng góp tuần 3 của Doanh và Tuyên; cần đối chiếu bảng yêu cầu R1–R8 với đề | 80 % |
| Thuyết trình 12 phút | Slide 13 trang kèm lời thoại xong; video chưa quay; demo chưa diễn tập | 45 % |
| Phát hành | `week6` đã đẩy lên GitHub; chưa merge `main`, chưa tag `v1.0`; job CI mới chưa lên vì token thiếu quyền `workflow` | 60 % |
| Figma, Jira | Chưa cập nhật tuần 5–6 (theo báo cáo tuần 6) | 30 % |

## 7. Số liệu chính để cả nhóm nắm

| Chỉ số | Kết quả | Bài đo |
|---|---|---|
| Stall khi giới hạn 5 → 0,7 → 5 Mbit/s | Thích ứng: **0**. Một luồng 720p: **46** (đứng hình 231 trên 540 s). Ladder cũ: 13 | T33, T34, T30 |
| Độ trễ trung vị | 3,35 s (luồng 720p cố định lên tới 9,1 s) | T33, T34 |
| Chuyển rendition | Xuống sau 4 s, lên sau 6 s (hls.js mặc định lên sau 64 s) | T33, T10 |
| CPU cho 3 rendition | 225 % (FFmpeg) → 91 % (GStreamer, giải mã phần cứng) → 79–87 % (giải mã mềm) | T17, T24, T40 |
| Mô hình SystemC so với đo trên Pi | Sai lệch tốc độ segment trong 2,2 % | T31 |
| Hồi phục khi daemon chết | 4 giây | T27 |
| 5 người xem cùng lúc | 12,4 Mbit/s, 0 lỗi HTTP | T18 |
| Chất lượng mã hoá phần cứng | 43,0 / 42,1 / 40,1 dB PSNR, bitrate lệch dưới 0,2 % | T21 |
| Lỗi pipeline tự đứng | 3 lần mỗi giờ khi dùng bộ giải mã JPEG phần cứng; 0 lần trong 2 giờ với giải mã mềm | T32, T40 |

## 8. Việc cần làm tiếp và đề xuất người làm

Cột người làm chỉ là đề xuất theo work package, nhóm tự điều chỉnh.

| Việc | Đề xuất | Gợi ý hạn | Ghi chú |
|---|---|---|---|
| Hỏi giảng viên về FFmpeg và GStreamer | một người đại diện | sớm nhất | quyết định mục 4.1 |
| Tách báo cáo bitrate theo băng thông 2–3 trang | Vân | 17/12 | lấy từ mục 4.2 báo cáo cuối |
| T20 ánh sáng yếu, A/V sync, thống kê khung hình trên daemon | Doanh | 16–17/12 | dừng stream khoảng 2 phút mỗi bài |
| Đo thời gian khởi động, xem hình sau cài sạch, đổi mật khẩu web, gỡ `sudo` không mật khẩu trên Pi | Tuyên | 16/12 | xem `docs/final_checklist.md`, mục B |
| Merge `week6` vào `main`, tag `v1.0`, thêm lại job CI | Tuyên | 22/12 | cần token có quyền `workflow` hoặc sửa `ci.yml` trên web GitHub |
| Điền đóng góp tuần 3 vào báo cáo | Doanh, Tuyên | 17/12 | báo cáo tuần 3 để trống hai ô này |
| Rà soát báo cáo cuối, đối chiếu R1–R8 với đề | cả ba | 19/12 | `docs/final_report.md`, bản Word trong `docs/reports/` |
| Cập nhật Figma và Jira tuần 5–6 | mỗi người theo work package | 19/12 | cần tài khoản của nhóm |
| Diễn tập demo hai lần, quay video 12 phút | cả ba | 19–21/12 | kịch bản `docs/DEMO.md`; lời thoại trong ghi chú slide |

## 9. Tệp liên quan

| Cần gì | Ở đâu |
|---|---|
| Hướng dẫn cài, cấu hình, chạy test | `README.md` |
| Báo cáo cuối (đầy đủ số liệu và mô hình) | `docs/final_report.md`, `docs/reports/Final report.docx` |
| Danh sách việc còn lại chi tiết, lệnh cụ thể | `docs/final_checklist.md` |
| Kịch bản demo | `docs/DEMO.md` |
| Dữ liệu và hình của tuần 7 | `data/week7/pi/b2/`, `results/week7/` |
| Slide thuyết trình | bản Slides trên claude.ai (riêng tư; chủ sở hữu cần chia sẻ cho nhóm) |
