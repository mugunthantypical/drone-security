"""Simulated drone: dead-reckoned position, battery drain, injectable faults."""
from __future__ import annotations

import math
import time

from ..clock import Clock
from ..models import Telemetry
from .base import Capabilities, Command, DroneAdapter, DroneError


class SimDrone(DroneAdapter):
    name = "sim"

    def __init__(self, clock: Clock, battery: int = 90, drain_per_s: float = 0.15,
                 speed_cm_s: float = 50, rotate_deg_s: float = 90) -> None:
        self.clock = clock
        self._battery = float(battery)
        self.drain_per_s = drain_per_s
        self.speed = speed_cm_s
        self.rot_speed = rotate_deg_s
        self.t = Telemetry(battery=battery)
        self._last = clock.now()
        # fault injection for tests / demo of safety behaviour
        self.fail_link = False
        self.log: list[str] = []

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(video=False, position_hold=True, notes=["simulated"])

    def _tick(self) -> None:
        now = self.clock.now()
        if self.t.flying:
            self._battery = max(0.0, self._battery - (now - self._last) * self.drain_per_s)
        self._last = now
        self.t.battery = int(self._battery)

    async def connect(self) -> None:
        self.t.connected = True
        self.log.append("connect")

    async def disconnect(self) -> None:
        self.t.connected = False

    async def telemetry(self) -> Telemetry:
        if self.fail_link:
            raise DroneError("sim link lost")
        self._tick()
        self.t.ts = time.time()
        return self.t.model_copy()

    async def takeoff(self) -> None:
        self.log.append("takeoff")
        await self.clock.sleep(2)
        self.t.flying, self.t.height_cm = True, 80
        self._tick()

    async def land(self) -> None:
        self.log.append("land")
        await self.clock.sleep(2)
        self._tick()
        self.t.flying, self.t.height_cm = False, 0

    async def emergency(self) -> None:
        self.log.append("emergency")
        self.t.flying, self.t.height_cm = False, 0

    async def execute(self, cmd: Command) -> None:
        self.log.append(str(cmd))
        if cmd.verb in ("cw", "ccw"):
            await self.clock.sleep(cmd.value / self.rot_speed)
            sign = 1 if cmd.verb == "cw" else -1
            self.t.yaw_deg = (self.t.yaw_deg + sign * cmd.value) % 360
        else:
            await self.clock.sleep(cmd.value / self.speed)
            if cmd.verb in ("up", "down"):
                self.t.height_cm += cmd.value if cmd.verb == "up" else -cmd.value
            else:
                heading = math.radians(self.t.yaw_deg + {"forward": 0, "right": 90,
                                                         "back": 180, "left": 270}[cmd.verb])
                self.t.x_cm += cmd.value * math.sin(heading)
                self.t.y_cm += cmd.value * math.cos(heading)
        self._tick()
