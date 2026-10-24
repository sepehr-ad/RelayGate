#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 4 ]]; then
  echo "Usage: $0 FQDN UPSTREAM_IP UPSTREAM_HTTPS_PORT INSTALL_DIR" >&2
  exit 2
fi

GATEWAY_FQDN=$1
UPSTREAM_IP=$2
UPSTREAM_PORT=$3
INSTALL_DIR=$4
NGINX_ROOT=${RELAYGATE_NGINX_ROOT:-/etc/nginx}
BACKUP_ROOT=${RELAYGATE_NGINX_BACKUP_ROOT:-/var/backups/relaygate/nginx}
NGINX_BIN=${RELAYGATE_NGINX_BIN:-nginx}
SYSTEMCTL_BIN=${RELAYGATE_SYSTEMCTL_BIN:-systemctl}
SKIP_RELOAD=${RELAYGATE_SKIP_NGINX_RELOAD:-0}
TEMP_CONFIG=""

cleanup() {
  [[ -z "$TEMP_CONFIG" ]] || rm -f "$TEMP_CONFIG"
}
trap cleanup EXIT

reload_nginx() {
  if [[ "$SKIP_RELOAD" == "1" ]]; then
    return 0
  fi
  if command -v "$SYSTEMCTL_BIN" >/dev/null 2>&1 && "$SYSTEMCTL_BIN" is-active --quiet nginx; then
    "$SYSTEMCTL_BIN" reload nginx
  else
    "$NGINX_BIN" -s reload
  fi
}

[[ "$GATEWAY_FQDN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ && "$GATEWAY_FQDN" == *.* ]] || {
  echo "Invalid gateway FQDN." >&2
  exit 1
}
[[ "$UPSTREAM_IP" =~ ^[0-9a-fA-F:.]+$ ]] || { echo "Invalid upstream IP." >&2; exit 1; }
[[ "$UPSTREAM_PORT" =~ ^[0-9]+$ ]] && (( UPSTREAM_PORT >= 1 && UPSTREAM_PORT <= 65535 )) || {
  echo "Invalid upstream HTTPS port." >&2
  exit 1
}
command -v "$NGINX_BIN" >/dev/null 2>&1 || { echo "Host Nginx was not found." >&2; exit 1; }

SITES_AVAILABLE="$NGINX_ROOT/sites-available"
SITES_ENABLED="$NGINX_ROOT/sites-enabled"
CONF_D="$NGINX_ROOT/conf.d"
[[ -d "$SITES_AVAILABLE" && -d "$SITES_ENABLED" ]] || {
  echo "Expected $SITES_AVAILABLE and $SITES_ENABLED directories were not found." >&2
  exit 1
}
mkdir -p "$CONF_D" "$BACKUP_ROOT"

"$NGINX_BIN" -t

SITE_ID=$(printf '%s' "$GATEWAY_FQDN" | tr -c 'A-Za-z0-9_-' '-')
SITE_AVAILABLE="$SITES_AVAILABLE/relaygate-${SITE_ID}.conf"
SITE_ENABLED="$SITES_ENABLED/relaygate-${SITE_ID}.conf"
TARGET_REAL=$(readlink -m "$SITE_AVAILABLE")
FQDN_REGEX=$(printf '%s' "$GATEWAY_FQDN" | sed 's/[][\\.^$*+?(){}|]/\\&/g')
SERVER_NAME_PATTERN="^[[:space:]]*server_name[[:space:]]+([^;]*[[:space:]])?${FQDN_REGEX}([[:space:]]|;)"

while IFS= read -r candidate; do
  [[ -n "$candidate" ]] || continue
  candidate_real=$(readlink -f "$candidate" 2>/dev/null || readlink -m "$candidate")
  if [[ "$candidate_real" != "$TARGET_REAL" ]]; then
    echo "Another Nginx file already declares server_name $GATEWAY_FQDN:" >&2
    echo "  $candidate" >&2
    echo "Refusing to overwrite an unrelated virtual host." >&2
    exit 1
  fi
done < <(grep -RIlE "$SERVER_NAME_PATTERN" "$NGINX_ROOT" 2>/dev/null || true)

if [[ -e "$SITE_AVAILABLE" ]] && ! grep -Fq "Managed by RelayGate installer" "$SITE_AVAILABLE"; then
  echo "Existing unmanaged Nginx file will not be overwritten: $SITE_AVAILABLE" >&2
  exit 1
fi

BACKUP_DIR=$(mktemp -d "$BACKUP_ROOT/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")
BACKUP_AVAILABLE=""
PREVIOUS_LINK=""
if [[ -e "$SITE_AVAILABLE" ]]; then
  BACKUP_AVAILABLE="$BACKUP_DIR/site.conf"
  cp -a "$SITE_AVAILABLE" "$BACKUP_AVAILABLE"
fi
if [[ -L "$SITE_ENABLED" ]]; then
  PREVIOUS_LINK=$(readlink "$SITE_ENABLED")
elif [[ -e "$SITE_ENABLED" ]]; then
  echo "Existing non-symlink Nginx site will not be overwritten: $SITE_ENABLED" >&2
  exit 1
fi

rollback() {
  rm -f "$SITE_ENABLED" "$SITE_AVAILABLE"
  if [[ -n "$BACKUP_AVAILABLE" ]]; then cp -a "$BACKUP_AVAILABLE" "$SITE_AVAILABLE"; fi
  if [[ -n "$PREVIOUS_LINK" ]]; then ln -s "$PREVIOUS_LINK" "$SITE_ENABLED"; fi
}

TEMP_CONFIG=$(mktemp "$SITES_AVAILABLE/.relaygate.XXXXXX")
cat > "$TEMP_CONFIG" <<EOF
# Managed by RelayGate installer. Local edits may be replaced during upgrade.
server {
    listen 80;
    server_name $GATEWAY_FQDN;
    return 301 https://\$host\$request_uri;
}

server {
    listen 443 ssl;
    server_name $GATEWAY_FQDN;

    ssl_certificate $INSTALL_DIR/certs/tls.crt;
    ssl_certificate_key $INSTALL_DIR/certs/tls.key;

    access_log /var/log/nginx/relaygate-access.log;
    error_log /var/log/nginx/relaygate-error.log warn;
    client_max_body_size 1m;

    location ^~ /v1/routes/ {
        proxy_pass https://$UPSTREAM_IP:$UPSTREAM_PORT;
        proxy_ssl_server_name on;
        proxy_ssl_name $GATEWAY_FQDN;
        # The upstream is host-local by default and uses the same checked certificate.
        proxy_ssl_verify off;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_connect_timeout 5s;
        proxy_send_timeout 30s;
        proxy_read_timeout 30s;
        proxy_buffering off;
    }

    location / {
        return 404;
    }
}
EOF
chmod 644 "$TEMP_CONFIG"
mv "$TEMP_CONFIG" "$SITE_AVAILABLE"
TEMP_CONFIG=""
ln -sfn "$SITE_AVAILABLE" "$SITE_ENABLED"

if ! "$NGINX_BIN" -t; then
  echo "New Nginx configuration failed validation; restoring the previous state." >&2
  rollback
  "$NGINX_BIN" -t || true
  exit 1
fi

if ! reload_nginx; then
  echo "Nginx reload failed; restoring the previous state." >&2
  rollback
  "$NGINX_BIN" -t && reload_nginx || true
  exit 1
fi

echo "Host Nginx virtual host installed and reloaded: $SITE_AVAILABLE"
