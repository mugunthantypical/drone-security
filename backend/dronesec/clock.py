"""Clock abstraction so sim missions can run faster than real time and tests run instantly."""
from __future__ import annotations

import asyncio
import time


class Clock:
    """scale=1 is real time. scale=4 means 1 wall second = 4 mission seconds.
    scale=0 means 'instant' (tests): sleep only advances the virtual clock."""

    def __init__(self, scale: float = 1.0) -> None:
        self.scale = scale
        self._virtual = 0.0
        self._start_wall = time.monotonic()

    def now(self) -> float:
        if self.scale == 0:
            return self._virtual
        return (time.monotonic() - self._start_wall) * self.scale

    async def sleep(self, seconds: float) -> None:
        if self.scale == 0:
            self._virtual += seconds
            await asyncio.sleep(0)
        else:
            await asyncio.sleep(seconds / self.scale)
