"""Common drone interface. Mission and security logic only ever see this class.

Commands are small, relative, Tello-style strings ("forward 60", "cw 90") so that
missions stay hardware-agnostic and every command can be checked by SafetyGuard
before it reaches a motor.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any

from ..models import Telemetry

MOVES = {"forward", "back", "left", "right", "up", "down"}
ROTATES = {"cw", "ccw"}
INVERSE = {"forward": "back", "back": "forward", "left": "right", "right": "left",
           "up": "down", "down": "up", "cw": "ccw", "ccw": "cw"}


@dataclass(frozen=True)
class Command:
    verb: str
    value: int

    @classmethod
    def parse(cls, text: str) -> Command:
        parts = text.strip().lower().split()
        if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
            raise ValueError(f"bad command {text!r}; expected e.g. 'forward 60'")
        verb, value = parts[0], int(parts[1])
        if verb not in MOVES | ROTATES:
            raise ValueError(f"unknown verb {verb!r}")
        return cls(verb, value)

    def inverse(self) -> Command:
        return Command(INVERSE[self.verb], self.value)

    def __str__(self) -> str:
        return f"{self.verb} {self.value}"


@dataclass
class Capabilities:
    video: bool = False
    telemetry: bool = True
    relative_moves: bool = True   # can execute "forward 60" reliably
    position_hold: bool = False   # optical-flow / VPS hover
    emergency_stop: bool = True
    notes: list[str] = field(default_factory=list)


class DroneError(RuntimeError):
    pass


class DroneAdapter(abc.ABC):
    name: str = "abstract"

    @property
    @abc.abstractmethod
    def capabilities(self) -> Capabilities: ...

    @abc.abstractmethod
    async def connect(self) -> None: ...

    @abc.abstractmethod
    async def disconnect(self) -> None: ...

    @abc.abstractmethod
    async def telemetry(self) -> Telemetry: ...

    @abc.abstractmethod
    async def takeoff(self) -> None: ...

    @abc.abstractmethod
    async def land(self) -> None: ...

    @abc.abstractmethod
    async def emergency(self) -> None:
        """Cut motors immediately. Only for genuine emergencies (drone will drop)."""

    @abc.abstractmethod
    async def execute(self, cmd: Command) -> None:
        """Run one already-validated relative command. Blocks until done."""

    async def get_frame(self) -> Any | None:
        """Latest BGR frame (numpy array) or None if no video."""
        return None
