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


# ---------------------------------------------------------------------------
# الصفقات المفتوحة
# ---------------------------------------------------------------------------

@dataclass
class Position:
    symbol: str
    amount: float | None = None
    entry_price: float | None = None
    opened_at: str | None = None
    stop_loss: float | None = None
    # هل فيه أمر ستوب لوس متسجّل على المنصة نفسها؟ None = مش معروف
    protected: bool | None = None
    unrealized_profit: float | None = None
    trade_id: str | None = None

    @property
    def key(self) -> str:
        return f"{self.trade_id or self.symbol}|{self.opened_at or ''}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol, "amount": self.amount, "entry_price": self.entry_price,
            "opened_at": self.opened_at, "stop_loss": self.stop_loss, "protected": self.protected,
            "unrealized_profit": self.unrealized_profit, "trade_id": self.trade_id, "key": self.key,
        }


def _opt_float(v: Any) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _time_str(v: Any) -> str | None:
    if v in (None, ""):
        return None
    try:
        return parse_time(v).isoformat()
    except (ValueError, TypeError):
        return str(v)


def _ft_api_protected(t: dict[str, Any]) -> bool:
    if t.get("stoploss_order_id"):
        return True
    for o in t.get("orders") or []:
        if o.get("ft_order_side") == "stoploss" and o.get("status") in (None, "open", "new"):
            return True
    return bool(t.get("has_open_sl_orders"))


def load_positions_freqtrade_api(cfg: dict[str, Any]) -> list[Position]:
    base = cfg["url"].rstrip("/")
    auth = (cfg.get("username", ""), cfg.get("password", ""))
    resp = requests.get(f"{base}/api/v1/status", auth=auth, timeout=10)
    resp.raise_for_status()
    out = []
    for t in resp.json():
        out.append(Position(
            symbol=str(t.get("pair")),
            amount=_opt_float(t.get("amount")),
            entry_price=_opt_float(t.get("open_rate")),
            opened_at=_time_str(t.get("open_timestamp") or t.get("open_date")),
            stop_loss=_opt_float(t.get("stop_loss_abs")),
            protected=_ft_api_protected(t),
            unrealized_profit=_opt_float(t.get("total_profit_abs", t.get("profit_abs"))),
            trade_id=str(t.get("trade_id")) if t.get("trade_id") is not None else None,
        ))
    return out


def load_positions_freqtrade_db(cfg: dict[str, Any]) -> list[Position]:
    path = Path(cfg["path"])
    if not path.exists():
        raise FileNotFoundError(f"قاعدة البيانات مش موجودة: {path}")
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(trades)")}
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        stop_col = "stop_loss" if "stop_loss" in cols else "NULL"
        sl_order_col = "stoploss_order_id" if "stoploss_order_id" in cols else "NULL"
        rows = con.execute(
            f"SELECT id, pair, amount, open_rate, open_date, {stop_col}, {sl_order_col} "
            "FROM trades WHERE is_open = 1"
        ).fetchall()
        out = []
        for tid, pair, amount, rate, opened, stop, sl_order in rows:
            protected = bool(sl_order)
            if not protected and "orders" in tables:
                protected = con.execute(
                    "SELECT 1 FROM orders WHERE ft_trade_id = ? AND ft_order_side = 'stoploss' "
                    "AND ft_is_open = 1 LIMIT 1", (tid,)
                ).fetchone() is not None
            out.append(Position(
                symbol=str(pair), amount=_opt_float(amount), entry_price=_opt_float(rate),
                opened_at=_time_str(opened), stop_loss=_opt_float(stop),
                protected=protected, trade_id=str(tid),
            ))
        return out
    finally:
        con.close()


def load_positions_json(cfg: dict[str, Any]) -> list[Position]:
    """ملف JSON بيكتبه البوت بتاعك فيه الصفقات المفتوحة دلوقتي.

    [{"symbol": "BTC/USDT", "amount": 0.01, "entry_price": 65000,
      "stop_loss": 63000, "stop_on_exchange": true, "opened_at": "..."}]
    """
    data = json.loads(Path(cfg["path"]).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get(cfg.get("list_key", "positions"), [])
    out = []
    for p in data:
        protected = p.get("stop_on_exchange")
        out.append(Position(
            symbol=str(p.get("symbol") or p.get("pair") or "?"),
            amount=_opt_float(p.get("amount")),
            entry_price=_opt_float(p.get("entry_price")),
            opened_at=_time_str(p.get("opened_at")),
            stop_loss=_opt_float(p.get("stop_loss")),
            protected=None if protected is None else bool(protected),
            unrealized_profit=_opt_float(p.get("unrealized_profit")),
            trade_id=str(p["id"]) if p.get("id") is not None else None,
        ))
    return out


POSITION_LOADERS = {
    "freqtrade_api": load_positions_freqtrade_api,
    "freqtrade_db": load_positions_freqtrade_db,
    "json": load_positions_json,
}


def positions_source(positions_cfg: dict[str, Any], profit_cfg: dict[str, Any]) -> dict[str, Any] | None:
    """مصدر الصفقات المفتوحة: المتحدد صراحة، أو مصدر الأرباح لو Freqtrade."""
    if positions_cfg:
        return positions_cfg
    if profit_cfg.get("type") in ("freqtrade_api", "freqtrade_db"):
        return profit_cfg
    return None


def load_positions(cfg: dict[str, Any]) -> list[Position]:
    kind = cfg.get("type")
    if kind not in POSITION_LOADERS:
        raise ValueError(f"نوع مصدر الصفقات المفتوحة غير معروف: {kind}")
    return POSITION_LOADERS[kind](cfg)
