#!/usr/bin/env python3
"""
3x-ui 线路用量排行榜 - Web 服务

设计目标：
- 使用 3x-ui 3.x 官方 /panel/api/* API
- 优先 Bearer API Token，兼容用户名/密码 Cookie 登录
- 后台固定频率采样，避免多个浏览器互相干扰实时速度
- 合并 collector.py 写入的 SQLite 在线时长
- 前端只读取整理后的数据，不接触面板凭据
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("XUI_BOARD_CONFIG", os.path.join(BASE_DIR, "config.json"))
DB_PATH = os.path.join(BASE_DIR, "board.db")
INDEX_PATH = os.path.join(BASE_DIR, "index.html")


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if not cfg.get("panel_url"):
        raise RuntimeError("config.json 缺少 panel_url")
    return cfg


CFG = load_config()
WEB_HOST = str(CFG.get("web_host", "0.0.0.0"))
WEB_PORT = int(CFG.get("web_port", 8088))
POLL_INTERVAL = max(2.0, float(CFG.get("poll_interval_seconds", 5)))
REQUEST_TIMEOUT = max(3.0, float(CFG.get("request_timeout", 10)))
VERIFY_TLS = bool(CFG.get("verify_tls", False))
ACCESS_KEY = str(CFG.get("access_key", "") or "")
SHOW_EMAIL = bool(CFG.get("show_email", False))
HIDDEN_CLIENTS = set(CFG.get("hidden_clients", []) or [])
DISPLAY_NAMES = CFG.get("display_names", {}) or {}
BOARD_TITLE = str(CFG.get("board_title", "线路用量排行榜"))

try:
    TZ = ZoneInfo(str(CFG.get("timezone", "Asia/Shanghai")))
except Exception:
    TZ = ZoneInfo("UTC")


def normalize_board_path(value: str) -> str:
    value = (value or "/").strip()
    if not value.startswith("/"):
        value = "/" + value
    if not value.endswith("/"):
        value += "/"
    while "//" in value:
        value = value.replace("//", "/")
    return value


BOARD_PATH = normalize_board_path(str(CFG.get("board_path", "/")))
API_PATH = (BOARD_PATH + "api/board").replace("//", "/")
BOARD_NO_SLASH = BOARD_PATH[:-1] if BOARD_PATH != "/" else "/"


def safe_int(value, default=0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def now_local() -> datetime:
    return datetime.now(TZ)


class PanelClient:
    """3x-ui API 客户端。优先 Bearer Token，兼容 Cookie + CSRF。"""

    def __init__(self, cfg: dict):
        self.base = str(cfg["panel_url"]).rstrip("/")
        self.api_token = str(cfg.get("api_token", "") or "").strip()
        self.username = str(cfg.get("username", "") or "")
        self.password = str(cfg.get("password", "") or "")
        self.verify_tls = bool(cfg.get("verify_tls", False))
        self.timeout = max(3.0, float(cfg.get("request_timeout", 10)))
        self.session = requests.Session()
        self.session.verify = self.verify_tls
        self.session.headers.update({"User-Agent": "xui-board/2.0"})
        self._auth_lock = threading.Lock()
        self._cookie_ready = False
        self._csrf_token = ""
        if self.api_token:
            self.session.headers.update({"Authorization": f"Bearer {self.api_token}"})

    def _url(self, path: str) -> str:
        return self.base + "/" + path.lstrip("/")

    def _login_cookie(self) -> None:
        if self.api_token:
            return
        if not self.username or not self.password:
            raise RuntimeError("未配置 api_token，也未配置 username/password")
        with self._auth_lock:
            if self._cookie_ready:
                return
            r = self.session.post(
                self._url("/login"),
                data={"username": self.username, "password": self.password},
                timeout=self.timeout,
            )
            r.raise_for_status()
            data = r.json()
            if not data.get("success"):
                raise RuntimeError(f"面板登录失败: {data.get('msg') or 'unknown'}")

            # 新版 3x-ui 对 Cookie 模式的 POST API 使用 CSRF。
            csrf = self.session.get(self._url("/csrf-token"), timeout=self.timeout)
            if csrf.ok:
                try:
                    payload = csrf.json()
                    if payload.get("success"):
                        self._csrf_token = str(payload.get("obj") or "")
                except Exception:
                    self._csrf_token = ""
            self._cookie_ready = True

    def _reset_cookie_auth(self) -> None:
        if self.api_token:
            return
        with self._auth_lock:
            self._cookie_ready = False
            self._csrf_token = ""
            self.session.cookies.clear()

    def request_json(self, method: str, path: str, *, retry_auth: bool = True) -> dict:
        method = method.upper()
        if not self.api_token:
            self._login_cookie()

        headers = {}
        if not self.api_token and method not in {"GET", "HEAD", "OPTIONS"} and self._csrf_token:
            headers["X-CSRF-Token"] = self._csrf_token

        r = self.session.request(method, self._url(path), headers=headers, timeout=self.timeout)
        if r.status_code in (401, 403) and retry_auth and not self.api_token:
            self._reset_cookie_auth()
            return self.request_json(method, path, retry_auth=False)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise RuntimeError(f"API 返回格式异常: {path}")
        if data.get("success") is False:
            raise RuntimeError(data.get("msg") or f"API 调用失败: {path}")
        return data

    def fetch_clients(self) -> list[dict]:
        data = self.request_json("GET", "/panel/api/clients/list")
        obj = data.get("obj") or []
        return obj if isinstance(obj, list) else []

    def fetch_onlines(self) -> set[str]:
        data = self.request_json("POST", "/panel/api/clients/onlines")
        obj = data.get("obj") or []
        return {str(x) for x in obj if x}


def normalize_client(row: dict) -> dict:
    traffic = row.get("traffic") if isinstance(row.get("traffic"), dict) else {}
    email = str(row.get("email") or "").strip()
    up = safe_int(traffic.get("up", row.get("up", 0)))
    down = safe_int(traffic.get("down", row.get("down", 0)))
    quota = safe_int(row.get("totalGB", row.get("total", 0)))
    enabled = bool(row.get("enable", True)) and bool(traffic.get("enable", True))
    comment = str(row.get("comment") or row.get("remark") or "").strip()
    expiry = safe_int(row.get("expiryTime", row.get("expiry", 0)))
    return {
        "email": email,
        "comment": comment,
        "up": max(0, up),
        "down": max(0, down),
        "used": max(0, up + down),
        "quota": max(0, quota),
        "enabled": enabled,
        "expiry": expiry,
    }


class PanelPoller(threading.Thread):
    """后台统一采样，所有浏览器共享同一份速度数据。"""

    def __init__(self, cfg: dict):
        super().__init__(daemon=True, name="panel-poller")
        self.client = PanelClient(cfg)
        self.interval = POLL_INTERVAL
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.cache: dict[str, dict] = {}
        self.online: set[str] = set()
        self.updated_ts = 0.0
        self.last_good_ts = 0.0
        self.last_error = ""
        self._prev: dict[str, tuple[int, int, float]] = {}

    def run(self) -> None:
        while not self.stop_event.is_set():
            started = time.time()
            try:
                raw_clients = self.client.fetch_clients()
                online = self.client.fetch_onlines()
                ts = time.time()
                current: dict[str, dict] = {}

                for raw in raw_clients:
                    if not isinstance(raw, dict):
                        continue
                    info = normalize_client(raw)
                    email = info["email"]
                    if not email:
                        continue
                    prev = self._prev.get(email)
                    up_speed = down_speed = 0.0
                    if prev:
                        prev_up, prev_down, prev_ts = prev
                        dt = ts - prev_ts
                        if dt >= 0.5:
                            up_speed = max(0, info["up"] - prev_up) / dt
                            down_speed = max(0, info["down"] - prev_down) / dt
                    info["up_speed"] = up_speed
                    info["down_speed"] = down_speed
                    info["speed"] = up_speed + down_speed
                    info["online"] = email in online
                    current[email] = info

                self._prev = {
                    email: (info["up"], info["down"], ts)
                    for email, info in current.items()
                }
                with self.lock:
                    self.cache = current
                    self.online = online
                    self.updated_ts = ts
                    self.last_good_ts = ts
                    self.last_error = ""
            except Exception as exc:
                # 对外只暴露 stale 状态，详细错误留在 systemd 日志。
                print(f"[panel-poller] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                with self.lock:
                    self.updated_ts = time.time()
                    self.last_error = f"{type(exc).__name__}: {exc}"

            elapsed = time.time() - started
            self.stop_event.wait(max(0.2, self.interval - elapsed))

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "clients": {k: dict(v) for k, v in self.cache.items()},
                "updated_ts": self.updated_ts,
                "last_good_ts": self.last_good_ts,
                "last_error": self.last_error,
            }


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=3)
    conn.execute("PRAGMA busy_timeout=3000")
    return conn


def read_uptime() -> dict[str, dict]:
    if not os.path.exists(DB_PATH):
        return {}
    conn = connect_db()
    try:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(uptime)").fetchall()}
        if {"total_sec", "month_sec", "today_sec"}.issubset(columns):
            rows = conn.execute(
                "SELECT email,total_sec,month_sec,today_sec,last_seen FROM uptime"
            ).fetchall()
            return {
                r[0]: {
                    "total_sec": safe_int(r[1]),
                    "month_sec": safe_int(r[2]),
                    "today_sec": safe_int(r[3]),
                    "last_seen": r[4],
                }
                for r in rows
            }
        if {"total_min", "month_min", "today_min"}.issubset(columns):
            rows = conn.execute(
                "SELECT email,total_min,month_min,today_min,last_seen FROM uptime"
            ).fetchall()
            return {
                r[0]: {
                    "total_sec": safe_int(r[1]) * 60,
                    "month_sec": safe_int(r[2]) * 60,
                    "today_sec": safe_int(r[3]) * 60,
                    "last_seen": r[4],
                }
                for r in rows
            }
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {}


def display_name(email: str, info: dict) -> str:
    return str(DISPLAY_NAMES.get(email) or info.get("comment") or email)


def client_public_id(email: str) -> str:
    return hashlib.sha256(email.encode("utf-8")).hexdigest()[:12]


def build_board(poller: PanelPoller) -> dict:
    snap = poller.snapshot()
    uptime = read_uptime()
    rows = []

    for email, info in snap["clients"].items():
        if email in HIDDEN_CLIENTS:
            continue
        ut = uptime.get(email, {})
        used = safe_int(info.get("used"))
        quota = safe_int(info.get("quota"))
        remaining = max(0, quota - used) if quota > 0 else 0
        usage_pct = min(100.0, used * 100.0 / quota) if quota > 0 else 0.0

        row = {
            "id": client_public_id(email),
            "name": display_name(email, info),
            "online": bool(info.get("online")),
            "enabled": bool(info.get("enabled")),
            "used": used,
            "up": safe_int(info.get("up")),
            "down": safe_int(info.get("down")),
            "quota": quota,
            "remaining": remaining,
            "usage_pct": round(usage_pct, 2),
            "speed": round(float(info.get("speed", 0.0)), 1),
            "up_speed": round(float(info.get("up_speed", 0.0)), 1),
            "down_speed": round(float(info.get("down_speed", 0.0)), 1),
            "today_sec": safe_int(ut.get("today_sec")),
            "month_sec": safe_int(ut.get("month_sec")),
            "total_sec": safe_int(ut.get("total_sec")),
            "last_seen": ut.get("last_seen"),
            "expiry": safe_int(info.get("expiry")),
        }
        if SHOW_EMAIL:
            row["email"] = email
        rows.append(row)

    last_good = float(snap.get("last_good_ts") or 0)
    age = max(0.0, time.time() - last_good) if last_good else None
    stale = last_good == 0 or (age is not None and age > max(POLL_INTERVAL * 3, 20))

    total_used = sum(r["used"] for r in rows)
    online_count = sum(1 for r in rows if r["online"])
    up_speed = sum(r["up_speed"] for r in rows)
    down_speed = sum(r["down_speed"] for r in rows)

    return {
        "meta": {
            "title": BOARD_TITLE,
            "updated_at": now_local().strftime("%Y-%m-%d %H:%M:%S"),
            "panel_sample_at": datetime.fromtimestamp(last_good, TZ).strftime("%H:%M:%S") if last_good else None,
            "stale": stale,
            "panel_ok": not bool(snap.get("last_error")) and last_good > 0,
            "total_clients": len(rows),
            "online_clients": online_count,
            "total_used": total_used,
            "up_speed": round(up_speed, 1),
            "down_speed": round(down_speed, 1),
            "poll_interval": POLL_INTERVAL,
        },
        "rows": rows,
    }


POLLER = PanelPoller(CFG)


class Handler(BaseHTTPRequestHandler):
    server_version = "xui-board/2.0"

    def log_message(self, fmt, *args):
        # 避免每 5 秒刷新刷爆 journal；错误由后台采样器单独记录。
        return

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'",
        )

    def _send(self, code: int, body, ctype="application/json; charset=utf-8", extra_headers=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self, query: dict[str, list[str]]) -> bool:
        if not ACCESS_KEY:
            return True
        candidate = (query.get("key") or [""])[0]
        return hmac.compare_digest(candidate, ACCESS_KEY)

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/healthz":
            snap = POLLER.snapshot()
            ok = bool(snap.get("last_good_ts"))
            self._send(200 if ok else 503, json.dumps({"ok": ok}))
            return

        if path == BOARD_NO_SLASH and BOARD_PATH != "/":
            suffix = ("?" + parsed.query) if parsed.query else ""
            self._send(302, b"", "text/plain", {"Location": BOARD_PATH + suffix})
            return

        if path not in {BOARD_PATH, API_PATH}:
            self._send(404, json.dumps({"error": "not found"}))
            return

        if not self._authorized(query):
            # 不向扫描器暴露“这里有看板”。
            self._send(404, json.dumps({"error": "not found"}))
            return

        if path == API_PATH:
            try:
                payload = build_board(POLLER)
                self._send(200, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
            except Exception as exc:
                print(f"[api/board] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                self._send(500, json.dumps({"error": "board temporarily unavailable"}))
            return

        try:
            with open(INDEX_PATH, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        except FileNotFoundError:
            self._send(500, "index.html missing", "text/plain; charset=utf-8")


def main() -> None:
    POLLER.start()
    print(f"排行榜服务启动: http://{WEB_HOST}:{WEB_PORT}{BOARD_PATH}", flush=True)
    httpd = ThreadingHTTPServer((WEB_HOST, WEB_PORT), Handler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        POLLER.stop_event.set()
        httpd.server_close()


if __name__ == "__main__":
    main()
