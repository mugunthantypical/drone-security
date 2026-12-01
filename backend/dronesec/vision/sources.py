"""Frame sources: drone video, webcam, or recorded file (replay mode)."""
from __future__ import annotations

import abc
import asyncio
from typing import Any

from ..drone.base import DroneAdapter


class FrameSource(abc.ABC):
    @abc.abstractmethod
    async def read(self) -> Any | None: ...


class DroneSource(FrameSource):
    def __init__(self, drone: DroneAdapter) -> None:
        self.drone = drone

    async def read(self):
        return await self.drone.get_frame()


class VideoSource(FrameSource):
    """Webcam (path='0') or a file. Loops files so a replay demo never runs dry."""

    def __init__(self, path: str, loop: bool = True) -> None:
        import cv2
        self.cv2 = cv2
        self.path, self.loop = path, loop
        self.cap = cv2.VideoCapture(int(path) if path.isdigit() else path)
        if not self.cap.isOpened():
            raise RuntimeError(f"cannot open video source {path!r}")

    async def read(self):
        ok, frame = await asyncio.to_thread(self.cap.read)
        if not ok and self.loop and not self.path.isdigit():
            self.cap.set(self.cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = await asyncio.to_thread(self.cap.read)
        return frame if ok else None
