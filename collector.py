#!/usr/bin/env python3
"""
3x-ui 线路用量排行榜 - 在线时长采集器

建议由 systemd timer 每 60 秒运行一次。
相比旧版固定“每次 +1 分钟”，本版按两次成功采样的实际时间差累计，
并设置最大补记窗口，避免服务停机后一次性虚增数小时。
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("XUI_BOARD_CONFIG", os.path.join(BASE_DIR, "config.json"))
DB_PATH = os.path.join(BASE_DIR, "board.db")
SNAPSHOT_PATH = os.path.join(BASE_DIR, "snapshot.json")


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if not cfg.get("panel_url"):
        raise RuntimeError("config.json 缺少 panel_url")
    return cfg


def safe_int(value, default=0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


class PanelClient:
    def __init__(self, cfg: dict):
        self.base = str(cfg["panel_url"]).rstrip("/")
        self.api_token = str(cfg.get("api_token", "") or "").strip()
        self.username = str(cfg.get("username", "") or "")
        self.password = str(cfg.get("password", "") or "")
        self.verify_tls = bool(cfg.get("verify_tls", False))
        self.timeout = max(3.0, float(cfg.get("request_timeout", 10)))
        self.session = requests.Session()
        self.session.verify = self.verify_tls
        self.session.headers.update({"User-Agent": "xui-board-collector/2.0"})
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


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS uptime (
            email       TEXT PRIMARY KEY,
            total_sec   INTEGER DEFAULT 0,
            month_sec   INTEGER DEFAULT 0,
            today_sec   INTEGER DEFAULT 0,
            last_month  TEXT,
            last_day    TEXT,
            last_seen   TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )

    # 兼容旧版 board.db：保留旧 total_min/month_min/today_min，并迁移到秒。
    columns = {r[1] for r in conn.execute("PRAGMA table_info(uptime)").fetchall()}
    for col in ("total_sec", "month_sec", "today_sec"):
        if col not in columns:
            conn.execute(f"ALTER TABLE uptime ADD COLUMN {col} INTEGER DEFAULT 0")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(uptime)").fetchall()}
    if {"total_min", "month_min", "today_min"}.issubset(columns):
        conn.execute(
            """
            UPDATE uptime SET
              total_sec = CASE WHEN COALESCE(total_sec,0)=0 THEN COALESCE(total_min,0)*60 ELSE total_sec END,
              month_sec = CASE WHEN COALESCE(month_sec,0)=0 THEN COALESCE(month_min,0)*60 ELSE month_sec END,
              today_sec = CASE WHEN COALESCE(today_sec,0)=0 THEN COALESCE(today_min,0)*60 ELSE today_sec END
            """
        )
    conn.commit()


def meta_get(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def parse_client(row: dict) -> dict:
    traffic = row.get("traffic") if isinstance(row.get("traffic"), dict) else {}
    email = str(row.get("email") or "").strip()
    up = safe_int(traffic.get("up", row.get("up", 0)))
    down = safe_int(traffic.get("down", row.get("down", 0)))
    return {
        "email": email,
        "comment": str(row.get("comment") or row.get("remark") or "").strip(),
        "up": max(0, up),
        "down": max(0, down),
        "total": max(0, safe_int(row.get("totalGB", row.get("total", 0)))),
        "expiry": safe_int(row.get("expiryTime", row.get("expiry", 0))),
        "enable": bool(row.get("enable", True)) and bool(traffic.get("enable", True)),
    }


def update_uptime(
    conn: sqlite3.Connection,
    all_emails: list[str],
    online_emails: set[str],
    now: datetime,
    credit_seconds: int,
) -> None:
    today = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")
    ts = now.isoformat(timespec="seconds")

    for email in all_emails:
        row = conn.execute(
            "SELECT total_sec,month_sec,today_sec,last_month,last_day,last_seen FROM uptime WHERE email=?",
            (email,),
        ).fetchone()
        if row is None:
            total_sec = month_sec = today_sec = 0
            last_month = month
            last_day = today
            last_seen = None
            conn.execute(
                "INSERT INTO uptime(email,total_sec,month_sec,today_sec,last_month,last_day,last_seen) VALUES(?,?,?,?,?,?,?)",
                (email, 0, 0, 0, month, today, None),
            )
        else:
            total_sec, month_sec, today_sec, last_month, last_day, last_seen = row
            total_sec = safe_int(total_sec)
            month_sec = safe_int(month_sec)
            today_sec = safe_int(today_sec)

        if last_month != month:
            month_sec = 0
        if last_day != today:
            today_sec = 0

        if email in online_emails and credit_seconds > 0:
            total_sec += credit_seconds
            month_sec += credit_seconds
            today_sec += credit_seconds
            last_seen = ts
        elif email in online_emails:
            last_seen = ts

        conn.execute(
            """
            UPDATE uptime
               SET total_sec=?,month_sec=?,today_sec=?,last_month=?,last_day=?,last_seen=?
             WHERE email=?
            """,
            (total_sec, month_sec, today_sec, month, today, last_seen, email),
        )


def main() -> int:
    cfg = load_config()
    try:
        tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
    except Exception:
        tz = ZoneInfo("UTC")
    max_credit = max(60, safe_int(cfg.get("collector_max_credit_seconds", 90), 90))

    client = PanelClient(cfg)
    try:
        raw_clients = client.fetch_clients()
        online = client.fetch_onlines()
    except Exception as exc:
        print(f"[{datetime.now(tz).isoformat(timespec='seconds')}] 采集失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    clients = {}
    for row in raw_clients:
        if not isinstance(row, dict):
            continue
        info = parse_client(row)
        if info["email"]:
            clients[info["email"]] = info

    now = datetime.now(tz)
    now_ts = time.time()
    conn = connect_db()
    try:
        init_db(conn)
        prev_text = meta_get(conn, "last_success_ts", "")
        try:
            prev_ts = float(prev_text) if prev_text else 0.0
        except ValueError:
            prev_ts = 0.0

        elapsed = max(0.0, now_ts - prev_ts) if prev_ts else 0.0
        credit_seconds = int(min(elapsed, max_credit)) if elapsed > 0 else 0

        update_uptime(conn, list(clients.keys()), online, now, credit_seconds)
        meta_set(conn, "last_success_ts", f"{now_ts:.3f}")
        meta_set(conn, "last_success_local", now.isoformat(timespec="seconds"))
        conn.commit()

        snapshot_clients = []
        for email, info in clients.items():
            row = conn.execute(
                "SELECT total_sec,month_sec,today_sec,last_seen FROM uptime WHERE email=?",
                (email,),
            ).fetchone() or (0, 0, 0, None)
            snapshot_clients.append(
                {
                    **info,
                    "online": email in online,
                    "total_sec": safe_int(row[0]),
                    "month_sec": safe_int(row[1]),
                    "today_sec": safe_int(row[2]),
                    "last_seen": row[3],
                }
            )

        tmp = SNAPSHOT_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "updated_at": now.isoformat(timespec="seconds"),
                    "credit_seconds": credit_seconds,
                    "clients": snapshot_clients,
                },
                f,
                ensure_ascii=False,
                separators=(",", ":"),
            )
        os.replace(tmp, SNAPSHOT_PATH)
    finally:
        conn.close()

    print(
        f"[{now.isoformat(timespec='seconds')}] 采集成功: {len(clients)} 个客户端, "
        f"{len(online)} 个在线, 本次计时 {credit_seconds}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
