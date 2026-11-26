"""إرسال التنبيهات على Telegram."""
from __future__ import annotations

import html
import logging

import requests

log = logging.getLogger("botmonitor")


class Notifier:
    def send(self, text: str) -> bool:  # pragma: no cover - interface
        raise NotImplementedError


class NullNotifier(Notifier):
    """لما Telegram مش متظبط: نكتب التنبيه في الـ log بس."""

    def send(self, text: str) -> bool:
        log.warning("تنبيه (Telegram مش متظبط): %s", text)
        return False


class TelegramNotifier(Notifier):
    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = chat_id

    def send(self, text: str) -> bool:
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={"chat_id": self.chat_id, "text": text, "parse_mode": "HTML",
                      "disable_web_page_preview": True},
                timeout=10,
            )
            if resp.status_code != 200:
                log.error("Telegram رفض الرسالة: %s %s", resp.status_code, resp.text[:200])
                return False
            return True
        except requests.RequestException as e:
            log.error("مقدرتش أبعت على Telegram: %s", e)
            return False


def make_notifier(token: str | None, chat_id: str | None) -> Notifier:
    if token and chat_id:
        return TelegramNotifier(token, chat_id)
    return NullNotifier()


def esc(value: object) -> str:
    return html.escape(str(value), quote=False)
