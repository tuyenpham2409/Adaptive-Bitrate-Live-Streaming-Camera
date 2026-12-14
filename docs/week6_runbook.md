# Week 6 runbook (9/12 – 15/12/2026) — board tests T31–T35

Mục tiêu tuần 6: sửa lỗi 13 stall ở bước 700 kbit/s của T30 (tuần 5), đưa latency về ~3 s sau stall,
đo 1 giờ ổn định cho daemon GStreamer, và đo baseline single-bitrate 720p (yêu cầu "bitrate-vs-bandwidth
test report" của đề). Các thay đổi code đã nằm trên nhánh `week6`.

| Test | Ai chạy | Thời gian | Kết quả lưu ở |
|---|---|---|---|
| T31 tốc độ segment thực tế từng rendition, ladder cũ (500k) và mới (400k) | Doanh | 5 phút | `data/week6/pi/t31/` |
| T32 soak 1 giờ + rớt Wi-Fi người xem 30 s ở phút 30 | Tuyên | 65 phút | `data/week6/pi/t32/` |
| T33 tc 9 x 60 s, ladder mới + live catch-up | Vân | 12 phút | `data/week6/pi/t33/` |
| T34 tc 9 x 60 s, baseline 1 rendition 720p (không ABR) | Vân + Doanh | 12 phút | `data/week6/pi/t34/` |
| T35 cài đặt từ clone sạch bằng `install.sh` (tuỳ chọn) | Tuyên | 15 phút | ghi chú trong báo cáo |

Thứ tự khuyên dùng: T31A → đổi cấu hình → T31B → T33 → T34 → khôi phục cấu hình → T32 (để chạy nền, làm
việc khác trong lúc chờ). Không chạy T32 cùng lúc với T33/T34 (tc làm sai số đo soak).

## 0. Lấy code (laptop của Vân)

```bash
cd ~/Adaptive-Bitrate-Live-Streaming-Camera
git fetch origin && git status -sb          # không có file "modified" mới làm tiếp
git checkout week5 && git pull
git checkout -b week6
git am ~/Downloads/week6.patch               # file patch Claude gửi
git push -u origin week6
```

## 1. Kết nối Pi

Laptop và Pi cùng hotspot (2.4 GHz). `ssh g1pi@172.20.10.2` (hostname `abr-cam`).

```bash
vcgencmd get_throttled                      # phải là throttled=0x0 (nếu khác: kiểm tra sạc 5V/3A)
systemctl is-active abrcam-daemon           # active
systemctl cat abrcam-daemon | grep ExecStart  # cho biết thư mục repo trên Pi, gọi là $REPO bên dưới
REPO=/đường/dẫn/ở/trên/không/có/daemon/...   # ví dụ REPO=~/Adaptive-Bitrate-Live-Streaming-Camera
cd $REPO && git status -sb                  # có file modified -> git stash trước
git fetch origin && git checkout week6 && git pull
mkdir -p data/week6/pi/{t31,t32,t33,t34}
sudo cp /etc/abrcam/config.json /etc/abrcam/config_w5_backup.json
```

## 2. T31 — tốc độ segment thực tế (Doanh)

Không cần người xem; daemon vẫn ghi segment.

```bash
./scripts/seg_rates.sh 60 > data/week6/pi/t31/seg_rates_w5_500k.csv     # ladder cũ đang chạy

sudo cp daemon/config.json /etc/abrcam/config.json        # 360p = 400k + BANDWIDTH theo TS
sudo cp -r web/* /var/www/abrcam/                         # app.js có live catch-up
sudo systemctl restart abrcam-daemon && sleep 10
cat /dev/shm/hls/master.m3u8                              # phải thấy BANDWIDTH=3043000 / 1575000 / 670000
./scripts/seg_rates.sh 60 > data/week6/pi/t31/seg_rates_w6_400k.csv

for f in data/week6/pi/t31/*.csv; do echo $f; python3 -c "import pandas as p,sys; d=p.read_csv(sys.argv[1]); print(d.groupby('rendition').kbps.describe()[['count','mean','50%','max']].round(1))" $f; done
```

So sánh với SystemC v4 (`results/week6/systemc_v4.csv`): 360p TS 500k ≈ 712 kb/s (727 nếu có SDT),
400k ≈ 609 (624); 540p ≈ 1432; 720p ≈ 2766. Sai lệch < 5 % là mô hình đúng.

## 3. T33 — tc sweep với ladder mới (Vân)

1. Chrome trên laptop: `https://172.20.10.2/?abr=custom&sync=3` (chấp nhận cảnh báo chứng chỉ,
   đăng nhập Basic Auth). Nhấn **Ctrl+Shift+R** để chắc chắn tải `app.js` mới.
2. Để tab ở **foreground**, không thu nhỏ, không chuyển tab suốt 9 phút (Chrome làm chậm tab ẩn → log có lỗ,
   như log T15 tuần 4).
3. Đợi 30 s cho ổn định, rồi trên SSH thứ hai:

```bash
cd $REPO/data/week6/pi/t33 && sudo $REPO/scripts/tc_steps.sh wlan0 60   # 9 phút, tự gỡ limit khi xong
```

4. Xong thì bấm **CSV** trên trang, chuyển file vào repo trên laptop:

```bash
mkdir -p data/week6/pi/t33 && mv ~/Downloads/abr_log_*.csv data/week6/pi/t33/
scp g1pi@172.20.10.2:"$REPO/data/week6/pi/t33/tc_steps_*.csv" data/week6/pi/t33/
```

## 4. T34 — baseline 1 rendition 720p (Vân + Doanh)

```bash
sudo cp $REPO/daemon/config_single720.json /etc/abrcam/config.json
sudo systemctl restart abrcam-daemon && sleep 10 && cat /dev/shm/hls/master.m3u8   # chỉ còn 720p
```

Reload trang (Ctrl+Shift+R), đợi 30 s, chạy tc như bước 3 trong thư mục `t34`, tải CSV, chép như trên.
Dự đoán của mô hình: stall từ bước 2.5 Mbit/s trở xuống, latency tăng mạnh (hls.js có thể nhảy về live edge).

Khôi phục cấu hình chuẩn **ngay sau khi xong**:

```bash
sudo cp $REPO/daemon/config.json /etc/abrcam/config.json && sudo systemctl restart abrcam-daemon
```

## 5. T32 — soak 1 giờ (Tuyên)

Một người xem mở trang và để chạy. Trên Pi:

```bash
cd $REPO && nohup ./scripts/soak_log.sh data/week6/pi/t32/t32_soak_1h.csv 3600 >/dev/null 2>&1 &
date                                                 # ghi lại giờ bắt đầu
```

Ở phút ~30: tắt Wi-Fi laptop người xem 30 s rồi bật lại; ghi giờ và số giây đến khi video chạy lại.
Sau 60 phút:

```bash
python3 tools/stability_report.py data/week6/pi/t32/t32_soak_1h.csv --md data/week6/pi/t32/report.md
journalctl -u abrcam-daemon --since "-70 min" | grep -ci "restart\|error"
vcgencmd get_throttled
```

## 6. T35 — cài đặt từ clone sạch (Tuyên, tuỳ chọn)

Trên laptop Ubuntu không cần Pi: `git clone ... && cd ... && bash -n scripts/*.sh && node tests/test_abr_port.js`.
Trên Pi (chỉ khi rảnh, sau T32): clone vào `~/abr-clean`, `sudo ./scripts/install.sh admin <mật-khẩu>`,
bấm giờ đến khi video chạy, rồi `sudo systemctl restart abrcam-daemon` từ repo chính để quay lại.
**Lưu ý:** `install.sh` không ghi đè `/etc/abrcam/config.json` nếu đã có, và trỏ systemd vào thư mục clone mới.

## 7. Phân tích (Vân, laptop)

```bash
python3 tools/abr_run_summary.py \
  --run "T30 w5=data/week5/pi/t15/abr_log_*.csv,data/week5/pi/t15/tc_steps_*.csv" \
  --run "T33 w6=data/week6/pi/t33/abr_log_*.csv,data/week6/pi/t33/tc_steps_*.csv" \
  --run "T34 720p only=data/week6/pi/t34/abr_log_*.csv,data/week6/pi/t34/tc_steps_*.csv" \
  --fig results/week6/fig_t33_t34_pi.png --csv results/week6/t33_t34_summary.csv
SYSTEMC=/opt/systemc models/run_systemc_v4.sh        # nếu laptop có SystemC 2.3.4
python3 models/w6_ladder_sim.py
git add data/week6 results/week6 && git commit -m "Week 6: board results T31-T34" && git push
```

Gửi lại cho Claude: bảng in ra của `abr_run_summary.py`, kết quả T31 (bước 2), `report.md` của T32
và thời gian phục hồi Wi-Fi → điền vào Report week 6 (các ô **[CONFIRM]**).

## An toàn phần cứng

- Không rút nguồn Pi khi đang chạy; tắt bằng `sudo poweroff` và đợi đèn xanh tắt hẳn.
- Nếu `tc_steps.sh` bị ngắt bất thường: `sudo tc qdisc del dev wlan0 root`.
- Mất SSH khi tc ở 700 kbit/s là bình thường (cùng đường truyền); đợi bước sau hoặc dùng tty khác.
