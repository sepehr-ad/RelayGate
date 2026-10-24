#!/usr/bin/env bash
set -Eeuo pipefail

PRODUCT_NAME="RelayGate"
INSTALL_DIR="/srv/relaygate"
LOG_DIR="/var/log/relaygate"
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CURRENT_STEP="initialization"
OFFLINE=0
DEPLOY_MODE=""
BIND_IP=""
GATEWAY_FQDN=""
TLS_CERT=""
TLS_KEY=""
HTTP_BIND_PORT=""
HTTPS_BIND_PORT=""
MANAGEMENT_BIND_IP=""
MANAGEMENT_HTTPS_PORT=""
MANAGEMENT_ALLOWED_RAW=""
CONFIGURE_HOST_NGINX=1
HOST_NGINX_SITE=""
SECRETS_GROUP="relaygate-secrets"
SECRETS_GID=""

usage() {
  cat <<'EOF'
Usage: sudo ./scripts/install.sh [options]

Options:
  --mode standalone|reverse-proxy
  --bind-ip ADDRESS
  --fqdn HOSTNAME
  --tls-cert PATH
  --tls-key PATH
  --http-port PORT
  --https-port PORT
  --management-bind-ip ADDRESS
  --management-port PORT
  --management-allow IP_OR_CIDR[,IP_OR_CIDR...]
  --no-host-nginx        Do not modify host Nginx in reverse-proxy mode
  --offline              Use already loaded container images
  --help
EOF
}

need_value() {
  [[ -n "${2:-}" ]] || { echo "Option $1 requires a value." >&2; exit 2; }
}

while (( $# )); do
  case "$1" in
    --offline) OFFLINE=1; shift ;;
    --mode) need_value "$1" "${2:-}"; DEPLOY_MODE=$2; shift 2 ;;
    --bind-ip) need_value "$1" "${2:-}"; BIND_IP=$2; shift 2 ;;
    --fqdn) need_value "$1" "${2:-}"; GATEWAY_FQDN=$2; shift 2 ;;
    --tls-cert) need_value "$1" "${2:-}"; TLS_CERT=$2; shift 2 ;;
    --tls-key) need_value "$1" "${2:-}"; TLS_KEY=$2; shift 2 ;;
    --http-port) need_value "$1" "${2:-}"; HTTP_BIND_PORT=$2; shift 2 ;;
    --https-port) need_value "$1" "${2:-}"; HTTPS_BIND_PORT=$2; shift 2 ;;
    --management-bind-ip) need_value "$1" "${2:-}"; MANAGEMENT_BIND_IP=$2; shift 2 ;;
    --management-port) need_value "$1" "${2:-}"; MANAGEMENT_HTTPS_PORT=$2; shift 2 ;;
    --management-allow) need_value "$1" "${2:-}"; MANAGEMENT_ALLOWED_RAW=$2; shift 2 ;;
    --no-host-nginx) CONFIGURE_HOST_NGINX=0; shift ;;
    --help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

if [[ $EUID -ne 0 ]]; then
  echo "Run this installer as root: sudo ./scripts/install.sh" >&2
  exit 1
fi

mkdir -p "$LOG_DIR"
INSTALL_LOG="$LOG_DIR/install-$(date -u +%Y%m%dT%H%M%SZ).log"
touch "$INSTALL_LOG"
chmod 600 "$INSTALL_LOG"
exec > >(tee -a "$INSTALL_LOG") 2>&1

fail() {
  local exit_code=$?
  echo
  echo "INSTALLATION FAILED"
  echo "Step: $CURRENT_STEP"
  echo "Command: ${BASH_COMMAND}"
  echo "Line: ${BASH_LINENO[0]}"
  echo "Log: $INSTALL_LOG"
  if command -v docker >/dev/null 2>&1 && [[ -f "$INSTALL_DIR/compose.yml" ]]; then
    echo
    echo "Container status:"
    docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" ps 2>&1 || true
    echo
    echo "Recent service logs (reported separately so restart loops cannot hide another service):"
    for service_name in postgres backend frontend proxy; do
      echo
      echo "--- $service_name ---"
      docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" logs --tail=60 "$service_name" 2>&1 || true
    done
  fi
  exit "$exit_code"
}
trap fail ERR

step() {
  CURRENT_STEP="$1"
  echo
  echo "[$(date -u +%H:%M:%S)] $CURRENT_STEP"
}

valid_ipv4() {
  local ip=$1
  [[ $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || return 1
  local IFS=.
  read -r a b c d <<< "$ip"
  (( a <= 255 && b <= 255 && c <= 255 && d <= 255 ))
}

valid_port() {
  [[ $1 =~ ^[0-9]+$ ]] && (( $1 >= 1 && $1 <= 65535 ))
}

valid_ipv4_or_cidr() {
  local value=$1 address prefix
  if [[ "$value" == */* ]]; then
    address=${value%/*}
    prefix=${value#*/}
    valid_ipv4 "$address" && [[ "$prefix" =~ ^[0-9]+$ ]] && (( prefix >= 0 && prefix <= 32 ))
  else
    valid_ipv4 "$value"
  fi
}

prompt_nonempty() {
  local prompt=$1 value
  while true; do
    read_setting value "$prompt"
    [[ -n "$value" ]] && { printf '%s' "$value"; return; }
    echo "A value is required." >&2
  done
}

read_setting() {
  local variable=$1 prompt=$2
  if [[ -t 0 && -r /dev/tty ]]; then
    # Bash readline recognizes both Backspace key encodings, independently of
    # the terminal's erase setting. Keep the prompt away from the tee logfile.
    read -e -r -p "$prompt" "$variable" </dev/tty 2>/dev/tty
  else
    read -r -p "$prompt" "$variable"
  fi
}

port_is_busy() {
  ss -lntH "( sport = :$1 )" | grep -q .
}

step "Checking operating system and resources"
source /etc/os-release
if [[ "${ID:-}" != "ubuntu" ]]; then
  echo "This installer supports Ubuntu 22.04 or newer. Other Linux systems can use compose.yml manually." >&2
  exit 1
fi
UBUNTU_MAJOR=${VERSION_ID%%.*}
if (( UBUNTU_MAJOR < 22 )); then
  echo "Ubuntu 22.04 or newer is required." >&2
  exit 1
fi
AVAILABLE_MB=$(df -Pm /srv 2>/dev/null | awk 'NR==2 {print $4}' || df -Pm / | awk 'NR==2 {print $4}')
if (( AVAILABLE_MB < 4096 )); then
  echo "At least 4 GB of free disk space is required." >&2
  exit 1
fi
MEMORY_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if (( MEMORY_MB < 1800 )); then
  echo "Warning: less than 2 GB RAM detected. 4 GB is recommended."
fi

step "Checking host utilities"
MISSING_TOOLS=()
for command_name in curl openssl ip ss; do
  command -v "$command_name" >/dev/null 2>&1 || MISSING_TOOLS+=("$command_name")
done
if (( ${#MISSING_TOOLS[@]} )); then
  if (( OFFLINE )); then
    echo "Missing required host utilities in offline mode: ${MISSING_TOOLS[*]}" >&2
    exit 1
  fi
  apt-get update
  apt-get install -y ca-certificates curl openssl iproute2
fi

step "Collecting deployment, network and TLS settings"
if [[ -z "$DEPLOY_MODE" ]]; then
  read_setting DEPLOY_MODE "Deployment mode [standalone/reverse-proxy] (standalone): "
  DEPLOY_MODE=${DEPLOY_MODE:-standalone}
fi
[[ "$DEPLOY_MODE" == "standalone" || "$DEPLOY_MODE" == "reverse-proxy" ]] || {
  echo "Deployment mode must be standalone or reverse-proxy." >&2
  exit 1
}
if [[ "$DEPLOY_MODE" == "standalone" && $CONFIGURE_HOST_NGINX -eq 0 ]]; then
  echo "--no-host-nginx is only meaningful with --mode reverse-proxy." >&2
  exit 1
fi
if [[ "$DEPLOY_MODE" == "reverse-proxy" && $CONFIGURE_HOST_NGINX -eq 1 ]]; then
  command -v nginx >/dev/null 2>&1 || {
    echo "Host Nginx was not found. Install it first or use --no-host-nginx for an externally managed proxy." >&2
    exit 1
  }
  nginx -t
fi

echo "Addresses detected on this host:"
ip -br -4 address show || true
if [[ -z "$BIND_IP" ]]; then
  if [[ "$DEPLOY_MODE" == "reverse-proxy" ]]; then
    read_setting BIND_IP "Internal bind IPv4 address (127.0.0.1): "
    BIND_IP=${BIND_IP:-127.0.0.1}
  else
    BIND_IP=$(prompt_nonempty "Public/service bind IPv4 address: ")
  fi
fi
valid_ipv4 "$BIND_IP" || { echo "Invalid IPv4 address." >&2; exit 1; }
ip -4 address show | grep -Fq "$BIND_IP/" || { echo "The address $BIND_IP is not assigned to this host." >&2; exit 1; }

if [[ -z "$HTTP_BIND_PORT" ]]; then
  [[ "$DEPLOY_MODE" == "standalone" ]] && HTTP_BIND_PORT=80 || HTTP_BIND_PORT=8080
fi
if [[ -z "$HTTPS_BIND_PORT" ]]; then
  [[ "$DEPLOY_MODE" == "standalone" ]] && HTTPS_BIND_PORT=443 || HTTPS_BIND_PORT=8443
fi
valid_port "$HTTP_BIND_PORT" || { echo "Invalid HTTP port." >&2; exit 1; }
valid_port "$HTTPS_BIND_PORT" || { echo "Invalid HTTPS port." >&2; exit 1; }
[[ "$HTTP_BIND_PORT" != "$HTTPS_BIND_PORT" ]] || { echo "HTTP and HTTPS ports must be different." >&2; exit 1; }

if [[ -z "$MANAGEMENT_BIND_IP" ]]; then
  read_setting MANAGEMENT_BIND_IP "Management bind IPv4 address ($BIND_IP): "
  MANAGEMENT_BIND_IP=${MANAGEMENT_BIND_IP:-$BIND_IP}
fi
valid_ipv4 "$MANAGEMENT_BIND_IP" || { echo "Invalid management IPv4 address." >&2; exit 1; }
ip -4 address show | grep -Fq "$MANAGEMENT_BIND_IP/" || {
  echo "The management address $MANAGEMENT_BIND_IP is not assigned to this host." >&2
  exit 1
}
MANAGEMENT_HTTPS_PORT=${MANAGEMENT_HTTPS_PORT:-9443}
valid_port "$MANAGEMENT_HTTPS_PORT" || { echo "Invalid management HTTPS port." >&2; exit 1; }
[[ "$MANAGEMENT_HTTPS_PORT" != "$HTTP_BIND_PORT" && "$MANAGEMENT_HTTPS_PORT" != "$HTTPS_BIND_PORT" ]] || {
  echo "The management port must be different from the data-plane HTTP and HTTPS ports." >&2
  exit 1
}

if [[ -z "$MANAGEMENT_ALLOWED_RAW" ]]; then
  MANAGEMENT_ALLOWED_RAW=$(prompt_nonempty "Management allowed IPv4/CIDR (comma separated; example 192.168.10.25/32): ")
fi
MANAGEMENT_ALLOWED_NORMALIZED=$(printf '%s' "$MANAGEMENT_ALLOWED_RAW" | tr ',' ' ')
read -r -a MANAGEMENT_ALLOWED <<< "$MANAGEMENT_ALLOWED_NORMALIZED"
(( ${#MANAGEMENT_ALLOWED[@]} > 0 )) || { echo "At least one management IPv4/CIDR is required." >&2; exit 1; }
for allowed_network in "${MANAGEMENT_ALLOWED[@]}"; do
  valid_ipv4_or_cidr "$allowed_network" || {
    echo "Invalid management IPv4/CIDR: $allowed_network" >&2
    exit 1
  }
done

for port in "$HTTP_BIND_PORT" "$HTTPS_BIND_PORT" "$MANAGEMENT_HTTPS_PORT"; do
  if port_is_busy "$port"; then
    echo "TCP/$port is already in use. Choose another port or stop the conflicting listener." >&2
    ss -lntp "( sport = :$port )" || true
    exit 1
  fi
done

[[ -n "$GATEWAY_FQDN" ]] || GATEWAY_FQDN=$(prompt_nonempty "Gateway FQDN (example: gateway.example.com): ")
[[ "$GATEWAY_FQDN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ && "$GATEWAY_FQDN" == *.* ]] || {
  echo "Invalid fully qualified domain name." >&2
  exit 1
}
[[ -n "$TLS_CERT" ]] || read_setting TLS_CERT "TLS certificate path (PEM/full chain): "
[[ -n "$TLS_KEY" ]] || read_setting TLS_KEY "TLS private key path: "
[[ -r "$TLS_CERT" && -r "$TLS_KEY" ]] || { echo "TLS certificate or key is not readable." >&2; exit 1; }
openssl x509 -in "$TLS_CERT" -noout -checkend 86400 >/dev/null || { echo "Certificate is invalid or expires within 24 hours." >&2; exit 1; }
openssl x509 -in "$TLS_CERT" -noout -checkhost "$GATEWAY_FQDN" >/dev/null || { echo "Certificate does not cover $GATEWAY_FQDN." >&2; exit 1; }
openssl pkey -in "$TLS_KEY" -noout >/dev/null || { echo "Private key is invalid." >&2; exit 1; }
CERT_PUB=$(openssl x509 -in "$TLS_CERT" -pubkey -noout | openssl sha256)
KEY_PUB=$(openssl pkey -in "$TLS_KEY" -pubout | openssl sha256)
[[ "$CERT_PUB" == "$KEY_PUB" ]] || { echo "TLS certificate and private key do not match." >&2; exit 1; }

step "Checking Docker prerequisites"
if ! command -v docker >/dev/null 2>&1; then
  if (( OFFLINE )); then
    echo "Docker is missing and cannot be installed in offline mode." >&2
    exit 1
  fi
  curl -fsS --connect-timeout 10 https://download.docker.com/ >/dev/null || {
    echo "Internet/DNS check failed for download.docker.com." >&2
    echo "Check DNS, proxy, route and outbound TCP/443." >&2
    exit 1
  }
  apt-get update
  apt-get install -y ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  ARCH=$(dpkg --print-architecture)
  CODENAME=$(. /etc/os-release && echo "$VERSION_CODENAME")
  echo "deb [arch=$ARCH signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $CODENAME stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
docker info >/dev/null || { echo "Docker daemon is unavailable." >&2; exit 1; }
docker compose version >/dev/null || { echo "Docker Compose v2 plugin is required." >&2; exit 1; }

if (( ! OFFLINE )); then
  step "Checking container and package network access"
  getent ahosts registry-1.docker.io >/dev/null || { echo "DNS cannot resolve registry-1.docker.io." >&2; exit 1; }
  HTTP_CODE=$(curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 10 https://registry-1.docker.io/v2/ || true)
  [[ "$HTTP_CODE" == "200" || "$HTTP_CODE" == "401" ]] || { echo "Docker registry check failed with HTTP $HTTP_CODE." >&2; exit 1; }
  curl -fsS --connect-timeout 10 https://pypi.org/simple/fastapi/ >/dev/null || { echo "Python package registry is unreachable." >&2; exit 1; }
  curl -fsS --connect-timeout 10 https://registry.npmjs.org/react >/dev/null || { echo "npm registry is unreachable." >&2; exit 1; }
fi

step "Installing product files"
mkdir -p "$INSTALL_DIR" "$INSTALL_DIR/secrets" "$INSTALL_DIR/certs" "$INSTALL_DIR/data/postgres" "$INSTALL_DIR/backups"
mkdir -p "$INSTALL_DIR/backend" "$INSTALL_DIR/frontend" "$INSTALL_DIR/nginx" "$INSTALL_DIR/scripts"
cp -a "$SOURCE_DIR/backend/." "$INSTALL_DIR/backend/"
cp -a "$SOURCE_DIR/frontend/." "$INSTALL_DIR/frontend/"
cp -a "$SOURCE_DIR/nginx/." "$INSTALL_DIR/nginx/"
cp -a "$SOURCE_DIR/scripts/." "$INSTALL_DIR/scripts/"
cp "$SOURCE_DIR/compose.yml" "$INSTALL_DIR/compose.yml"
if [[ "$(readlink -m "$TLS_CERT")" != "$(readlink -m "$INSTALL_DIR/certs/tls.crt")" ]]; then
  cp "$TLS_CERT" "$INSTALL_DIR/certs/tls.crt"
fi
if [[ "$(readlink -m "$TLS_KEY")" != "$(readlink -m "$INSTALL_DIR/certs/tls.key")" ]]; then
  cp "$TLS_KEY" "$INSTALL_DIR/certs/tls.key"
fi
chmod 600 "$INSTALL_DIR/certs/tls.key"
cp "$INSTALL_DIR/scripts/gatewayctl" /usr/local/sbin/gatewayctl
chmod 750 /usr/local/sbin/gatewayctl

step "Generating application secrets"
umask 077
[[ -s "$INSTALL_DIR/secrets/database_password" ]] || openssl rand -base64 36 | tr -d '\n' > "$INSTALL_DIR/secrets/database_password"
[[ -s "$INSTALL_DIR/secrets/master_key" ]] || openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n' > "$INSTALL_DIR/secrets/master_key"
[[ -s "$INSTALL_DIR/secrets/session_secret" ]] || openssl rand -hex 48 > "$INSTALL_DIR/secrets/session_secret"
if [[ ! -s "$INSTALL_DIR/secrets/initial_admin_password" ]]; then
  ADMIN_PASSWORD=$(openssl rand -hex 16)
  printf '%s' "$ADMIN_PASSWORD" > "$INSTALL_DIR/secrets/initial_admin_password"
else
  ADMIN_PASSWORD="(unchanged existing password)"
fi
if ! getent group "$SECRETS_GROUP" >/dev/null; then
  groupadd --system "$SECRETS_GROUP"
fi
SECRETS_GID=$(getent group "$SECRETS_GROUP" | cut -d: -f3)
[[ "$SECRETS_GID" =~ ^[0-9]+$ ]] || { echo "Could not resolve the $SECRETS_GROUP group ID." >&2; exit 1; }
chown root:"$SECRETS_GID" "$INSTALL_DIR/secrets"
chown root:"$SECRETS_GID" "$INSTALL_DIR/secrets/"*
chmod 750 "$INSTALL_DIR/secrets"
chmod 640 "$INSTALL_DIR/secrets/"*

{
  echo "# Generated by RelayGate installer."
  echo "allow 127.0.0.1;"
  for allowed_network in "${MANAGEMENT_ALLOWED[@]}"; do
    echo "allow $allowed_network;"
  done
  echo "deny all;"
} > "$INSTALL_DIR/nginx/management_allow.conf"
chmod 644 "$INSTALL_DIR/nginx/management_allow.conf"

if [[ "$DEPLOY_MODE" == "reverse-proxy" ]]; then
  PROXY_PARAMS_FILE=./nginx/proxy_params_trusted.conf
else
  PROXY_PARAMS_FILE=./nginx/proxy_params.conf
fi

cat > "$INSTALL_DIR/.env" <<EOF
APP_VERSION=1.0.10
APP_COMMIT=local
BIND_IP=$BIND_IP
HTTP_BIND_PORT=$HTTP_BIND_PORT
HTTPS_BIND_PORT=$HTTPS_BIND_PORT
MANAGEMENT_BIND_IP=$MANAGEMENT_BIND_IP
MANAGEMENT_HTTPS_PORT=$MANAGEMENT_HTTPS_PORT
DEPLOY_MODE=$DEPLOY_MODE
PROXY_PARAMS_FILE=$PROXY_PARAMS_FILE
GATEWAY_FQDN=$GATEWAY_FQDN
INITIAL_ADMIN_USERNAME=admin
RELAYGATE_SECRETS_GID=$SECRETS_GID
BACKEND_IMAGE=relaygate/backend:1.0.10
FRONTEND_IMAGE=relaygate/frontend:1.0.10
EOF
chmod 600 "$INSTALL_DIR/.env"

if [[ "$DEPLOY_MODE" == "reverse-proxy" && $CONFIGURE_HOST_NGINX -eq 0 ]]; then
  cat > "$INSTALL_DIR/host-nginx-example.conf" <<EOF
# Host Nginx example generated because --no-host-nginx was selected.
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

    location ^~ /v1/routes/ {
        proxy_pass https://$BIND_IP:$HTTPS_BIND_PORT;
        proxy_ssl_server_name on;
        proxy_ssl_name $GATEWAY_FQDN;
        # Safe only because the upstream is bound to this host by default.
        proxy_ssl_verify off;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_connect_timeout 5s;
        proxy_read_timeout 30s;
    }

    location / {
        return 404;
    }
}
EOF
  chmod 600 "$INSTALL_DIR/host-nginx-example.conf"
fi

step "Validating Compose configuration"
docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" config --quiet

step "Preparing container images"
if (( OFFLINE )); then
  for image in relaygate/backend:1.0.10 relaygate/frontend:1.0.10 postgres:16.4-alpine nginx:1.27-alpine; do
    docker image inspect "$image" >/dev/null || { echo "Offline image is missing: $image" >&2; exit 1; }
  done
else
  docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" build --pull
fi

step "Starting database and gateway services"
docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" up -d

step "Waiting for application readiness"
READY=0
for attempt in $(seq 1 36); do
  POSTGRES_HEALTH=$(docker inspect relaygate-postgres --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || true)
  BACKEND_HEALTH=$(docker inspect relaygate-backend --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || true)
  FRONTEND_HEALTH=$(docker inspect relaygate-frontend --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || true)
  PROXY_HEALTH=$(docker inspect relaygate-proxy --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' 2>/dev/null || true)
  if [[ "$POSTGRES_HEALTH" == "healthy" && "$BACKEND_HEALTH" == "healthy" && "$FRONTEND_HEALTH" == "healthy" && "$PROXY_HEALTH" == "healthy" ]]; then
    READY=1
    break
  fi
  sleep 5
done
if (( ! READY )); then
  echo "Gateway did not become ready within 180 seconds." >&2
  exit 1
fi

step "Verifying management and data-plane separation"
DATA_ADMIN_STATUS=$(curl -kso /dev/null -w '%{http_code}' \
  --resolve "$GATEWAY_FQDN:$HTTPS_BIND_PORT:$BIND_IP" \
  "https://$GATEWAY_FQDN:$HTTPS_BIND_PORT/api/auth/login")
[[ "$DATA_ADMIN_STATUS" == "404" ]] || {
  echo "The data plane unexpectedly exposed an administration endpoint (HTTP $DATA_ADMIN_STATUS)." >&2
  exit 1
}
docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" \
  exec -T backend python -c \
  "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3).read()"

if [[ "$DEPLOY_MODE" == "reverse-proxy" && $CONFIGURE_HOST_NGINX -eq 1 ]]; then
  step "Installing and validating the host Nginx virtual host"
  "$INSTALL_DIR/scripts/configure-host-nginx.sh" \
    "$GATEWAY_FQDN" "$BIND_IP" "$HTTPS_BIND_PORT" "$INSTALL_DIR"
  SITE_ID=$(printf '%s' "$GATEWAY_FQDN" | tr -c 'A-Za-z0-9_-' '-')
  HOST_NGINX_SITE="/etc/nginx/sites-available/relaygate-${SITE_ID}.conf"

  step "Checking the public data plane through host Nginx"
  HOST_ADMIN_STATUS=$(curl -kso /dev/null -w '%{http_code}' \
    --resolve "$GATEWAY_FQDN:443:127.0.0.1" \
    "https://$GATEWAY_FQDN/api/auth/login")
  [[ "$HOST_ADMIN_STATUS" == "404" ]] || {
    echo "Host Nginx unexpectedly exposed an administration endpoint (HTTP $HOST_ADMIN_STATUS)." >&2
    echo "Review $HOST_NGINX_SITE and run: gatewayctl diagnose" >&2
    exit 1
  }
fi

step "Installation completed"
if [[ "$DEPLOY_MODE" == "reverse-proxy" ]]; then
  echo "Data-plane API: https://$GATEWAY_FQDN/v1/routes/<route>"
elif [[ "$HTTPS_BIND_PORT" == "443" ]]; then
  echo "Data-plane API: https://$GATEWAY_FQDN/v1/routes/<route>"
else
  echo "Data-plane API: https://$GATEWAY_FQDN:$HTTPS_BIND_PORT/v1/routes/<route>"
fi
echo "Management console: https://$GATEWAY_FQDN:$MANAGEMENT_HTTPS_PORT"
echo "Management listener: $MANAGEMENT_BIND_IP:$MANAGEMENT_HTTPS_PORT"
echo "Management allowlist: ${MANAGEMENT_ALLOWED[*]}"
echo "Administrator: admin"
echo "Initial password: $ADMIN_PASSWORD"
echo "Change the password and enable authenticator OTP after first sign-in."
if [[ "$DEPLOY_MODE" == "reverse-proxy" && $CONFIGURE_HOST_NGINX -eq 1 ]]; then
  echo "Host Nginx site: $HOST_NGINX_SITE"
  echo "Nginx configuration was validated and reloaded automatically."
elif [[ "$DEPLOY_MODE" == "reverse-proxy" ]]; then
  echo "Host Nginx example: $INSTALL_DIR/host-nginx-example.conf"
  echo "Automatic host Nginx configuration was disabled by --no-host-nginx."
fi
echo "Install log: $INSTALL_LOG"
