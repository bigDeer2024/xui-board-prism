#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_USER="xui-board"

if [[ "${EUID}" -ne 0 ]]; then
  echo "请使用 root 运行 install.sh" >&2
  exit 1
fi

cd "$APP_DIR"

if [[ ! -f config.json ]]; then
  if [[ -f config.example.json ]]; then
    cp config.example.json config.json
    chmod 600 config.json
    echo "已生成 config.json，请先填写 panel_url 与 api_token（推荐）或 username/password，然后重新运行 ./install.sh" >&2
    exit 2
  fi
  echo "缺少 config.json" >&2
  exit 2
fi

python3 -m json.tool config.json >/dev/null || { echo "config.json 不是合法 JSON" >&2; exit 3; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-requests

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi

# 代码目录仅供服务账号与 root 使用。board.db/snapshot.json 由服务账号写入。
chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR"
chmod 750 "$APP_DIR"
chmod 600 "$APP_DIR/config.json"
chmod 750 "$APP_DIR/install.sh"
find "$APP_DIR" -maxdepth 1 -type f \( -name '*.py' -o -name '*.html' -o -name '*.md' -o -name 'config.example.json' \) -exec chmod 640 {} +

cat >/etc/systemd/system/xui-board.service <<EOF
[Unit]
Description=3x-ui Usage Leaderboard Web
After=network-online.target x-ui.service
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $APP_DIR/server.py
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=$APP_DIR
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true

[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/xui-collector.service <<EOF
[Unit]
Description=3x-ui Usage Leaderboard Collector
After=network-online.target x-ui.service
Wants=network-online.target

[Service]
Type=oneshot
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $APP_DIR/collector.py
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=$APP_DIR
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
EOF

cat >/etc/systemd/system/xui-collector.timer <<'EOF'
[Unit]
Description=Run 3x-ui leaderboard collector every minute

[Timer]
OnBootSec=20s
OnUnitActiveSec=60s
AccuracySec=3s
Persistent=true
Unit=xui-collector.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now xui-board.service
systemctl enable --now xui-collector.timer

# 主动跑一次，失败不阻断安装；详细原因可看 journal。
if ! systemctl start xui-collector.service; then
  echo "警告：首次采集失败，请运行 journalctl -u xui-collector -n 50 --no-pager 查看原因" >&2
fi

systemctl restart xui-board.service

PORT="$(python3 - <<'PY'
import json
c=json.load(open('config.json',encoding='utf-8'))
print(int(c.get('web_port',8088)))
PY
)"
PATH_PART="$(python3 - <<'PY'
import json
c=json.load(open('config.json',encoding='utf-8'))
p=str(c.get('board_path','/') or '/')
if not p.startswith('/'): p='/'+p
if not p.endswith('/'): p+='/'
print(p)
PY
)"

echo
echo "安装/升级完成。"
echo "本机检查: curl -s http://127.0.0.1:${PORT}${PATH_PART}api/board"
echo "服务状态: systemctl status xui-board --no-pager"
echo "采集状态: systemctl status xui-collector.timer --no-pager"
echo "安全建议：不要直接将 8088 暴露公网；请使用反向代理或运行 harden-security.sh。"
