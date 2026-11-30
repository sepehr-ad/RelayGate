#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
SCRIPT="$PROJECT_DIR/scripts/configure-host-nginx.sh"
TEST_ROOT=$(mktemp -d)
trap 'rm -rf "$TEST_ROOT"' EXIT

make_tree() {
  local root=$1
  mkdir -p "$root/nginx/sites-available" "$root/nginx/sites-enabled" "$root/nginx/conf.d" "$root/backups" "$root/bin"
  cat > "$root/bin/nginx" <<'EOF'
#!/bin/sh
exit 0
EOF
  cat > "$root/bin/systemctl" <<'EOF'
#!/bin/sh
exit 1
EOF
  chmod +x "$root/bin/nginx"
  chmod +x "$root/bin/systemctl"
}

run_configurator() {
  local root=$1
  RELAYGATE_NGINX_ROOT="$root/nginx" \
  RELAYGATE_NGINX_BACKUP_ROOT="$root/backups" \
  RELAYGATE_NGINX_BIN="$root/bin/nginx" \
  RELAYGATE_SYSTEMCTL_BIN="$root/bin/systemctl" \
  RELAYGATE_SKIP_NGINX_RELOAD=1 \
    "$SCRIPT" gateway.example.com 127.0.0.1 8443 /srv/relaygate
}

# Successful create and idempotent managed update.
SUCCESS_ROOT="$TEST_ROOT/success"
make_tree "$SUCCESS_ROOT"
run_configurator "$SUCCESS_ROOT" >/dev/null
SITE="$SUCCESS_ROOT/nginx/sites-available/relaygate-gateway-example-com.conf"
LINK="$SUCCESS_ROOT/nginx/sites-enabled/relaygate-gateway-example-com.conf"
[[ -f "$SITE" && -L "$LINK" ]]
grep -Fq "proxy_pass https://127.0.0.1:8443;" "$SITE"
grep -Fq 'access_log off;' "$SITE"
run_configurator "$SUCCESS_ROOT" >/dev/null

# Existing unrelated domain owner must block installation.
CONFLICT_ROOT="$TEST_ROOT/conflict"
make_tree "$CONFLICT_ROOT"
printf '%s\n' 'server {' '    server_name other.example.com   gateway.example.com;' '}' > "$CONFLICT_ROOT/nginx/conf.d/existing.conf"
if run_configurator "$CONFLICT_ROOT" >/dev/null 2>&1; then
  echo "Conflict test unexpectedly succeeded." >&2
  exit 1
fi

# A failed validation must restore the previously managed file and symlink.
ROLLBACK_ROOT="$TEST_ROOT/rollback"
make_tree "$ROLLBACK_ROOT"
ROLLBACK_SITE="$ROLLBACK_ROOT/nginx/sites-available/relaygate-gateway-example-com.conf"
ROLLBACK_LINK="$ROLLBACK_ROOT/nginx/sites-enabled/relaygate-gateway-example-com.conf"
printf '%s\n' '# Managed by RelayGate installer' '# previous configuration' > "$ROLLBACK_SITE"
ln -s "$ROLLBACK_SITE" "$ROLLBACK_LINK"
cat > "$ROLLBACK_ROOT/bin/nginx" <<EOF
#!/bin/sh
count_file='$ROLLBACK_ROOT/nginx-count'
count=0
if [ -f "\$count_file" ]; then count=\$(cat "\$count_file"); fi
count=\$((count + 1))
printf '%s' "\$count" > "\$count_file"
if [ "\$count" -eq 2 ]; then exit 1; fi
exit 0
EOF
chmod +x "$ROLLBACK_ROOT/bin/nginx"
if run_configurator "$ROLLBACK_ROOT" >/dev/null 2>&1; then
  echo "Rollback test unexpectedly succeeded." >&2
  exit 1
fi
grep -Fq '# previous configuration' "$ROLLBACK_SITE"
[[ -L "$ROLLBACK_LINK" ]]

# A failed reload must also restore the previous managed file and symlink.
RELOAD_ROOT="$TEST_ROOT/reload"
make_tree "$RELOAD_ROOT"
RELOAD_SITE="$RELOAD_ROOT/nginx/sites-available/relaygate-gateway-example-com.conf"
RELOAD_LINK="$RELOAD_ROOT/nginx/sites-enabled/relaygate-gateway-example-com.conf"
printf '%s\n' '# Managed by RelayGate installer' '# previous reload configuration' > "$RELOAD_SITE"
ln -s "$RELOAD_SITE" "$RELOAD_LINK"
cat > "$RELOAD_ROOT/bin/nginx" <<'EOF'
#!/bin/sh
if [ "${1:-}" = "-s" ] && [ "${2:-}" = "reload" ]; then exit 1; fi
exit 0
EOF
chmod +x "$RELOAD_ROOT/bin/nginx"
if RELAYGATE_NGINX_ROOT="$RELOAD_ROOT/nginx" \
  RELAYGATE_NGINX_BACKUP_ROOT="$RELOAD_ROOT/backups" \
  RELAYGATE_NGINX_BIN="$RELOAD_ROOT/bin/nginx" \
  RELAYGATE_SYSTEMCTL_BIN="$RELOAD_ROOT/bin/systemctl" \
  "$SCRIPT" gateway.example.com 127.0.0.1 8443 /srv/relaygate >/dev/null 2>&1; then
  echo "Reload rollback test unexpectedly succeeded." >&2
  exit 1
fi
grep -Fq '# previous reload configuration' "$RELOAD_SITE"
[[ -L "$RELOAD_LINK" ]]

echo "Host Nginx integration tests: PASS"
