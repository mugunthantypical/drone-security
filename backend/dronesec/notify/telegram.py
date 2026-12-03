"""Telegram Bot API notifier (primary channel). Uses httpx, no SDK.

Setup: talk to @BotFather -> /newbot -> token. Send your bot a message, then open
https://api.telegram.org/bot<TOKEN>/getUpdates to read your chat id.
Put both in .env as TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from ..models import STAFF_ROLES, Incident, StaffRole
from .base import Notifier, format_message

log = logging.getLogger("dronesec.telegram")


class TelegramNotifier(Notifier):
    name = "telegram"
    camera_roles: tuple[StaffRole, ...] = ()

    def __init__(self, token: str, chat_id: str, dashboard_url: str | None = None) -> None:
        self.token, self.chat_id, self.dashboard_url = token, chat_id, dashboard_url
        self.base = f"https://api.telegram.org/bot{token}"

    @classmethod
    def from_env(cls) -> TelegramNotifier | None:
        token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
        if not token or not chat:
            log.info("Telegram disabled: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")
            return None
        return cls(token, chat, os.environ.get("DASHBOARD_URL"))

    @classmethod
    def camera_targets_from_env(cls) -> list[TelegramNotifier]:
        token = (os.environ.get("TELEGRAM_CAMERA_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
        if not token:
            return []
        chats: dict[str, list[StaffRole]] = {}
        for role in STAFF_ROLES:
            chat = os.environ.get(f"TELEGRAM_{role.upper()}_CHAT_ID", "").strip()
            if chat:
                chats.setdefault(chat, []).append(role)
        targets = []
        for chat, roles in chats.items():
            target = cls(token, chat)
            target.camera_roles = tuple(roles)
            target.name = "telegram:" + "+".join(roles)
            targets.append(target)
        return targets

    async def send(self, inc: Incident, evidence: Path | None) -> bool:
        import httpx
        text = format_message(inc)
        if self.dashboard_url and not inc.camera_id:
            text += f"\nReview: {self.dashboard_url}/incidents/{inc.id}"
        async with httpx.AsyncClient(timeout=10) as client:
            if not inc.camera_id and evidence and evidence.suffix == ".jpg" and evidence.exists():
                with evidence.open("rb") as photo:
                    r = await client.post(f"{self.base}/sendPhoto", data={"chat_id": self.chat_id, "caption": text[:1024]},
                                          files={"photo": photo})
            else:
                r = await client.post(f"{self.base}/sendMessage", json={"chat_id": self.chat_id, "text": text})
        try:
            reply = r.json()
        except ValueError:
            reply = None
        accepted = r.status_code == 200 and isinstance(reply, dict) and reply.get("ok") is True
        if not accepted:
            log.error("%s delivery not accepted (HTTP %d)", self.name, r.status_code)
        return accepted
