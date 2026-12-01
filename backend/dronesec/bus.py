"""Tiny in-process pub/sub. The agent publishes, the API WebSocket and the DB subscribe."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from .models import Event

log = logging.getLogger("dronesec.bus")
Handler = Callable[[Event], Awaitable[None] | None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: list[Handler] = []
        self._queues: set[asyncio.Queue[Event]] = set()
        self.history: list[Event] = []  # last N events for late-joining dashboards

    def subscribe(self, handler: Handler) -> None:
        self._handlers.append(handler)

    def queue(self) -> asyncio.Queue[Event]:
        q: asyncio.Queue[Event] = asyncio.Queue(maxsize=500)
        self._queues.add(q)
        return q

    def drop(self, q: asyncio.Queue[Event]) -> None:
        self._queues.discard(q)

    async def publish(self, type_: str, data: dict[str, Any]) -> Event:
        event = Event(type=type_, data=data)
        self.history = (self.history + [event])[-200:]
        for h in self._handlers:
            try:
                r = h(event)
                if asyncio.iscoroutine(r):
                    await r
            except Exception:  # a bad subscriber must never stop the agent
                log.exception("event handler failed")
        for q in list(self._queues):
            if q.full():
                q.get_nowait()
            q.put_nowait(event)
        return event
