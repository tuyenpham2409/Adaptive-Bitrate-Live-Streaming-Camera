#!/bin/bash
# One-command installer for ABR-Cam Pro (Week 5) on Raspberry Pi OS (Debian Bookworm+).
# Usage: sudo ./scripts/install.sh [auth_user] [auth_pass]
set -euo pipefail

[ "$(id -u)" -ne 0 ] && { echo "Run with sudo: sudo $0 [user] [pass]"; exit 1; }

REPO_DIR=$(cd "$(dirname "$0")/.." && pwd)
RUN_USER=${SUDO_USER:-$(logname 2>/dev/null || echo pi)}
AUTH_USER=${1:-admin}
AUTH_PASS=${2:-}          # empty: setup_tls_auth.sh generates a random password and prints it

echo "== 1. Installing system packages (GStreamer, Nginx, V4L2, Avahi) =="
apt-get update -qq
apt-get install -y --no-install-recommends \
  python3-gi gir1.2-gstreamer-1.0 \
  gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
  gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav \
  gstreamer1.0-alsa v4l-utils alsa-utils nginx openssl avahi-daemon

echo "== 2. Installing config & offline Web UI =="
mkdir -p /etc/abrcam /var/www/abrcam
[ -f /etc/abrcam/config.json ] || cp "$REPO_DIR/daemon/config.json" /etc/abrcam/config.json
cp -r "$REPO_DIR"/web/* /var/www/abrcam/

echo "== 3. Configuring TLS & Basic Auth + Nginx =="
bash "$REPO_DIR/scripts/setup_tls_auth.sh" "$AUTH_USER" "$AUTH_PASS"
cp "$REPO_DIR/nginx/abr-cam.conf" /etc/nginx/sites-available/abr-cam
ln -sf /etc/nginx/sites-available/abr-cam /etc/nginx/sites-enabled/abr-cam
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

echo "== 4. Installing systemd service (stopping legacy FFmpeg unit if active) =="
systemctl disable --now abr-hls abr-health.timer 2>/dev/null || true
sed -e "s|__ABRCAM_USER__|${RUN_USER}|g" \
    -e "s|__ABRCAM_DIR__|${REPO_DIR}|g" \
    "$REPO_DIR/systemd/abrcam-daemon.service" > /etc/systemd/system/abrcam-daemon.service
sed -e "s|__ABRCAM_USER__|${RUN_USER}|g" \
    -e "s|__ABRCAM_DIR__|${REPO_DIR}|g" \
    "$REPO_DIR/systemd/abrcam-powerlog.service" > /etc/systemd/system/abrcam-powerlog.service
systemctl daemon-reload
systemctl enable --now abrcam-daemon.service
systemctl enable --now abrcam-powerlog.service     # supply-voltage log: /var/log/abrcam/power_log.csv (survives reboots)

echo ""
echo "ABR-Cam Pro installed!"
echo "  Open: https://abr-cam.local/  (user: ${AUTH_USER}; password: the one you gave, or the one printed in step 3)"
echo "  Logs: journalctl -u abrcam-daemon -f   (supply voltage / throttling: /var/log/abrcam/power_log.csv)"
