from __future__ import annotations

from typing import Any

from ..clock import Clock
from .base import Capabilities, Command, DroneAdapter, DroneError


def make_drone(mode: str, settings: dict[str, Any], clock: Clock) -> DroneAdapter:
    if mode in ("sim", "replay"):
        from .sim import SimDrone
        return SimDrone(clock)
    if mode == "tello":
        from .tello import TelloDrone
        return TelloDrone(**settings["drone"]["tello"])
    if mode == "esp32":
        from .esp32 import Esp32Drone
        return Esp32Drone(**settings["drone"]["esp32"])
    raise ValueError(f"unknown mode {mode!r}")


__all__ = ["Capabilities", "Command", "DroneAdapter", "DroneError", "make_drone"]
