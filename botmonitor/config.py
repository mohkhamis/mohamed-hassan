"""قراءة ملف الإعدادات config.yaml."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class BotConfig:
    name: str
    status: dict[str, Any] = field(default_factory=dict)
    profit: dict[str, Any] = field(default_factory=dict)
    currency: str = "USDT"
    # مصدر الصفقات المفتوحة. لو مش متحدد وبوت Freqtrade، بنستخدم نفس مصدر الأرباح
    positions: dict[str, Any] = field(default_factory=dict)
    # يحاول يشغّل البوت تاني لوحده لو وقف
    restart: bool = False
    restart_command: str | None = None


@dataclass
class AppConfig:
    bots: list[BotConfig]
    timezone: str = "UTC"
    username: str = "admin"
    password: str | None = None
    refresh_seconds: int = 30
    check_interval: int = 60
    state_dir: str = "state"
    telegram_token: str | None = None
    telegram_chat_id: str | None = None
    down_after_checks: int = 2
    max_restarts_per_hour: int = 3
    heartbeat_url: str | None = None


def load_config(path: str | os.PathLike | None = None) -> AppConfig:
    path = Path(path or os.environ.get("BOTMONITOR_CONFIG", "config.yaml"))
    if not path.exists():
        raise FileNotFoundError(
            f"ملف الإعدادات مش موجود: {path}. انسخ config.example.yaml إلى config.yaml وعدّله."
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    bots = []
    for i, b in enumerate(raw.get("bots") or []):
        if not b.get("name"):
            raise ValueError(f"البوت رقم {i + 1} في الإعدادات ملوش name")
        bots.append(
            BotConfig(
                name=str(b["name"]),
                status=b.get("status") or {},
                profit=b.get("profit") or {},
                currency=str(b.get("currency", "USDT")),
                positions=b.get("positions") or {},
                restart=bool(b.get("restart", False)),
                restart_command=b.get("restart_command"),
            )
        )
    names = [b.name for b in bots]
    if len(names) != len(set(names)):
        raise ValueError("فيه أكتر من بوت بنفس الاسم في الإعدادات")

    auth = raw.get("auth") or {}
    alerts = raw.get("alerts") or {}
    telegram = alerts.get("telegram") or {}
    return AppConfig(
        bots=bots,
        timezone=str(raw.get("timezone", "UTC")),
        username=os.environ.get("BOTMONITOR_USER", auth.get("username", "admin")),
        password=os.environ.get("BOTMONITOR_PASSWORD", auth.get("password")),
        refresh_seconds=int(raw.get("refresh_seconds", 30)),
        check_interval=max(10, int(raw.get("check_interval", 60))),
        state_dir=str(raw.get("state_dir", "state")),
        telegram_token=os.environ.get("BOTMONITOR_TELEGRAM_TOKEN", telegram.get("bot_token")),
        telegram_chat_id=str(telegram["chat_id"]) if telegram.get("chat_id") is not None else None,
        down_after_checks=max(1, int(alerts.get("down_after_checks", 2))),
        max_restarts_per_hour=int(alerts.get("max_restarts_per_hour", 3)),
        heartbeat_url=raw.get("heartbeat_url"),
    )
