#!/bin/bash
# Laptop thành điểm phát Wi-Fi cho Pi. Dùng khi hotspot điện thoại chặn các thiết bị nói chuyện với nhau
# (laptop và Pi cùng nối hotspot nhưng laptop không ping được Pi, không thấy mDNS abr-cam.local).
# Pi đã lưu mạng "realme 10 Pro+ 5G" nên tự nối vào AP của laptop nếu SSID và mật khẩu giống hệt.
#
# Dùng:  scripts/laptop_ap.sh up        tạo và bật AP (DHCP + NAT, dải 10.42.0.0/24, laptop là 10.42.0.1)
#        scripts/laptop_ap.sh status    trạng thái AP, đường internet, máy khách đã nối
#        scripts/laptop_ap.sh pi        tìm IP của Pi trong dải 10.42.0.0/24
#        scripts/laptop_ap.sh pause 30  tắt AP 30 s rồi bật lại (T32: mô phỏng rớt Wi-Fi của người xem)
#        scripts/laptop_ap.sh down      tắt AP, trả laptop về Wi-Fi khách
# Biến môi trường: AP_SSID (mặc định "realme 10 Pro+ 5G"), AP_PSK (mặc định đọc từ profile Wi-Fi đã lưu
# cùng tên SSID, nếu không có thì hỏi), AP_IF (mặc định card Wi-Fi đầu tiên), AP_CHANNEL (mặc định 6).
# Internet của laptop phải đi bằng đường khác Wi-Fi (USB tethering từ điện thoại), nếu không `up` sẽ cắt mạng.
set -u
SSID=${AP_SSID:-realme 10 Pro+ 5G}
CON=abr-ap
CHAN=${AP_CHANNEL:-6}
IF=${AP_IF:-$(nmcli -t -f DEVICE,TYPE device | awk -F: '$2=="wifi"{print $1; exit}')}
[ -n "$IF" ] || { echo "không thấy card Wi-Fi"; exit 1; }

have_con() { nmcli -t -f NAME connection show | grep -qxF "$1"; }
other_routes() { ip route show default | awk -v i="$IF" '$5!=i{print $5}'; }

up() {
  if [ -z "$(other_routes)" ]; then
    echo "CẢNH BÁO: internet của laptop đang đi qua $IF. Bật AP sẽ cắt internet (laptop và Pi đều mất mạng)."
    echo "Cắm cáp USB và bật USB tethering trên điện thoại trước, rồi chạy lại."
    read -r -p "Vẫn tiếp tục? [y/N] " a; [ "$a" = y ] || exit 1
  fi
  PSK=${AP_PSK:-}
  if [ -z "$PSK" ] && have_con "$SSID"; then
    PSK=$(nmcli -s -g 802-11-wireless-security.psk connection show "$SSID" 2>/dev/null)
  fi
  if [ ${#PSK} -lt 8 ]; then
    read -rs -p "Mật khẩu hotspot realme (đúng mật khẩu Pi đã lưu): " PSK; echo
  fi
  [ ${#PSK} -ge 8 ] || { echo "mật khẩu WPA2 phải từ 8 ký tự"; exit 1; }
  # không để laptop tự nối lại hotspot điện thoại khi AP đang chạy
  have_con "$SSID" && nmcli connection modify "$SSID" connection.autoconnect no
  have_con "$CON" && nmcli connection delete "$CON" >/dev/null
  nmcli connection add type wifi ifname "$IF" con-name "$CON" ssid "$SSID" \
    connection.autoconnect no \
    802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel "$CHAN" \
    ipv4.method shared ipv4.addresses 10.42.0.1/24 ipv6.method ignore \
    wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
    wifi-sec.psk "$PSK" >/dev/null || exit 1
  unset PSK
  nmcli connection up "$CON" ifname "$IF" || exit 1
  echo "AP '$SSID' đã bật trên $IF (kênh $CHAN). Đợi 30-90 s cho Pi nối vào rồi chạy: $0 pi"
}

status() {
  echo "== card $IF"
  nmcli -t -f GENERAL.STATE,GENERAL.CONNECTION device show "$IF" | head -2
  iw dev "$IF" info 2>/dev/null | awk '/type|ssid|channel/'
  echo "== internet (đường mặc định)"; ip route show default
  echo "== máy khách đã nối AP (MAC)"; iw dev "$IF" station dump 2>/dev/null | awk '/^Station/{print $2}'
}

find_pi() {
  seq 2 254 | xargs -P 64 -I{} sh -c 'ping -c1 -W1 10.42.0.{} >/dev/null 2>&1'
  echo "IP đã trả lời, kèm MAC (Pi có MAC bắt đầu b8:27:eb, dc:a6:32, e4:5f:01, d8:3a:dd hoặc 2c:cf:67):"
  ip neigh show dev "$IF" | awk '$2=="lladdr" {print "  " $1, $3}'
  avahi-resolve -4 -n abr-cam.local 2>/dev/null || true
}

pause() {
  n=${1:-30}
  echo "$(date +%T) tắt AP $n s"; nmcli connection down "$CON" >/dev/null
  sleep "$n"
  nmcli connection up "$CON" ifname "$IF" >/dev/null; echo "$(date +%T) AP đã bật lại"
}

down() {
  have_con "$CON" && nmcli connection delete "$CON" >/dev/null
  have_con "$SSID" && nmcli connection modify "$SSID" connection.autoconnect yes
  nmcli device wifi rescan >/dev/null 2>&1 || true
  echo "đã tắt AP; laptop sẽ tự nối lại Wi-Fi đã lưu"
}

case "${1:-}" in
  up) up ;;
  status) status ;;
  pi) find_pi ;;
  pause) pause "${2:-30}" ;;
  down) down ;;
  *) sed -n '2,12p' "$0"; exit 1 ;;
esac
