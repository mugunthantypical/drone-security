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


@dataclass
class _Reading:
    time: float
    stream_id: str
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
        self._recent: WeakKeyDictionary[CameraFeed, _Reading] = WeakKeyDictionary()

    def recent(self, feed: CameraFeed, max_age: float) -> _Reading | None:
        item = self._recent.get(feed)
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

    async def check(self, feed: CameraFeed) -> CameraAppearance | None:
        async with self._lock:
            epoch, jpeg, captured = feed.stream_id, feed.jpeg, feed.frame_time
            if feed.state != "live" or not epoch or not jpeg:
                return None
            reading = self.recent(feed, self.sample_s)
            if reading is None:
                work = asyncio.create_task(asyncio.to_thread(self._check_jpeg, jpeg))
                try:
                    score, bubble_gun = await asyncio.shield(work)
                except asyncio.CancelledError:
                    await asyncio.gather(work, return_exceptions=True)
                    raise
                if feed.state != "live" or epoch != feed.stream_id:
                    return None
                reading = self._recent[feed] = _Reading(captured, epoch, score, bubble_gun)
            return CameraAppearance(stream_id=epoch, possible_weapon=reading.score >= self.confidence,
                                    bubble_gun=reading.bubble_gun)
