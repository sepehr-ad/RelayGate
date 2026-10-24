#!/usr/bin/env bash
set -u

INSTALL_DIR="/srv/relaygate"
if [[ -r "$INSTALL_DIR/.env" ]]; then
  # shellcheck disable=SC1091
  source "$INSTALL_DIR/.env"
fi
echo "RelayGate diagnostic report - $(date -u +%FT%TZ)"
echo
echo "Host"
uname -a
df -h "$INSTALL_DIR" 2>/dev/null || true
free -h 2>/dev/null || true
echo
echo "Network listeners"
ss -lntp 2>/dev/null | awk -v http="${HTTP_BIND_PORT:-80}" -v https="${HTTPS_BIND_PORT:-443}" -v management="${MANAGEMENT_HTTPS_PORT:-9443}" 'NR == 1 || $4 ~ ":" http "$" || $4 ~ ":" https "$" || $4 ~ ":" management "$"' || true
if [[ "${DEPLOY_MODE:-}" == "reverse-proxy" ]]; then
  echo
  echo "Host Nginx"
  if command -v nginx >/dev/null 2>&1; then
    nginx -t 2>&1 || true
    SITE_ID=$(printf '%s' "${GATEWAY_FQDN:-unknown}" | tr -c 'A-Za-z0-9_-' '-')
    SITE_PATH="/etc/nginx/sites-enabled/relaygate-${SITE_ID}.conf"
    if [[ -L "$SITE_PATH" ]]; then
      echo "RelayGate site enabled: $SITE_PATH -> $(readlink "$SITE_PATH")"
    else
      echo "RelayGate host Nginx site is not enabled at: $SITE_PATH"
    fi
  else
    echo "Host Nginx is unavailable"
  fi
fi
echo
echo "Docker"
docker version --format 'Engine {{.Server.Version}}' 2>/dev/null || echo "Docker unavailable"
docker compose version 2>/dev/null || true
echo
echo "Service status"
docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" ps 2>/dev/null || true
echo
echo "Container health"
for name in relaygate-postgres relaygate-backend relaygate-frontend relaygate-proxy; do
  docker inspect "$name" --format '{{.Name}} status={{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{else}}n/a{{end}}' 2>/dev/null || echo "$name missing"
done
echo
echo "Internal application readiness"
docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" \
  exec -T backend python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3).read().decode())" \
  2>/dev/null || echo "Gateway readiness check failed"
echo
echo "Data-plane isolation"
if [[ -n "${GATEWAY_FQDN:-}" && -n "${BIND_IP:-}" && -n "${HTTPS_BIND_PORT:-}" ]]; then
  DATA_ADMIN_STATUS=$(curl -kso /dev/null -w '%{http_code}' --connect-timeout 5 \
    --resolve "$GATEWAY_FQDN:$HTTPS_BIND_PORT:$BIND_IP" \
    "https://$GATEWAY_FQDN:$HTTPS_BIND_PORT/api/auth/login" || true)
  echo "Admin path on data plane: HTTP ${DATA_ADMIN_STATUS:-connection-failed} (expected 404)"
fi
echo
echo "Provider connectivity"
echo "Each configured provider is validated when its route runs; no provider-specific endpoint is contacted by diagnostics."
echo
echo "Recent logs by service (secrets and request bodies are not logged by the application)"
for service_name in postgres backend frontend proxy; do
  echo
  echo "--- $service_name ---"
  docker compose --project-directory "$INSTALL_DIR" -f "$INSTALL_DIR/compose.yml" logs --tail=80 "$service_name" 2>/dev/null || true
done
