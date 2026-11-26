import json
import sqlite3
import subprocess
import sys
import time

import pytest

from botmonitor.config import AppConfig, BotConfig
from botmonitor.monitor import Monitor
from botmonitor.sources import load_positions

MARKER = "fake-bot-marker-monitor-4410"


class FakeNotifier:
    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(text)
        return True


@pytest.fixture
def cleanup():
    procs = []
    yield procs
    subprocess.run(["pkill", "-f", MARKER])
    for p in procs:
        p.kill()
        p.wait()


def make(tmp_path, bots, boot=1000.0, **kw):
    cfg = AppConfig(bots=bots, state_dir=str(tmp_path / "state"), **kw)
    n = FakeNotifier()
    return Monitor(cfg, notifier=n, boot_time_fn=lambda: boot), n


def bot_cmd():
    return [sys.executable, "-c", "import time; time.sleep(60)", MARKER]


def write_positions(path, protected):
    path.write_text(json.dumps([
        {"symbol": "BTC/USDT", "amount": 0.01, "entry_price": 65000, "stop_loss": 63000,
         "stop_on_exchange": protected, "opened_at": "2026-11-26T10:00:00Z", "id": 7},
    ]), encoding="utf-8")


def test_down_alert_after_threshold_then_recovery(tmp_path, cleanup):
    pos = tmp_path / "open.json"
    write_positions(pos, True)
    bot = BotConfig("Bot1", {"type": "process", "match": MARKER}, positions={"type": "json", "path": str(pos)})
    mon, n = make(tmp_path, [bot], down_after_checks=2)

    mon.run_once()
    assert n.messages == []          # أول مرة واقف: لسه منبهناش
    mon.run_once()
    assert len(n.messages) == 1 and "وقف" in n.messages[0]
    assert "BTC/USDT" in n.messages[0]  # التنبيه فيه الصفقات المفتوحة
    mon.run_once()
    assert len(n.messages) == 1      # منكررش نفس التنبيه

    cleanup.append(subprocess.Popen(bot_cmd()))
    time.sleep(0.3)
    mon.run_once()
    assert len(n.messages) == 2 and "رجع اشتغل" in n.messages[1]


def test_auto_restart_starts_bot(tmp_path, cleanup):
    cmd = " ".join([sys.executable, "-c", '"import time; time.sleep(60)"', MARKER])
    bot = BotConfig("Bot1", {"type": "process", "match": MARKER}, restart=True, restart_command=cmd)
    mon, n = make(tmp_path, [bot], down_after_checks=1)

    mon.run_once()
    assert any("إعادة التشغيل" in m for m in n.messages)
    time.sleep(0.3)
    data = mon.run_once()
    assert data["bots"][0]["status"]["running"] is True
    assert "رجع اشتغل" in n.messages[-1]


def test_restart_rate_limit(tmp_path):
    bot = BotConfig("Bot1", {"type": "process", "match": "never-runs-xyz"}, restart=True,
                    restart_command=f"{sys.executable} -c 'raise SystemExit(1)'")
    mon, n = make(tmp_path, [bot], down_after_checks=1, max_restarts_per_hour=2)
    for _ in range(5):
        mon.run_once()
    restarts = [m for m in n.messages if "فشلت إعادة التشغيل" in m]
    assert len(restarts) == 2
    assert sum("وقفت المحاولات" in m for m in n.messages) == 1


def test_unprotected_position_alert_once(tmp_path, cleanup):
    cleanup.append(subprocess.Popen(bot_cmd()))
    time.sleep(0.3)
    pos = tmp_path / "open.json"
    write_positions(pos, False)
    bot = BotConfig("Bot1", {"type": "process", "match": MARKER}, positions={"type": "json", "path": str(pos)})
    mon, n = make(tmp_path, [bot])
    mon.run_once()
    mon.run_once()
    assert sum("من غير ستوب لوس" in m for m in n.messages) == 1


def test_positions_snapshot_survives_and_reboot_report(tmp_path):
    pos = tmp_path / "open.json"
    write_positions(pos, True)
    bot = BotConfig("Bot1", {"type": "process", "match": "never-runs-xyz"},
                    positions={"type": "json", "path": str(pos)})
    mon, _ = make(tmp_path, [bot], boot=1000.0)
    mon.run_once()
    saved = json.loads((tmp_path / "state" / "positions.json").read_text(encoding="utf-8"))
    assert saved["bots"]["Bot1"]["positions"][0]["symbol"] == "BTC/USDT"

    # السيرفر وقع: ملف الصفقات اتمسح/مش متاح، والسيرفر عمل ريستارت
    pos.unlink()
    mon2, n2 = make(tmp_path, [bot], boot=5000.0)
    data = mon2.run_once()
    assert "السيرفر عمل ريستارت" in n2.messages[0]
    assert "BTC/USDT" in n2.messages[0]
    # اللوحة بتعرض آخر نسخة محفوظة
    assert data["bots"][0]["positions"][0]["symbol"] == "BTC/USDT"
    assert data["bots"][0]["positions_stale"] is True


def test_no_reboot_alert_on_normal_restart_of_monitor(tmp_path):
    bot = BotConfig("Bot1", {"type": "process", "match": "never-runs-xyz"})
    make(tmp_path, [bot], boot=1000.0)[0].run_once()
    mon2, n2 = make(tmp_path, [bot], boot=1000.0)
    mon2.run_once()
    assert not any("ريستارت" in m for m in n2.messages)


def test_freqtrade_db_positions_with_orders_table(tmp_path):
    db = tmp_path / "tradesv3.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE trades (id INTEGER, pair TEXT, amount FLOAT, open_rate FLOAT, open_date DATETIME, "
                "stop_loss FLOAT, is_open BOOLEAN, close_date DATETIME, close_profit_abs FLOAT)")
    con.execute("CREATE TABLE orders (id INTEGER, ft_trade_id INTEGER, ft_order_side TEXT, ft_is_open BOOLEAN)")
    con.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?)", [
        (1, "BTC/USDT", 0.01, 65000, "2026-11-26 10:00:00", 63000, 1, None, None),
        (2, "ETH/USDT", 0.5, 3000, "2026-11-26 11:00:00", 2900, 1, None, None),
        (3, "SOL/USDT", 2, 150, "2026-11-20 11:00:00", 140, 0, "2026-11-21 11:00:00", 5),
    ])
    con.execute("INSERT INTO orders VALUES (1, 1, 'stoploss', 1)")
    con.commit()
    con.close()
    ps = {p.symbol: p for p in load_positions({"type": "freqtrade_db", "path": str(db)})}
    assert set(ps) == {"BTC/USDT", "ETH/USDT"}
    assert ps["BTC/USDT"].protected is True
    assert ps["ETH/USDT"].protected is False
    assert ps["BTC/USDT"].stop_loss == 63000


def test_freqtrade_api_positions(monkeypatch):
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {"trade_id": 1, "pair": "BTC/USDT", "amount": 0.01, "open_rate": 65000,
                 "open_timestamp": 1795000000000, "stop_loss_abs": 63000, "total_profit_abs": 12.5,
                 "orders": [{"ft_order_side": "stoploss", "status": "open"}]},
                {"trade_id": 2, "pair": "ETH/USDT", "orders": [{"ft_order_side": "buy", "status": "closed"}]},
            ]

    monkeypatch.setattr("botmonitor.sources.requests.get", lambda *a, **k: Resp())
    ps = load_positions({"type": "freqtrade_api", "url": "http://x"})
    assert [p.protected for p in ps] == [True, False]
    assert ps[0].unrealized_profit == 12.5
