"""ESP32 DIY drone adapter - Phase 3, deliberately a stub.

Nothing about this kit is assumed (camera, position hold, protocol). Fill in
docs/hardware/esp32.md first, then implement only what the firmware really supports.
Likely shapes, depending on the firmware:
  * ESP-Drone (Espressif) -> CRTP over UDP 2390, cflib-compatible. Attitude/thrust
    setpoints only; relative moves need the Flow deck or equivalent.
  * Custom / MultiWii-style -> MSP over UDP or serial, RC channel overrides.
Without position hold, autonomous relative moves are NOT safe: restrict to
takeoff/hover/land or tethered tests, and keep the Tello as the patrol platform.
"""
from __future__ import annotations

from typing import Any

from ..models import Telemetry
from .base import Capabilities, Command, DroneAdapter, DroneError


class Esp32Drone(DroneAdapter):
    name = "esp32"

    def __init__(self, transport: str = "udp", host: str = "192.168.4.1", port: int = 2390,
                 **_: Any) -> None:
        self.transport, self.host, self.port = transport, host, port

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(video=False, relative_moves=False, position_hold=False,
                            notes=["UNVERIFIED - see docs/hardware/esp32.md"])

    async def connect(self) -> None:
        raise DroneError("ESP32 adapter not implemented yet (Phase 3)")

    async def disconnect(self) -> None:
        return None

    async def telemetry(self) -> Telemetry:
        raise DroneError("not implemented")

    async def takeoff(self) -> None:
        raise DroneError("not implemented")

    async def land(self) -> None:
        raise DroneError("not implemented")

    async def emergency(self) -> None:
        raise DroneError("not implemented")

    async def execute(self, cmd: Command) -> None:
        raise DroneError("relative moves unsupported until position hold is verified")
