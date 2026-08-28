#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="${APP_DIR:-$SCRIPT_DIR}"
SERVICE_USER="${SERVICE_USER:-xui-board}"
PUBLIC_PORT="${PUBLIC_PORT:-8443}"
PUBLIC_HOST="${PUBLIC_HOST:-YOUR_HOST}"
AUTH_USER="${AUTH_USER:-board}"
DB="${XUI_DB:-/etc/x-ui/x-ui.db}"
NGINX_SITE="/etc/nginx/sites-available/xui-board-secure"
NGINX_LINK="/etc/nginx/sites-enabled/xui-board-secure"
HTPASSWD="/etc/nginx/.xui-board.htpasswd"
CREDS="/root/xui-board-secure-access.txt"

if [[ $EUID -ne 0 ]]; then
  echo "Run this script as root." >&2
  exit 1
fi
[[ -f "$APP_DIR/config.json" ]] || { echo "Missing $APP_DIR/config.json" >&2; exit 2; }
[[ -f "$DB" ]] || { echo "Cannot find 3x-ui database: $DB" >&2; exit 2; }

export DEBIAN_FRONTEND=noninteractive
HAD_NGINX=0
command -v nginx >/dev/null 2>&1 && HAD_NGINX=1
apt-get update -y
apt-get install -y nginx apache2-utils openssl python3
if [[ "$HAD_NGINX" -eq 0 ]]; then
  rm -f /etc/nginx/sites-enabled/default
fi

read_setting() {
  local key="$1"
  python3 - "$DB" "$key" <<'PY'
import sqlite3,sys
p,k=sys.argv[1],sys.argv[2]
db=sqlite3.connect(p)
r=db.execute("SELECT value FROM settings WHERE key=?",(k,)).fetchone()
print((r[0] if r else "").strip())
db.close()
PY
}

CERT="$(read_setting webCertFile)"
KEY="$(read_setting webKeyFile)"
if [[ -z "$CERT" || -z "$KEY" || ! -f "$CERT" || ! -f "$KEY" ]]; then
  echo "No reusable 3x-ui TLS certificate was found." >&2
  echo "Configure webCertFile/webKeyFile in 3x-ui first, then retry." >&2
  exit 3
fi

STAMP="$(date +%Y%m%d_%H%M%S)"
cp -a "$APP_DIR/config.json" "$APP_DIR/config.json.before-security-$STAMP"
[[ -f "$NGINX_SITE" ]] && cp -a "$NGINX_SITE" "$NGINX_SITE.before-$STAMP" || true

SECRET_PATH="b-$(openssl rand -hex 16)"
AUTH_PASS="$(openssl rand -base64 24 | tr -d '=+/\n' | cut -c1-24)"

python3 - "$APP_DIR/config.json" <<'PY'
import json,sys
p=sys.argv[1]
with open(p,'r',encoding='utf-8') as f: c=json.load(f)
if not str(c.get('api_token','')).strip():
    raise SystemExit('api_token is empty. Configure and test an API token first.')
c['web_host']='127.0.0.1'
c['web_port']=8088
c['board_path']='/'
c['access_key']=''
c['username']=''
c['password']=''
with open(p,'w',encoding='utf-8') as f:
    json.dump(c,f,ensure_ascii=False,indent=2)
PY

chown "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/config.json"
chmod 600 "$APP_DIR/config.json"
[[ -f "$APP_DIR/board.db" ]] && { chown "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/board.db"; chmod 600 "$APP_DIR/board.db"; }

htpasswd -bcB "$HTPASSWD" "$AUTH_USER" "$AUTH_PASS" >/dev/null
chown root:www-data "$HTPASSWD"
chmod 640 "$HTPASSWD"

cat > "$NGINX_SITE" <<EOF2
limit_req_zone \$binary_remote_addr zone=xui_board_limit:10m rate=2r/s;
server {
    listen ${PUBLIC_PORT} ssl;
    listen [::]:${PUBLIC_PORT} ssl;
    server_name _;
    server_tokens off;

    ssl_certificate     ${CERT};
    ssl_certificate_key ${KEY};
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:XUIBOARDSSL:10m;
    ssl_session_timeout 10m;
    ssl_session_tickets off;

    access_log off;
    error_log /var/log/nginx/xui-board-error.log warn;
    client_max_body_size 64k;

    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options DENY always;
    add_header Referrer-Policy no-referrer always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;

    location = /${SECRET_PATH} {
        auth_basic "Private Board";
        auth_basic_user_file ${HTPASSWD};
        return 302 /${SECRET_PATH}/;
    }
    location ^~ /${SECRET_PATH}/ {
        auth_basic "Private Board";
        auth_basic_user_file ${HTPASSWD};
        limit_req zone=xui_board_limit burst=8 nodelay;
        proxy_http_version 1.1;
        proxy_set_header Host 127.0.0.1;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_connect_timeout 3s;
        proxy_send_timeout 15s;
        proxy_read_timeout 15s;
        proxy_buffering off;
        proxy_pass http://127.0.0.1:8088/;
    }
    location / { return 404; }
}
EOF2

ln -sfn "$NGINX_SITE" "$NGINX_LINK"
nginx -t
systemctl enable --now nginx
systemctl reload nginx
systemctl restart xui-board.service
systemctl restart xui-collector.timer

cat > "$CREDS" <<EOF2
xui-board secure access
Generated: $(date -Is)
URL: https://${PUBLIC_HOST}:${PUBLIC_PORT}/${SECRET_PATH}/
Username: ${AUTH_USER}
Password: ${AUTH_PASS}

Keep this file private. Never commit it to GitHub.
EOF2
chmod 600 "$CREDS"

printf '\nSecurity hardening complete.\n'
printf 'URL: https://%s:%s/%s/\n' "$PUBLIC_HOST" "$PUBLIC_PORT" "$SECRET_PATH"
printf 'Username: %s\n' "$AUTH_USER"
printf 'Password: %s\n' "$AUTH_PASS"
printf 'Credentials file: %s\n' "$CREDS"
printf '\nTip: run with PUBLIC_HOST=dashboard.example.com ./harden-security.sh\n'
