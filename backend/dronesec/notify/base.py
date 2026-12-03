from __future__ import annotations

import abc
import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path

from ..models import Incident, Severity

log = logging.getLogger("dronesec.notify")


def format_message(inc: Incident) -> str:
    if inc.camera_id:
        observed = datetime.fromtimestamp(inc.created_at).astimezone().isoformat(timespec="seconds")
        return "\n".join(("Possible firearm · supervisor, security, and manager review requested",
                          f"Camera: {inc.checkpoint_id}", f"Time: {observed}",
                          inc.explanation, inc.recommended_action, f"Incident ID: {inc.id}"))
    icon = {"incident": "🚨", "warning": "⚠️"}.get(inc.severity.value, "ℹ️")
    lines = [f"{icon} {inc.severity.value.upper()}: {inc.type.replace('_', ' ')}",
             f"Where: {inc.checkpoint_id} ({inc.zone})",
             f"Risk: {inc.score:.0f}/100",
             f"Why: {inc.explanation}",
             f"Action: {inc.recommended_action}",
             f"ID: {inc.id}"]
    if inc.summary:
        lines.insert(1, inc.summary)
    return "\n".join(lines)


class Notifier(abc.ABC):
    name = "base"

    @abc.abstractmethod
    async def send(self, inc: Incident, evidence: Path | None) -> bool: ...


class ConsoleNotifier(Notifier):
    name = "console"

    async def send(self, inc: Incident, evidence: Path | None) -> bool:
        log.warning("\n%s", format_message(inc))
        return True


class AlarmNotifier(Notifier):
    """Laptop beep for INCIDENT severity. Swap for a GPIO/serial buzzer if you have one."""
    name = "alarm"

    def __init__(self, beeps: int = 3) -> None:
        self.beeps = beeps

    async def send(self, inc: Incident, evidence: Path | None) -> bool:
        if inc.severity is not Severity.INCIDENT:
            return False
        for _ in range(self.beeps):
            sys.stdout.write("\a")
            sys.stdout.flush()
            await asyncio.sleep(0.3)
        return True
