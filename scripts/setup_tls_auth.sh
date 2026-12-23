#!/bin/bash
# Generate self-signed TLS cert for abr-cam.local and Basic Auth credentials for Nginx.
# Usage: sudo ./scripts/setup_tls_auth.sh [username] [password]
# Without a password a random one is generated and printed once (the repo is public, so no default password exists).
set -euo pipefail

USER_NAME=${1:-admin}
USER_PASS=${2:-}
if [ -z "$USER_PASS" ]; then
  USER_PASS=$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-16)
  echo "No password given: generated one for '$USER_NAME': $USER_PASS   (write it down, it is not stored in clear anywhere)"
fi
SSL_DIR=/etc/nginx/ssl
HTPASSWD=/etc/nginx/.abrcam_htpasswd
HOST_IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "127.0.0.1")

mkdir -p "$SSL_DIR"
if [ ! -f "$SSL_DIR/abrcam.crt" ]; then
  openssl req -x509 -nodes -days 825 -newkey rsa:2048 \
    -keyout "$SSL_DIR/abrcam.key" \
    -out "$SSL_DIR/abrcam.crt" \
    -subj "/CN=abr-cam.local/O=ABR-Cam Pro" \
    -addext "subjectAltName=DNS:abr-cam.local,DNS:localhost,IP:${HOST_IP},IP:127.0.0.1"
  chmod 600 "$SSL_DIR/abrcam.key"
  echo "Generated TLS cert at $SSL_DIR/abrcam.crt (SAN: abr-cam.local, $HOST_IP)"
else
  echo "TLS cert already exists at $SSL_DIR/abrcam.crt"
fi

if command -v htpasswd >/dev/null 2>&1; then
  htpasswd -bc "$HTPASSWD" "$USER_NAME" "$USER_PASS"
else
  # Fallback using openssl apr1 hash if apache2-utils is not installed
  HASH=$(openssl passwd -apr1 "$USER_PASS")
  echo "${USER_NAME}:${HASH}" > "$HTPASSWD"
fi
chmod 640 "$HTPASSWD"
chown root:www-data "$HTPASSWD" 2>/dev/null || true
echo "Configured Basic Auth user '$USER_NAME' in $HTPASSWD"
