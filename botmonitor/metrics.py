"""حساب الأرقام: إجمالي الربح، النهارده، آخر 7 و 30 يوم، نسبة الصفقات الكسبانة، والرسم اليومي."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .sources import Trade


def compute_metrics(trades: list[Trade], tz: str = "UTC", now: datetime | None = None, days: int = 30) -> dict:
    zone = ZoneInfo(tz)
    now = (now or datetime.now(timezone.utc)).astimezone(zone)
    today = now.date()

    daily: dict = defaultdict(float)
    total = wins = 0.0
    last_close = None
    for t in trades:
        local_day = t.close_time.astimezone(zone).date()
        daily[local_day] += t.profit
        total += t.profit
        if t.profit > 0:
            wins += 1
        if last_close is None or t.close_time > last_close:
            last_close = t.close_time

    def since(n_days: int) -> float:
        start = today - timedelta(days=n_days - 1)
        return sum(v for d, v in daily.items() if start <= d <= today)

    series = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        series.append({"date": d.isoformat(), "profit": round(daily.get(d, 0.0), 8)})

    count = len(trades)
    return {
        "total_profit": round(total, 8),
        "today_profit": round(since(1), 8),
        "week_profit": round(since(7), 8),
        "month_profit": round(since(30), 8),
        "trade_count": count,
        "win_rate": round(wins / count * 100, 1) if count else None,
        "last_trade": last_close.isoformat() if last_close else None,
        "daily": series,
    }
