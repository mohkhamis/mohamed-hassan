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


@dataclass
class AppConfig:
    bots: list[BotConfig]
    timezone: str = "UTC"
    username: str = "admin"
    password: str | None = None
    refresh_seconds: int = 30
    cache_seconds: int = 15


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
            )
        )
    names = [b.name for b in bots]
    if len(names) != len(set(names)):
        raise ValueError("فيه أكتر من بوت بنفس الاسم في الإعدادات")

    auth = raw.get("auth") or {}
    return AppConfig(
        bots=bots,
        timezone=str(raw.get("timezone", "UTC")),
        username=os.environ.get("BOTMONITOR_USER", auth.get("username", "admin")),
        password=os.environ.get("BOTMONITOR_PASSWORD", auth.get("password")),
        refresh_seconds=int(raw.get("refresh_seconds", 30)),
        cache_seconds=int(raw.get("cache_seconds", 15)),
    )
