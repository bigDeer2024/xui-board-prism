#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="${APP_DIR:-$SCRIPT_DIR}"
SERVICE_USER="${SERVICE_USER:-xui-board}"
if [[ $EUID -ne 0 ]]; then echo '请使用 root 运行' >&2; exit 1; fi
rm -f /etc/nginx/sites-enabled/xui-board-secure /etc/nginx/sites-available/xui-board-secure /etc/nginx/.xui-board.htpasswd
systemctl disable --now xui-board-nginx-reload.timer 2>/dev/null || true
rm -f /etc/systemd/system/xui-board-nginx-reload.timer /etc/systemd/system/xui-board-nginx-reload.service
systemctl daemon-reload
nginx -t && systemctl reload nginx || true
LATEST=$(ls -1t "$APP_DIR"/config.json.before-security-* 2>/dev/null | head -n1 || true)
if [[ -n "$LATEST" ]]; then
  cp -a "$LATEST" "$APP_DIR/config.json"
  chown "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/config.json"
  chmod 600 "$APP_DIR/config.json"
  systemctl restart xui-board
  echo "已恢复配置: $LATEST"
else
  echo "没有找到自动备份；未修改 config.json。"
fi
