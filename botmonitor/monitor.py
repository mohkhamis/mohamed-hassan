"""المراقبة المستمرة في الخلفية.

كل check_interval ثانية:
  1. يفحص كل بوت: شغال ولا واقف، الأرباح، والصفقات المفتوحة.
  2. يحفظ آخر صورة للصفقات المفتوحة في state/positions.json
     (علشان لو السيرفر وقع، تعرف كان فيه إيه مفتوح).
  3. يبعت تنبيه Telegram لو بوت وقف أو رجع، أو صفقة مفتوحة من غير ستوب لوس على المنصة.
  4. يعيد تشغيل البوت لو restart مفعّل (بحد أقصى عدد مرات في الساعة).
  5. يكتشف لو السيرفر عمل ريستارت (وقع ورجع) ويبعت تقرير.
  6. يبعت نبضة (heartbeat) لخدمة خارجية علشان لو السيرفر كله وقع، الخدمة تنبهك.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil
import requests

from .actions import restart_command, run_restart
from .alerts import Notifier, esc, make_notifier
from .config import AppConfig, BotConfig
from .metrics import compute_metrics
from .sources import load_positions, load_trades, positions_source
from .status import check_status

log = logging.getLogger("botmonitor")


def collect_bot(bot: BotConfig, tz: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "name": bot.name, "currency": bot.currency, "status": check_status(bot.status),
        "metrics": None, "error": None, "positions": None, "positions_error": None,
    }
    if bot.profit:
        try:
            result["metrics"] = compute_metrics(load_trades(bot.profit), tz)
        except Exception as e:  # noqa: BLE001 - نعرض الخطأ في اللوحة بدل ما السيرفر يقع
            result["error"] = f"مقدرتش أقرا الأرباح: {e}"
    else:
        result["error"] = "مفيش مصدر أرباح متحدد للبوت ده"

    src = positions_source(bot.positions, bot.profit)
    if src:
        try:
            result["positions"] = [p.to_dict() for p in load_positions(src)]
        except Exception as e:  # noqa: BLE001
            result["positions_error"] = f"مقدرتش أقرا الصفقات المفتوحة: {e}"
    return result


def _fmt_time(ts: float | None) -> str:
    if not ts:
        return "غير معروف"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _fmt_duration(seconds: float) -> str:
    m = int(seconds // 60)
    if m < 60:
        return f"{m} دقيقة"
    h, m = divmod(m, 60)
    return f"{h} ساعة و {m} دقيقة" if h < 48 else f"{h // 24} يوم"


def _positions_lines(positions: list[dict[str, Any]] | None, limit: int = 15) -> str:
    if not positions:
        return "مفيش صفقات مفتوحة."
    lines = []
    for p in positions[:limit]:
        shield = "🛡" if p.get("protected") else ("⚠️" if p.get("protected") is False else "❔")
        sl = f" · ستوب {p['stop_loss']:g}" if p.get("stop_loss") else ""
        entry = f" @ {p['entry_price']:g}" if p.get("entry_price") else ""
        amount = f" × {p['amount']:g}" if p.get("amount") else ""
        lines.append(f"{shield} {esc(p['symbol'])}{amount}{entry}{sl}")
    if len(positions) > limit:
        lines.append(f"… و {len(positions) - limit} صفقة كمان")
    return "\n".join(lines)


class Monitor:
    def __init__(self, cfg: AppConfig, notifier: Notifier | None = None, boot_time_fn=psutil.boot_time):
        self.cfg = cfg
        self.notifier = notifier or make_notifier(cfg.telegram_token, cfg.telegram_chat_id)
        self.boot_time_fn = boot_time_fn
        self.state_dir = Path(cfg.state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.state_dir / "monitor_state.json"
        self.positions_file = self.state_dir / "positions.json"
        self.state = self._read_json(self.state_file, {"bots": {}})
        self.snapshot = self._read_json(self.positions_file, {"bots": {}})
        self.latest: dict[str, Any] | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._first_run = True

    # ---------------- حفظ وقراءة ----------------
    @staticmethod
    def _read_json(path: Path, default: dict) -> dict:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write_json(path: Path, data: dict) -> None:
        # نكتب في ملف مؤقت وبعدين نبدّله، علشان لو الكهربا قطعت الملف ميبوظش
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    # ---------------- الدورة الرئيسية ----------------
    def run_once(self) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=8) as pool:
            items = list(pool.map(lambda b: collect_bot(b, self.cfg.timezone), self.cfg.bots))
        now = time.time()

        if self._first_run:
            self._check_reboot(items, now)
            self._first_run = False

        for bot, item in zip(self.cfg.bots, items):
            self._handle_bot(bot, item, now)

        self.state["last_check"] = now
        self.state["boot_time"] = self.boot_time_fn()
        self._write_json(self.state_file, self.state)
        self._write_json(self.positions_file, self.snapshot)
        self._heartbeat()

        items.sort(key=lambda b: (b["metrics"] or {}).get("total_profit", float("-inf")), reverse=True)
        for item in items:
            snap = self.snapshot["bots"].get(item["name"])
            item["positions_saved_at"] = snap.get("saved_at") if snap else None
            if item["positions"] is None and snap:
                # مقدرناش نقرا الصفقات دلوقتي: نعرض آخر صورة محفوظة
                item["positions"] = snap.get("positions")
                item["positions_stale"] = True
        data = {
            "bots": items,
            "timezone": self.cfg.timezone,
            "refresh_seconds": self.cfg.refresh_seconds,
            "generated_at": now,
            "alerts_enabled": bool(self.cfg.telegram_token and self.cfg.telegram_chat_id),
        }
        with self._lock:
            self.latest = data
        return data

    def get_latest(self) -> dict[str, Any]:
        with self._lock:
            latest = self.latest
        return latest if latest is not None else self.run_once()

    def loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 - المراقبة لازم متقفش أبدًا
                log.exception("خطأ في دورة المراقبة")
            self._stop.wait(self.cfg.check_interval)

    def start(self) -> threading.Thread:
        t = threading.Thread(target=self.loop, name="botmonitor-loop", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()

    # ---------------- منطق كل بوت ----------------
    def _handle_bot(self, bot: BotConfig, item: dict[str, Any], now: float) -> None:
        st = self.state["bots"].setdefault(bot.name, {"down_count": 0, "alerted_down": False,
                                                      "restarts": [], "alerted_positions": []})
        running = item["status"]["running"]

        if running:
            if st.get("alerted_down"):
                down_for = now - st.get("down_since", now)
                self.notifier.send(
                    f"✅ <b>{esc(bot.name)}</b> رجع اشتغل\nكان واقف حوالي {_fmt_duration(down_for)}."
                )
            st.update(down_count=0, alerted_down=False)
            st.pop("down_since", None)
        else:
            st["down_count"] = st.get("down_count", 0) + 1
            st.setdefault("down_since", now)
            if st["down_count"] >= self.cfg.down_after_checks:
                if not st.get("alerted_down"):
                    positions = item["positions"]
                    if positions is None:
                        positions = (self.snapshot["bots"].get(bot.name) or {}).get("positions")
                    self.notifier.send(
                        f"🔴 <b>{esc(bot.name)}</b> وقف!\n{esc(item['status']['detail'])}\n\n"
                        f"<b>الصفقات المفتوحة:</b>\n{_positions_lines(positions)}"
                    )
                    st["alerted_down"] = True
                if bot.restart:
                    self._try_restart(bot, st, now)

        positions = item["positions"]
        if positions is not None:
            self.snapshot["bots"][bot.name] = {"saved_at": now, "positions": positions}
            self._alert_unprotected(bot, st, positions)

    def _try_restart(self, bot: BotConfig, st: dict[str, Any], now: float) -> None:
        recent = [t for t in st.get("restarts", []) if now - t < 3600]
        st["restarts"] = recent
        if len(recent) >= self.cfg.max_restarts_per_hour:
            if not st.get("restart_limit_alerted"):
                self.notifier.send(
                    f"⛔️ <b>{esc(bot.name)}</b>: حاولت أشغّله {len(recent)} مرات في آخر ساعة ومنفعش.\n"
                    "وقفت المحاولات لحد ما تشوفه بنفسك."
                )
                st["restart_limit_alerted"] = True
            return
        cmd = restart_command(bot.status, bot.restart_command)
        if not cmd:
            if not st.get("restart_missing_alerted"):
                self.notifier.send(
                    f"⚠️ <b>{esc(bot.name)}</b>: إعادة التشغيل مفعّلة بس مفيش restart_command في الإعدادات."
                )
                st["restart_missing_alerted"] = True
            return
        st["restarts"].append(now)
        st["restart_limit_alerted"] = False
        ok, out = run_restart(cmd, self.state_dir / f"restart-{_safe(bot.name)}.log", timeout=15)
        log.warning("إعادة تشغيل %s: %s %s", bot.name, ok, out)
        self.notifier.send(
            f"🔄 <b>{esc(bot.name)}</b>: {'بعتّ أمر إعادة التشغيل' if ok else 'فشلت إعادة التشغيل'}"
            f" (محاولة {len(st['restarts'])})" + (f"\n<code>{esc(out)}</code>" if out else "")
        )

    def _alert_unprotected(self, bot: BotConfig, st: dict[str, Any], positions: list[dict]) -> None:
        open_keys = {p["key"] for p in positions}
        alerted = [k for k in st.get("alerted_positions", []) if k in open_keys]
        for p in positions:
            if p.get("protected") is False and p["key"] not in alerted:
                self.notifier.send(
                    f"⚠️ <b>{esc(bot.name)}</b>: صفقة مفتوحة <b>من غير ستوب لوس على المنصة</b>\n"
                    f"{_positions_lines([p])}\n\n"
                    "لو السيرفر وقع، الصفقة دي مش محمية. فعّل stoploss_on_exchange في إعدادات البوت."
                )
                alerted.append(p["key"])
        st["alerted_positions"] = alerted

    # ---------------- السيرفر كله ----------------
    def _check_reboot(self, items: list[dict[str, Any]], now: float) -> None:
        prev_boot = self.state.get("boot_time")
        boot = self.boot_time_fn()
        if prev_boot is None or abs(boot - prev_boot) < 5:
            return
        last_check = self.state.get("last_check")
        lines = [
            "🖥 <b>السيرفر عمل ريستارت</b> (وقع ورجع)",
            f"آخر مرة كان شغال: {_fmt_time(last_check)}",
            f"رجع اشتغل: {_fmt_time(boot)}",
        ]
        if last_check:
            lines.append(f"كان واقف حوالي: {_fmt_duration(max(0, boot - last_check))}")
        lines.append("\n<b>حالة البوتات دلوقتي:</b>")
        for item in items:
            lines.append(f"{'🟢' if item['status']['running'] else '🔴'} {esc(item['name'])}")
        configured = {b.name for b in self.cfg.bots}
        for name, snap in self.snapshot.get("bots", {}).items():
            if name in configured and snap.get("positions"):
                lines.append(f"\n<b>صفقات {esc(name)} المفتوحة قبل ما يقع</b> ({_fmt_time(snap.get('saved_at'))}):")
                lines.append(_positions_lines(snap["positions"]))
        self.notifier.send("\n".join(lines))

    def _heartbeat(self) -> None:
        if not self.cfg.heartbeat_url:
            return
        try:
            requests.get(self.cfg.heartbeat_url, timeout=10)
        except requests.RequestException as e:
            log.warning("مقدرتش أبعت heartbeat: %s", e)


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
