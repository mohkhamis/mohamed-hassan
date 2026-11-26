"""قراءة الصفقات المقفولة لكل بوت من مصادر مختلفة.

الأنواع المدعومة (profit.type في الإعدادات):
  freqtrade_api - Freqtrade REST API (url, username, password)
  freqtrade_db  - قاعدة بيانات Freqtrade SQLite (path)
  csv           - ملف CSV فيه عمود للوقت وعمود للربح
  json          - ملف JSON فيه قائمة صفقات
"""
from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


@dataclass
class Trade:
    close_time: datetime  # دايمًا بتوقيت UTC
    profit: float


def parse_time(value: Any) -> datetime:
    """يقبل timestamp (ثواني أو ملي ثانية) أو نص ISO / 'YYYY-MM-DD HH:MM:SS'."""
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().lstrip("-").replace(".", "", 1).isdigit()):
        ts = float(value)
        if ts > 1e11:  # ملي ثانية
            ts /= 1000
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_freqtrade_api(cfg: dict[str, Any]) -> list[Trade]:
    base = cfg["url"].rstrip("/")
    auth = (cfg.get("username", ""), cfg.get("password", ""))
    trades: list[Trade] = []
    offset, page = 0, 500
    while True:
        resp = requests.get(
            f"{base}/api/v1/trades", params={"limit": page, "offset": offset}, auth=auth, timeout=10
        )
        resp.raise_for_status()
        data = resp.json()
        batch = data.get("trades", [])
        for t in batch:
            if t.get("is_open") or t.get("close_profit_abs", t.get("profit_abs")) is None:
                continue
            when = t.get("close_timestamp") or t.get("close_date")
            if when is None:
                continue
            trades.append(Trade(parse_time(when), float(t.get("close_profit_abs", t.get("profit_abs")))))
        offset += len(batch)
        if len(batch) < page or offset >= data.get("total_trades", offset):
            break
    return trades


def load_freqtrade_db(cfg: dict[str, Any]) -> list[Trade]:
    path = Path(cfg["path"])
    if not path.exists():
        raise FileNotFoundError(f"قاعدة البيانات مش موجودة: {path}")
    # read-only علشان منأثرش على البوت وهو شغال
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute(
            "SELECT close_date, close_profit_abs FROM trades "
            "WHERE is_open = 0 AND close_date IS NOT NULL AND close_profit_abs IS NOT NULL"
        ).fetchall()
    finally:
        con.close()
    return [Trade(parse_time(d), float(p)) for d, p in rows]


def load_csv(cfg: dict[str, Any]) -> list[Trade]:
    time_col = cfg.get("time_column", "time")
    profit_col = cfg.get("profit_column", "profit")
    trades = []
    with open(cfg["path"], newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=cfg.get("delimiter", ",")):
            if not row.get(time_col) or row.get(profit_col) in (None, ""):
                continue
            trades.append(Trade(parse_time(row[time_col]), float(row[profit_col])))
    return trades


def load_json(cfg: dict[str, Any]) -> list[Trade]:
    time_key = cfg.get("time_key", "time")
    profit_key = cfg.get("profit_key", "profit")
    data = json.loads(Path(cfg["path"]).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get(cfg.get("list_key", "trades"), [])
    return [
        Trade(parse_time(t[time_key]), float(t[profit_key]))
        for t in data
        if t.get(time_key) is not None and t.get(profit_key) is not None
    ]


LOADERS = {
    "freqtrade_api": load_freqtrade_api,
    "freqtrade_db": load_freqtrade_db,
    "csv": load_csv,
    "json": load_json,
}


def load_trades(cfg: dict[str, Any]) -> list[Trade]:
    kind = cfg.get("type")
    if kind not in LOADERS:
        raise ValueError(f"نوع مصدر الأرباح غير معروف: {kind}")
    return LOADERS[kind](cfg)
