"""Telegram Bot API notifier (primary channel). Uses httpx, no SDK.

Setup: talk to @BotFather -> /newbot -> token. Send your bot a message, then open
https://api.telegram.org/bot<TOKEN>/getUpdates to read your chat id.
Put both in .env as TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from ..models import Incident
from .base import Notifier, format_message

log = logging.getLogger("dronesec.telegram")


class TelegramNotifier(Notifier):
    name = "telegram"

    def __init__(self, token: str, chat_id: str, dashboard_url: str | None = None) -> None:
        self.token, self.chat_id, self.dashboard_url = token, chat_id, dashboard_url
        self.base = f"https://api.telegram.org/bot{token}"

    @classmethod
    def from_env(cls, chat_variable: str = "TELEGRAM_CHAT_ID") -> TelegramNotifier | None:
        token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get(chat_variable)
        if not token or not chat:
            log.info("Telegram disabled: token or %s not set", chat_variable)
            return None
        return cls(token, chat, os.environ.get("DASHBOARD_URL"))

    async def send(self, inc: Incident, evidence: Path | None) -> bool:
        text = format_message(inc)
        if self.dashboard_url:
            text += f"\nReview: {self.dashboard_url}/incidents/{inc.id}"
        return await self.send_message(text, evidence)

    async def send_message(self, text: str, evidence: Path | None = None) -> bool:
        import httpx
        async with httpx.AsyncClient(timeout=10) as client:
            if evidence and evidence.suffix == ".jpg" and evidence.exists():
                with evidence.open("rb") as photo:
                    r = await client.post(f"{self.base}/sendPhoto", data={"chat_id": self.chat_id, "caption": text[:1024]},
                                          files={"photo": photo})
            else:
                r = await client.post(f"{self.base}/sendMessage", json={"chat_id": self.chat_id, "text": text})
        if r.status_code != 200:
            log.error("telegram %s: %s", r.status_code, r.text[:200])
        # TODO(phase4): inline keyboard [Confirm][Dismiss] + getUpdates polling so feedback
        # can come straight from the operator's phone.
        return r.status_code == 200
