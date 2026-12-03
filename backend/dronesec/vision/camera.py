"""Latest-frame delivery from a camera source to dashboard viewers."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Protocol


class CameraSource(Protocol):
    """Blocking camera operations called sequentially off the event loop."""

    def open(self) -> bool: ...

    def read_jpeg(self) -> bytes | None: ...

    def close(self) -> None: ...


class CameraFeed:
    def __init__(self) -> None:
        self.state = "disconnected"
        self.message = ""
        self.jpeg: bytes | None = None
        self._updated = asyncio.Event()
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    def status(self) -> dict[str, str]:
        return {"state": self.state, "message": self.message}

    async def connect(self, source: CameraSource) -> None:
        async with self._lock:
            await self._disconnect()
            self.state = "connecting"
            self._stop = asyncio.Event()
            self._task = asyncio.create_task(self._capture(source))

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
        try:
            if not await asyncio.to_thread(source.open):
                self.message = "Could not open the stream. Check the IP, Camera Account, and Wi-Fi."
                return
            while not self._stop.is_set():
                jpeg = await asyncio.to_thread(source.read_jpeg)
                if jpeg is None:
                    self.message = "The camera stopped sending video. Check Wi-Fi and reconnect."
                    break
                self.jpeg, self.state = jpeg, "live"
                self._notify_viewers()
        except ImportError:
            self.message = "The backend needs the dependencies in requirements-camera.txt."
        except Exception:
            self.message = "Could not read the camera stream. Check the Camera Account and reconnect."
        finally:
            self.jpeg = None
            self.state = "disconnected" if self._stop.is_set() else "error"
            self._notify_viewers()
            await asyncio.to_thread(source.close)

    async def mjpeg(self) -> AsyncIterator[bytes]:
        stop = self._stop
        previous = None
        while not stop.is_set() and self.state == "live":
            jpeg = self.jpeg
            if jpeg is None or jpeg is previous:
                await self._updated.wait()
                continue
            previous = jpeg
            yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                   + str(len(jpeg)).encode("ascii") + b"\r\n\r\n" + jpeg + b"\r\n")
