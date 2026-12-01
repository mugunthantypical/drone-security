"""DJI Tello adapter (primary physical platform), via djitellopy.

djitellopy calls are blocking, so each one runs in a worker thread.
Phase 2 TODOs are marked below; the shape is final, the details need hardware testing.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from ..models import Telemetry
from .base import Capabilities, Command, DroneAdapter, DroneError


class TelloDrone(DroneAdapter):
    name = "tello"

    def __init__(self, video: bool = True, **_: Any) -> None:
        try:
            from djitellopy import Tello  # type: ignore
        except ImportError as e:  # keep sim mode free of hardware deps
            raise DroneError("pip install djitellopy (see backend/requirements-hw.txt)") from e
        self._tello = Tello()
        self._video = video
        self._frame_reader = None

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(video=True, position_hold=True,
                            notes=["VPS hover needs light + textured floor",
                                   "moves 20-500cm, rotate 1-360deg"])

    async def _call(self, fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as e:  # djitellopy raises plain Exception on timeouts
            raise DroneError(f"tello: {e}") from e

    async def connect(self) -> None:
        await self._call(self._tello.connect)
        if self._video:
            await self._call(self._tello.streamon)
            self._frame_reader = self._tello.get_frame_read()

    async def disconnect(self) -> None:
        if self._video:
            await self._call(self._tello.streamoff)
        await self._call(self._tello.end)

    async def telemetry(self) -> Telemetry:
        s = self._tello.get_current_state()  # cached UDP state, non-blocking
        if not s:
            raise DroneError("no tello state received")
        return Telemetry(connected=True, flying=self._tello.is_flying,
                         battery=int(s.get("bat", 0)), height_cm=int(s.get("h", 0)),
                         yaw_deg=int(s.get("yaw", 0)), temperature_c=float(s.get("temph", 0)),
                         ts=time.time())

    async def takeoff(self) -> None:
        await self._call(self._tello.takeoff)

    async def land(self) -> None:
        await self._call(self._tello.land)

    async def emergency(self) -> None:
        # Sends 'emergency' (motor stop). Deliberately not via _call: no retries, no wait.
        self._tello.send_command_without_return("emergency")

    async def execute(self, cmd: Command) -> None:
        fn = {"forward": self._tello.move_forward, "back": self._tello.move_back,
              "left": self._tello.move_left, "right": self._tello.move_right,
              "up": self._tello.move_up, "down": self._tello.move_down,
              "cw": self._tello.rotate_clockwise, "ccw": self._tello.rotate_counter_clockwise}[cmd.verb]
        await self._call(fn, cmd.value)

    async def get_frame(self):
        # TODO(phase2): frame is RGB in recent djitellopy versions; convert to BGR for OpenCV.
        return None if self._frame_reader is None else self._frame_reader.frame
