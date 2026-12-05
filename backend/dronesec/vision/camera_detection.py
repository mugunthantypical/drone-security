"""On-demand YOLO inference from the newest JPEG in a camera feed."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from weakref import WeakKeyDictionary

from ..models import CameraArrival, CameraDetections, PersonDetection
from .camera import CameraFeed

if TYPE_CHECKING:
    from .camera_drill import CameraDrill


def _overlap(first: PersonDetection, second: PersonDetection) -> float:
    x1, y1, x2, y2 = first.box
    a1, b1, a2, b2 = second.box
    intersection = max(0., min(x2, a2) - max(x1, a1)) * max(0., min(y2, b2) - max(y1, b1))
    union = (x2 - x1) * (y2 - y1) + (a2 - a1) * (b2 - b1) - intersection
    return intersection / union if union > 0 else 0.


@dataclass
class _RecentPeople:
    stream_id: str
    # Only a fresh high-confidence box can seed or renew a continuation window.
    boxes: list[tuple[PersonDetection, float]] = field(default_factory=list)
    sampled_at: float = float("-inf")
    result: CameraDetections | None = None
    jpeg: bytes | None = None
    # Index n records the last frame with at least n + 1 people.
    present_at: list[float] = field(default_factory=list)
    arrival: CameraArrival | None = None
    arrival_until: float = 0

    def observe_count(self, count: int, now: float, rearm_s: float, label_s: float) -> None:
        self.present_at = [seen for seen in self.present_at if now - seen < rearm_s]
        added = count - len(self.present_at)
        if added > 0:
            self.arrival = CameraArrival(count=added, already_in_view=now - self.sampled_at >= rearm_s)
            self.arrival_until = now + label_s
        self.present_at[:count] = [now] * count
        if now >= self.arrival_until:
            self.arrival = None

    def select(self, candidates: list[PersonDetection], now: float, threshold: float,
               window: float, min_overlap: float) -> list[PersonDetection]:
        previous = [(person, seen) for person, seen in self.boxes if now - seen <= window]
        current = []
        updated = []
        for person in sorted(candidates, key=lambda p: p.confidence, reverse=True):
            matches = [(_overlap(person, other), i) for i, (other, _) in enumerate(previous)]
            score, index = max(matches, default=(0., -1))
            strong = person.confidence >= threshold
            if score < min_overlap and not strong:
                continue
            last_strong = previous.pop(index)[1] if score >= min_overlap else now
            current.append(person)
            updated.append((person, now if strong else last_strong))
        self.boxes = updated + previous
        return current


class CameraDetector:
    def __init__(self, model: str = "yolo11n.pt", confidence: float = 0.45,
                 image_size: int = 512, device: str = "cpu", continuation_confidence: float = 0.30,
                 continuation_s: float = 0.85, match_iou: float = 0.35,
                 drill: CameraDrill | None = None, entry_rearm_s: float = 2, entry_label_s: float = 2.4) -> None:
        if not (0 < continuation_confidence <= 1 and 0 < confidence <= 1 and
                0 < match_iou <= 1 and continuation_s >= 0):
            raise ValueError("Invalid camera detection thresholds or continuation window")
        self.model = model
        self.confidence = confidence
        self.continuation_confidence = min(continuation_confidence, confidence)
        self.continuation_s = continuation_s
        self.match_iou = match_iou
        self.image_size = image_size
        self.device = device
        self.drill = drill
        self.entry_rearm_s = entry_rearm_s
        self.entry_label_s = entry_label_s
        self._yolo = None
        self._lock = asyncio.Lock()
        self._history: WeakKeyDictionary[CameraFeed, _RecentPeople] = WeakKeyDictionary()

    async def detect(self, feed: CameraFeed, *, drill: bool = False, reuse_s: float = 0,
                     activity: bool = False) -> CameraDetections | None:
        sample = await self.sample(feed, drill=drill, reuse_s=reuse_s, activity=activity)
        return sample[0] if sample else None

    async def sample(self, feed: CameraFeed, *, drill: bool, reuse_s: float = 0,
                     activity: bool = False) -> tuple[CameraDetections, float, bytes] | None:
        """Return detections with their exact source JPEG and monotonic capture time."""
        async with self._lock:
            stream_id, jpeg = feed.stream_id, feed.jpeg
            if feed.state != "live" or stream_id is None or jpeg is None:
                return None
            history = self._history.get(feed)
            if history is None or history.stream_id != stream_id:
                history = self._history[feed] = _RecentPeople(stream_id)
            captured = feed.frame_time
            if (history.result is not None and history.jpeg is not None and captured - history.sampled_at <= reuse_s
                    and (not drill or history.result.drill is not None)):
                result = history.result
                jpeg = history.jpeg
                if not drill and result.drill is not None:
                    result = CameraDetections(**result.model_dump(exclude={"drill"}, exclude_unset=True))
            else:
                work = asyncio.create_task(asyncio.to_thread(self._predict, history, jpeg, captured, drill))
                try:
                    result = await asyncio.shield(work)
                except asyncio.CancelledError:
                    # Let the native call finish before another request touches the model.
                    await asyncio.gather(work, return_exceptions=True)
                    raise
                if feed.state != "live" or feed.stream_id != stream_id or result is None:
                    return None
                history.observe_count(len(result.people), captured, self.entry_rearm_s, self.entry_label_s)
                history.result, history.sampled_at = result, captured
                history.jpeg = jpeg
            if activity and result.people and history.arrival and captured < history.arrival_until:
                result = result.model_copy(update={"arrival": history.arrival})
            return result, history.sampled_at, jpeg

    def _predict(self, history: _RecentPeople, jpeg: bytes, frame_time: float, drill: bool) -> CameraDetections | None:
        import cv2
        import numpy as np

        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return None
        candidates = self.predict_people(frame, confidence=self.continuation_confidence)
        height, width = frame.shape[:2]
        people = history.select(candidates, frame_time, self.confidence, self.continuation_s, self.match_iou)
        detections = CameraDetections(stream_id=history.stream_id, width=width, height=height, people=people)
        if drill and self.drill is not None:
            detections.drill = self.drill.assess(frame, people)
        return detections

    def predict_people(self, frame, *, confidence: float | None = None) -> list[PersonDetection]:
        """Detect people in a decoded BGR image. Use each detector from one worker at a time."""
        if self._yolo is None:
            from ultralytics import YOLO

            self._yolo = YOLO(self.model)
        threshold = self.confidence if confidence is None else confidence
        result = self._yolo.predict(frame, classes=[0], imgsz=self.image_size, conf=threshold,
                                    device=self.device, verbose=False)[0]
        return [] if result.boxes is None else [
            PersonDetection(box=box, confidence=confidence)
            for box, confidence in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist())
        ]
