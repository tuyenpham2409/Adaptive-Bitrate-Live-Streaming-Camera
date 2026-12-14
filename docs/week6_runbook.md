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

### Lịch tối ưu (tính lại 14/12) — chỉ T32 dài hơn 30 phút

Các bài test dùng chung **một** Pi và một đường Wi-Fi nên đường găng là chuỗi nối tiếp trên Pi; không thể
song song hoá T31/T33/T34/T32 với nhau (tc và việc đổi cấu hình làm sai số đo của bài kia). Thời gian thật
tính từ script: `tc_steps.sh 60` = 9 x 60 s = 9 phút, `soak_log.sh 3600` = 60 phút, `seg_rates.sh 60` = 1 phút.

| Mốc | Việc trên Pi (nối tiếp) | Phút |
|---|---|---|
| 0:00 | §1 chuẩn bị Pi: `vcgencmd`, checkout `week6`, `mkdir`, sao lưu cấu hình | 4 |
| 0:04 | T31A: `seg_rates.sh 60` trên ladder cũ (kiểm `master.m3u8` đang là 500k trước) | 2 |
| 0:06 | Đổi sang cấu hình mới, restart daemon, kiểm `BANDWIDTH=3043000/1575000/670000` | 2 |
| 0:08 | **T33** + T31B chạy nền (xem dưới): 30 s khởi động viewer, tc 9 phút, tải CSV + `scp` | 11 |
| 0:19 | **T34**: đổi `config_single720.json`, reload, 30 s khởi động, tc 9 phút, tải CSV + `scp` | 12 |
| 0:31 | Khôi phục cấu hình chuẩn, **reload viewer (Ctrl+Shift+R)**, bật `soak_log.sh` ngay | 2 |
| 0:33 | **T32** soak 60 phút; tắt Wi-Fi người xem 30 s ở **mốc 1:03** (phút 30 của soak) | 60 |
| 1:33 | Đóng soak: `stability_report.py`, `journalctl`, `vcgencmd get_throttled` | 2 |
| 1:35 | **Xong phần bắt buộc.** T35 trên Pi (tuỳ chọn) | +15 |

Đường găng trên Pi là **95 phút** (110 phút nếu có T35). Tính cả phần còn lại sau soak (~10 phút điền số liệu
T32 và commit) thì xong sau **~105 phút** (~120 phút nếu có T35). Làm tuần tự theo bảng ở đầu (5+12+12+65+15 = 109)
cộng ~10 phút chuyển tiếp giữa các bước và ~25 phút phân tích dồn cuối thì mất **~145 phút** với cùng phạm vi
(có T35). Lịch này tiết kiệm **~25 phút mà không cắt bài nào**, nhờ:

1. **T31B chạy nền trong lúc viewer khởi động của T33.** Tốc độ segment chỉ phụ thuộc cấu hình encoder, không
   phụ thuộc băng thông, nên đo trong 60 s đầu của T33 (bước `none`, chưa giới hạn) vẫn hợp lệ (-2 phút):
   ```bash
   # ngay sau 'sudo systemctl restart abrcam-daemon && sleep 10' của T31B:
   cd $REPO && ./scripts/seg_rates.sh 60 > data/week6/pi/t31/seg_rates_w6_400k.csv &
   # rồi mở Chrome cho T33 trong lúc nó chạy
   ```
2. **Bật soak ngay sau khi khôi phục cấu hình**, không nghỉ giữa T34 và T32 (-2 phút, không cần restart hai lần).
3. **Mọi việc trên laptop chạy trong 60 phút của T32** (song song, không đụng Pi):
   - Doanh: phân tích T31, so với `results/week6/systemc_v4.csv`, tính sai lệch %.
   - Vân: `abr_run_summary.py` cho T30/T33/T34 (§7), Bảng 4, hình 6, điền các ô `[CONFIRM]` của T31/T33/T34.
   - Tuyên: canh soak, tắt/bật Wi-Fi viewer đúng mốc 1:03 và ghi số giây đến khi video chạy lại. Phần T35 trên
     laptop (`bash -n`, `node tests/test_abr_port.js`, `tests/test_week5.py`) đã chạy xong ngày 14/12: 4/4 pass.
   - Không dùng máy viewer cho việc nặng CPU, và nhớ máy đó mất mạng trong 30 s ở mốc 1:03.
   Sau 1:35 chỉ còn điền số liệu T32 và commit (~10 phút), thay vì ~25 phút phân tích dồn cuối.
4. T35 trên Pi để **cuối cùng**: nó đổi thư mục chạy của systemd và restart daemon nên không thể trùng T32, và
   nếu lỗi cũng không làm mất dữ liệu T31–T34.

Nếu chỉ có một người thao tác, đường găng không đổi (Pi là nút cổ chai); chỉ gộp các việc laptop vào 60 phút soak.
Phương án khi thiếu giờ (phải nêu rõ trong báo cáo): soak 45 phút, tắt Wi-Fi ở phút 22 (tiết kiệm 15 phút).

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

**Nếu không ping được Pi (gặp ngày 14/12):** `172.20.10.2` là dải của hotspot iPhone (gateway `172.20.10.1`).
Kiểm tra laptop đang ở mạng nào trước khi nghi ngờ Pi:

```bash
nmcli -t -f ACTIVE,SSID dev wifi | grep '^yes'; ip -br addr show wlp2s0   # phải thấy 172.20.10.x
ping -c2 172.20.10.2; avahi-resolve -n abr-cam.local
```

- Laptop ở dải khác (ví dụ hotspot realme `10.214.128.x`) mà Pi không trả lời ping, IPv6 link-local hay mDNS: Pi
  đang ở mạng khác hoặc đã tắt. Đưa laptop về đúng hotspot mà Pi đã lưu, hoặc xem danh sách thiết bị trong
  cài đặt hotspot của điện thoại (tên `abr-cam`) để lấy IP mới rồi `ssh g1pi@<IP mới>`.
- `abr-cam.local` chỉ phân giải khi cả hai cùng mạng và mạng cho phép multicast; hotspot có thể chặn.
- Dự phòng không phụ thuộc Wi-Fi: cáp Ethernet laptop–Pi rồi `ssh g1pi@abr-cam.local`. Cáp này còn giúp SSH
  **không rớt ở bước 700 kbit/s**, vì `tc` chỉ giới hạn `wlan0` (viewer vẫn phải xem qua Wi-Fi).
- Chép khoá SSH một lần để các script chạy không cần gõ mật khẩu: `ssh-copy-id g1pi@<IP>`.

**Hotspot điện thoại chặn thiết bị nói chuyện với nhau (realme, 14/12):** Pi hiện trong danh sách thiết bị của
hotspot nhưng laptop không có ARP, ping, mDNS nào tới nó. Khi không có iPhone, dùng `scripts/laptop_ap.sh`: laptop
phát đúng SSID và mật khẩu `realme 10 Pro+ 5G` nên Pi tự nối vào, không cần sửa gì trên Pi.

1. Cắm cáp USB, bật **USB tethering** trên điện thoại (internet cho laptop và, qua NAT, cho cả Pi để `git pull`).
2. **Tắt Wi-Fi hotspot** của điện thoại (giữ USB tethering), nếu không Pi vẫn bám vào hotspot điện thoại.
3. `scripts/laptop_ap.sh up`, đợi 30–90 s, `scripts/laptop_ap.sh pi` để lấy IP Pi (dạng `10.42.0.x`).
4. Dùng IP đó thay cho `172.20.10.2` ở mọi nơi (SSH, `https://<IP>/?abr=custom&sync=3`). `abr-cam.local` cũng nên chạy.
5. T32: thay "tắt Wi-Fi laptop người xem 30 s" bằng `scripts/laptop_ap.sh pause 30` ở mốc 1:03. Thời gian
   "đến khi video chạy lại" khi đó gồm cả lúc Pi nối lại Wi-Fi; ghi rõ điều này trong báo cáo.
6. Xong việc: `scripts/laptop_ap.sh down` để laptop về Wi-Fi khách.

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

**Pi của nhóm không phải git repo (kiểm tra 14/12):** `~/Adaptive-Bitrate-Live-Streaming-Camera` trên Pi được chép tay,
không có `.git`, nên `git fetch/checkout` ở trên không chạy được. Đẩy từ laptop (đang ở nhánh `week6`) bằng rsync,
file bị ghi đè được giữ lại trong `~/backup_before_week6`:

```bash
rsync -ai --backup --backup-dir=/home/g1pi/backup_before_week6 --exclude __pycache__ \
  -e "ssh -i ~/.ssh/id_abrcam -o IdentitiesOnly=yes" \
  scripts tools daemon web nginx systemd tests g1pi@<IP>:/home/g1pi/Adaptive-Bitrate-Live-Streaming-Camera/
```

Pi chưa cài `pandas`: `stability_report.py`, `abr_run_summary.py` và đoạn `pandas` của T31 chạy trên **laptop** sau
khi `scp` CSV về. `sudo` trên Pi đòi mật khẩu (không NOPASSWD), nên các bước `sudo cp/systemctl/tc_steps.sh` cần
người gõ mật khẩu hoặc cấp NOPASSWD tạm thời cho `g1pi` và gỡ ngay sau khi xong tuần 6.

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
   **Kiểm tra bắt buộc trước khi chạy tc: video phải ĐANG PHÁT.** Nút điều khiển hiện ⏸ (không phải ▶), đồng hồ
   video chạy, `Buffer` 2–5 s và `Live Latency` 3–4 s. Ngày 14/12 lần chạy T33 đầu bị hủy vì video đứng ở `0:00 / 2:01`
   (Buffer 121 s, Latency 3,92 s là giá trị cũ): hls.js vẫn tải segment khi video tạm dừng, còn `v.play().catch(() => {})`
   trong `app.js` nuốt lỗi tự phát nên không có cảnh báo. Trong 9 phút chạy không bấm video, thanh điều khiển hay phím
   (Space/K cũng tạm dừng). Dữ liệu hợp lệ khi `buffer_s` max < 5 s và không có khoảng trống trong log.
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

## Kết quả T32 ngày 14/12 và việc còn mở

- **Soak 60 phút** (16:36–17:36, 1625 mẫu, không khoảng trống): CPU trung bình 93 % của một lõi, nhiệt độ tối đa
  40,9 °C, `throttled` luôn 0x0, `/dev/shm/hls` 0–6 MB. Dữ liệu: `data/week6/pi/t32/` (`t32_soak_1h.csv`,
  `viewer_log_part1..3_*.csv`, `wifi_drop.log`, `report_full.md`).
- **Tắt Wi-Fi 30 s** (AP tắt 17:06:10–17:06:46): hình đứng 47 s, chạy lại 11 s sau khi AP bật lại, pipeline trên Pi
  không bị ảnh hưởng. Thời gian này gồm cả lúc Pi tự nối lại Wi-Fi.
- **Pipeline trên Pi tự đứng 3 lần** (16:54, 17:23, 17:34; cách nhau 18, 29, 11 phút): CPU encoder tụt về ~5 %, playlist
  không có segment mới ~13 s, watchdog khởi động lại. Không có log kernel/service nào lúc đó, không có tác vụ định kỳ
  (đã kiểm tra `systemctl list-timers`, cron). **Nguyên nhân chưa rõ.** Việc cho tuần 7: chạy daemon với `GST_DEBUG`
  (v4l2, alsa, hlssink2) hoặc thử bỏ audio / giảm số nhánh `v4l2h264enc` để thu hẹp.
- **Verdict của `stability_report.py` ("RSS grows 231 MB/day") là giả**: RSS của daemon nhảy +3–4 MB sau mỗi lần
  restart pipeline (80 → 84 → 87 → 90 MB), còn trong từng đoạn chạy liên tục gần như phẳng (−0,1 / +0,4 / +1,3 MB/h).
  Đoạn sạch dài nhất 29 phút, dưới ngưỡng 30 phút của công cụ nên không có kết luận rò rỉ. Cần soak 1 giờ **không có
  restart** để kết luận.
- **Lỗi người xem đã sửa** (`web/app.js`): khi daemon dừng pipeline, hlssink2 ghi `#EXT-X-ENDLIST` khoảng 1 s; player
  nào tải playlist đúng lúc đó coi luồng đã kết thúc (`video.ended`), ngừng tải và đứng cho tới khi F5. Cả 3 lần đứng
  trong T32 là do lỗi này (đứng 5, 5 và 13 phút). Nay player tự tải lại khi video `ended` hoặc 10 s không có segment mới.
  Đã thử trên laptop (ffmpeg giả lập, 4 kịch bản) và trên Pi (`POST 127.0.0.1:8080/api/restart` lúc 17:48:13 → player nối lại
  17:48:17).
- **Khi đo tc (T33/T34) thêm `&rc=0` vào URL** (`?abr=custom&sync=3&rc=0`) để một lần tải lại player không làm sai số đo.
  Mặc định `rc=10` (giây); `rc=0` tắt hẳn.
- **T35 trên Pi (14/12 tối, mạng HP 803)**: `git clone --depth 1 --branch week6` (af73648) vào `~/abrcam_clean`, `sudo scripts/install.sh`
  exit 0 sau 49 s; restart daemon xong thì playlist tươi sau 4 s, đủ 3/3 rendition, unit systemd trỏ vào bản clone mới,
  daemon và nginx `active`, 0 restart, web trả 401. Pi đã có sẵn gói apt, chứng chỉ TLS và `/etc/abrcam/config.json` nên
  chưa phải cài trên hệ điều hành trắng; chưa mở trình duyệt xem hình sau cài. `install.sh` đặt lại đăng nhập web về
  `admin` / mật khẩu mặc định của repo.
