"""Latest-frame delivery from a camera source to dashboard viewers."""
from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4


class CameraSource(Protocol):
    """Blocking camera operations called sequentially off the event loop."""

    def open(self) -> bool: ...

    def read_jpeg(self) -> bytes | None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class CameraFrame:
    stream_id: str
    jpeg: bytes
    time: float


class CameraFeed:
    def __init__(self, retry_s: float = 3, max_retry_s: float = 30) -> None:
        self.retry_s = retry_s
        self.max_retry_s = max_retry_s
        self.state = "disconnected"
        self.message = ""
        self.stream_id: str | None = None
        self.jpeg: bytes | None = None
        self.frame_time = 0.0
        self._updated = asyncio.Event()
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    def status(self) -> dict[str, str | None]:
        return {"state": self.state, "message": self.message, "stream_id": self.stream_id}

    def latest_frame(self) -> CameraFrame | None:
        if self.state != "live" or self.stream_id is None or self.jpeg is None:
            return None
        return CameraFrame(self.stream_id, self.jpeg, self.frame_time)

    async def connect(self, source: CameraSource) -> None:
        async with self._lock:
            await self._disconnect()
            self.state = "connecting"
            self._stop = asyncio.Event()
            self._task = asyncio.create_task(self._run(source))

    async def disconnect(self) -> None:
        async with self._lock:
            await self._disconnect()

    async def _disconnect(self) -> None:
        self._stop.set()
        self._notify_viewers()
        if self._task:
            await asyncio.shield(self._task)
            self._task = None
        self.state, self.message, self.jpeg = "disconnected", "", None

    def _notify_viewers(self) -> None:
        self._updated.set()
        self._updated = asyncio.Event()

    async def _capture(self, source: CameraSource) -> None:
        if not await asyncio.to_thread(source.open):
            self.message = "Check the camera's IP, Wi-Fi and Camera Account."
            return
        while not self._stop.is_set():
            jpeg = await asyncio.to_thread(source.read_jpeg)
            if jpeg is None:
                self.message = "The camera stopped sending video."
                return
            if self.state != "live":
                self.stream_id = uuid4().hex
                self.state, self.message = "live", ""
            self.jpeg = jpeg
            self.frame_time = time.monotonic()
            self._notify_viewers()

    async def _run(self, source: CameraSource) -> None:
        delay = self.retry_s
        while not self._stop.is_set():
            try:
                await self._capture(source)
            except ImportError:
                self.state = "error"
                self.message = "Install the backend dependencies in requirements-camera.txt."
                return
            except Exception:
                self.message = "Could not read the camera stream."
            finally:
                if self.state == "live":
                    delay = self.retry_s
                if self.state != "error":
                    self.state = "disconnected" if self._stop.is_set() else "offline"
                self.jpeg = self.stream_id = None
                self._notify_viewers()
                await asyncio.to_thread(source.close)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                delay = min(delay * 2, self.max_retry_s)

    async def mjpeg(self) -> AsyncIterator[bytes]:
        stop = self._stop
        stream_id = self.stream_id
        previous = None
        while not stop.is_set() and self.state == "live" and self.stream_id == stream_id:
            jpeg = self.jpeg
            if jpeg is None or jpeg is previous:
                await self._updated.wait()
                continue
            previous = jpeg
            yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                   + str(len(jpeg)).encode("ascii") + b"\r\n\r\n" + jpeg + b"\r\n")
