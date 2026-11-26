import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from fastapi.testclient import TestClient

from botmonitor.app import create_app
from botmonitor.config import AppConfig, BotConfig, load_config
from botmonitor.metrics import compute_metrics
from botmonitor.sources import Trade, load_trades, parse_time
from botmonitor.status import check_status

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
MARKER = "fake-bot-marker-7731"


@pytest.fixture
def fake_bot():
    """عملية حقيقية شغالة تمثل بوت."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", MARKER])
    yield MARKER
    proc.kill()
    proc.wait()


def test_parse_time_formats():
    expected = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)
    assert parse_time("2026-11-26 10:00:00") == expected
    assert parse_time("2026-11-26T10:00:00Z") == expected
    assert parse_time(expected.timestamp()) == expected
    assert parse_time(int(expected.timestamp() * 1000)) == expected
    assert parse_time(str(int(expected.timestamp()))) == expected


def test_metrics_periods_and_win_rate():
    trades = [
        Trade(datetime(2026, 11, 26, 9, tzinfo=timezone.utc), 10.0),   # النهارده
        Trade(datetime(2026, 11, 25, 9, tzinfo=timezone.utc), -4.0),   # امبارح
        Trade(datetime(2026, 11, 10, 9, tzinfo=timezone.utc), 6.0),    # من 16 يوم
        Trade(datetime(2026, 9, 1, 9, tzinfo=timezone.utc), 100.0),    # قديمة
    ]
    m = compute_metrics(trades, "UTC", now=NOW)
    assert m["total_profit"] == 112.0
    assert m["today_profit"] == 10.0
    assert m["week_profit"] == 6.0
    assert m["month_profit"] == 12.0
    assert m["trade_count"] == 4
    assert m["win_rate"] == 75.0
    assert len(m["daily"]) == 30
    assert m["daily"][-1] == {"date": "2026-11-26", "profit": 10.0}


def test_metrics_timezone_shifts_today():
    # 23:30 UTC يوم 25 = 01:30 يوم 26 بتوقيت القاهرة
    trades = [Trade(datetime(2026, 11, 25, 23, 30, tzinfo=timezone.utc), 5.0)]
    assert compute_metrics(trades, "UTC", now=NOW)["today_profit"] == 0
    assert compute_metrics(trades, "Africa/Cairo", now=NOW)["today_profit"] == 5.0


def test_metrics_empty():
    m = compute_metrics([], now=NOW)
    assert m["total_profit"] == 0 and m["win_rate"] is None and m["last_trade"] is None


def test_csv_source(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("closed_at,pnl\n2026-11-26 10:00:00,3.5\n2026-11-25 10:00:00,-1\n,\n", encoding="utf-8")
    trades = load_trades({"type": "csv", "path": str(p), "time_column": "closed_at", "profit_column": "pnl"})
    assert [t.profit for t in trades] == [3.5, -1.0]


def test_json_source(tmp_path):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"trades": [{"time": "2026-11-26T10:00:00", "profit": 2}]}), encoding="utf-8")
    trades = load_trades({"type": "json", "path": str(p)})
    assert trades[0].profit == 2.0


def test_freqtrade_db_source(tmp_path):
    db = tmp_path / "tradesv3.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE trades (id INTEGER, is_open BOOLEAN, close_date DATETIME, close_profit_abs FLOAT)")
    con.executemany(
        "INSERT INTO trades VALUES (?,?,?,?)",
        [(1, 0, "2026-11-26 10:00:00.123456", 7.5), (2, 1, None, None), (3, 0, "2026-11-20 08:00:00", -2.5)],
    )
    con.commit()
    con.close()
    trades = load_trades({"type": "freqtrade_db", "path": str(db)})
    assert sorted(t.profit for t in trades) == [-2.5, 7.5]


def test_freqtrade_api_source(monkeypatch):
    calls = []

    class Resp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    def fake_get(url, params, auth, timeout):
        calls.append(params["offset"])
        return Resp({
            "total_trades": 2,
            "trades": [
                {"is_open": False, "close_timestamp": 1795000000000, "close_profit_abs": 4.0},
                {"is_open": True, "close_timestamp": None, "close_profit_abs": None},
            ],
        })

    monkeypatch.setattr("botmonitor.sources.requests.get", fake_get)
    trades = load_trades({"type": "freqtrade_api", "url": "http://x", "username": "u", "password": "p"})
    assert [t.profit for t in trades] == [4.0]
    assert calls == [0]


def test_process_status_detects_running_and_missing(fake_bot):
    assert check_status({"type": "process", "match": fake_bot})["running"] is True
    assert check_status({"type": "process", "match": "no-such-bot-xyz-123"})["running"] is False


def test_process_status_ignores_shell_commands_and_self():
    # shell أمره فيه النص بس مش هو البوت
    proc = subprocess.Popen(["sh", "-c", "sleep 60 # shell-only-marker-5521"])
    try:
        assert check_status({"type": "process", "match": "shell-only-marker-5521"})["running"] is False
    finally:
        proc.kill()
        proc.wait()
    # pytest نفسه (البرنامج اللي بيفحص) ميتحسبش
    assert check_status({"type": "process", "match": "pytest"})["running"] is False


def test_status_bad_config_does_not_crash():
    assert check_status({"type": "systemd"})["running"] is False
    assert check_status({"type": "weird"})["running"] is False
    assert check_status({})["running"] is False


def _app(tmp_path, fake_bot="pytest", password=None):
    good = tmp_path / "good.csv"
    good.write_text("time,profit\n2026-11-26 10:00:00,50\n", encoding="utf-8")
    bad = tmp_path / "bad.csv"
    bad.write_text("time,profit\n2026-11-26 10:00:00,-5\n", encoding="utf-8")
    cfg = AppConfig(
        bots=[
            BotConfig("Loser", {"type": "process", "match": "no-such-bot-xyz"}, {"type": "csv", "path": str(bad)}),
            BotConfig("Winner", {"type": "process", "match": fake_bot}, {"type": "csv", "path": str(good)}),
            BotConfig("Broken", {}, {"type": "csv", "path": str(tmp_path / "missing.csv")}),
        ],
        password=password,
        state_dir=str(tmp_path / "state"),
    )
    return TestClient(create_app(cfg, background=False))


def test_api_sorts_by_profit_and_reports_errors(tmp_path, fake_bot):
    data = _app(tmp_path, fake_bot).get("/api/bots").json()
    names = [b["name"] for b in data["bots"]]
    assert names == ["Winner", "Loser", "Broken"]
    assert data["bots"][0]["status"]["running"] is True
    assert data["bots"][1]["status"]["running"] is False
    assert data["bots"][2]["error"].startswith("مقدرتش أقرا الأرباح")


def test_dashboard_requires_password(tmp_path):
    client = _app(tmp_path, password="s3cret")
    assert client.get("/").status_code == 401
    assert client.get("/api/bots").status_code == 401
    assert client.get("/api/bots", auth=("admin", "wrong")).status_code == 401
    ok = client.get("/", auth=("admin", "s3cret"))
    assert ok.status_code == 200 and "مراقب البوتات" in ok.text
    # فحص الصحة مفتوح من غير باسورد علشان خدمات المراقبة الخارجية، ومن غير تفاصيل
    health = client.get("/api/health").json()
    assert health == {"ok": True, "bots_running": 0, "bots_total": 3}


def test_example_config_loads():
    cfg = load_config("config.example.yaml")
    assert len(cfg.bots) == 4
    assert cfg.timezone == "Africa/Cairo"
