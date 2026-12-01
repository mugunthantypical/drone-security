"""SafetyGuard: hard limits that sit between the agent and the drone.

The agent proposes, the guard disposes. No AI output (detector, risk engine, LLM)
can produce a motor command; only mission files can, and every command passes here.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ..drone.base import Command
from ..models import Telemetry


class SafetyAction(str, Enum):
    OK = "ok"
    RETURN = "return_to_base"
    LAND_NOW = "land_now"
    EMERGENCY = "emergency"


@dataclass
class Verdict:
    action: SafetyAction
    reason: str = ""


class SafetyViolation(Exception):
    pass


class SafetyGuard:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.path_cm = 0
        self.estop = False
        self.mission_started: float | None = None
        self.last_telemetry_wall = time.monotonic()

    # ---- pre-flight -------------------------------------------------------
    def preflight(self, t: Telemetry) -> list[str]:
        problems = []
        if not t.connected:
            problems.append("drone not connected")
        if t.battery < self.cfg["min_battery_takeoff"]:
            problems.append(f"battery {t.battery}% < {self.cfg['min_battery_takeoff']}%")
        if self.estop:
            problems.append("emergency stop is latched; reset it first")
        return problems

    # ---- per-command ------------------------------------------------------
    def check_command(self, cmd: Command, t: Telemetry, returning: bool = False) -> None:
        c = self.cfg
        if self.estop:
            raise SafetyViolation("emergency stop latched")
        if cmd.verb in ("cw", "ccw"):
            if not 1 <= cmd.value <= c["max_rotate_deg"]:
                raise SafetyViolation(f"rotation {cmd.value} outside 1..{c['max_rotate_deg']}")
            return
        if not c["min_move_cm"] <= cmd.value <= c["max_move_cm"]:
            raise SafetyViolation(f"move {cmd.value}cm outside {c['min_move_cm']}..{c['max_move_cm']}")
        if cmd.verb == "up" and t.height_cm + cmd.value > c["max_altitude_cm"]:
            raise SafetyViolation(f"would exceed max altitude {c['max_altitude_cm']}cm")
        if cmd.verb not in ("up", "down") and not returning:  # never block the way home
            if self.path_cm + cmd.value > c["max_path_cm"]:
                raise SafetyViolation(f"mission path budget {c['max_path_cm']}cm exhausted")

    def record(self, cmd: Command) -> None:
        if cmd.verb not in ("cw", "ccw", "up", "down"):
            self.path_cm += cmd.value

    # ---- continuous watchdog ---------------------------------------------
    def telemetry_ok(self) -> None:
        self.last_telemetry_wall = time.monotonic()

    def watchdog(self, t: Telemetry | None, flying: bool) -> Verdict:
        c = self.cfg
        if self.estop:
            return Verdict(SafetyAction.EMERGENCY, "operator emergency stop")
        if time.monotonic() - self.last_telemetry_wall > c["link_timeout_s"]:
            return Verdict(SafetyAction.LAND_NOW, "telemetry link timeout")
        if t is None or not flying:
            return Verdict(SafetyAction.OK)
        if t.battery <= c["battery_land_now"]:
            return Verdict(SafetyAction.LAND_NOW, f"battery critical {t.battery}%")
        if t.battery <= c["battery_return"]:
            return Verdict(SafetyAction.RETURN, f"battery low {t.battery}%")
        if self.mission_started and time.monotonic() - self.mission_started > c["max_mission_s"]:
            return Verdict(SafetyAction.RETURN, "mission time limit")
        return Verdict(SafetyAction.OK)

    def trigger_estop(self) -> None:
        self.estop = True

    def reset(self) -> None:
        self.estop = False
        self.path_cm = 0
        self.mission_started = None
        self.last_telemetry_wall = time.monotonic()
