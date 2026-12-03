"""On-demand scene-level appearance check for a fixed camera."""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from weakref import WeakKeyDictionary

from ..models import CameraAppearance
from .bubble_reference import BubbleReference
from .camera import CameraFeed
from .prop_appearance import PropAppearance


@dataclass(frozen=True)
class AppearanceReading:
    time: float
    stream_id: str
    jpeg: bytes
    score: float
    bubble_gun: bool


class CameraAppearanceCheck:
    def __init__(self, model: PropAppearance, confidence: float, sample_s: float,
                 reference: BubbleReference | None = None):
        self.model = model
        self.confidence = confidence
        self.sample_s = sample_s
        self.reference = reference
        self._lock = asyncio.Lock()
        self._recent: WeakKeyDictionary[CameraFeed, AppearanceReading] = WeakKeyDictionary()
        self._hits: WeakKeyDictionary[CameraFeed, AppearanceReading] = WeakKeyDictionary()
        self._sampling: dict[CameraFeed, asyncio.Task] = {}

    def recent(self, feed: CameraFeed, max_age: float, *, positive: bool = False) -> AppearanceReading | None:
        item = (self._hits if positive else self._recent).get(feed)
        if item and item.stream_id == feed.stream_id and time.monotonic() - item.time <= max_age:
            return item
        return None

    def _check_jpeg(self, jpeg: bytes) -> tuple[float, bool]:
        import cv2
        import numpy as np
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("Invalid camera frame")
        return self.model.score(frame), bool(self.reference and self.reference.matches(frame))

    async def _sample(self, feed: CameraFeed, epoch: str) -> AppearanceReading | None:
        async with self._lock:
            jpeg, captured = feed.jpeg, feed.frame_time
            if feed.state != "live" or feed.stream_id != epoch or not jpeg:
                return None
            score, bubble_gun = await asyncio.to_thread(self._check_jpeg, jpeg)
            if feed.state != "live" or feed.stream_id != epoch:
                return None
            reading = self._recent[feed] = AppearanceReading(captured, epoch, jpeg, score, bubble_gun)
            if score >= self.confidence or bubble_gun:
                self._hits[feed] = reading
            return reading

    async def reading(self, feed: CameraFeed) -> AppearanceReading | None:
        epoch = feed.stream_id
        if feed.state != "live" or not epoch or not feed.jpeg:
            return None
        item = self._recent.get(feed)
        if item and item.stream_id == epoch and (
                item.time == feed.frame_time or time.monotonic() - item.time <= self.sample_s):
            return item
        task = self._sampling.get(feed)
        if task is None:
            task = self._sampling[feed] = asyncio.create_task(self._sample(feed, epoch))

            def finished(done):
                self._sampling.pop(feed, None)
                if not done.cancelled():
                    done.exception()  # A disconnected viewer may have left the sample running.

            task.add_done_callback(finished)
        item = await asyncio.shield(task)
        return item if item and item.stream_id == feed.stream_id and feed.state == "live" else None

    def _result(self, item: AppearanceReading) -> CameraAppearance:
        return CameraAppearance(stream_id=item.stream_id, possible_weapon=item.score >= self.confidence,
                                bubble_gun=item.bubble_gun)

    async def check(self, feed: CameraFeed) -> CameraAppearance | None:
        item = await self.reading(feed)
        return self._result(item) if item else None

    async def close(self) -> None:
        await asyncio.gather(*self._sampling.values(), return_exceptions=True)

    async def events(self, feed: CameraFeed):
        """Publish each sampled frame as soon as local inference finishes."""
        epoch = feed.stream_id
        previous = None
        while epoch and feed.state == "live" and feed.stream_id == epoch:
            started = time.monotonic()
            try:
                item = await self.reading(feed)
            except (ImportError, OSError, RuntimeError, ValueError):
                yield 'event: unavailable\ndata: {}\n\n'
                return
            if item is None or item.stream_id != epoch:
                return
            if item.time != previous:
                previous = item.time
                yield f"id: {item.time:.6f}\ndata: {self._result(item).model_dump_json()}\n\n"
            await asyncio.sleep(max(0, self.sample_s - (time.monotonic() - started)))
