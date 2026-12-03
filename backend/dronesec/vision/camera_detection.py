"""On-demand YOLO inference from the newest JPEG in a camera feed."""
from __future__ import annotations

import asyncio

from ..models import CameraDetections, PersonDetection
from .camera import CameraFeed


class CameraDetector:
    def __init__(self, model: str = "yolo11n.pt", confidence: float = 0.45,
                 image_size: int = 416, device: str = "cpu") -> None:
        self.model = model
        self.confidence = confidence
        self.image_size = image_size
        self.device = device
        self._yolo = None
        self._lock = asyncio.Lock()

    async def detect(self, feed: CameraFeed) -> CameraDetections | None:
        async with self._lock:
            stream_id, jpeg = feed.stream_id, feed.jpeg
            if feed.state != "live" or stream_id is None or jpeg is None:
                return None
            work = asyncio.create_task(asyncio.to_thread(self._predict, stream_id, jpeg))
            try:
                result = await asyncio.shield(work)
            except asyncio.CancelledError:
                # Let the native call finish before another request touches the model.
                await asyncio.gather(work, return_exceptions=True)
                raise
            return result if feed.stream_id == stream_id else None

    def _predict(self, stream_id: str, jpeg: bytes) -> CameraDetections | None:
        import cv2
        import numpy as np
        from ultralytics import YOLO

        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return None
        if self._yolo is None:
            self._yolo = YOLO(self.model)
        result = self._yolo.predict(frame, classes=[0], imgsz=self.image_size, conf=self.confidence,
                                    device=self.device, verbose=False)[0]
        height, width = frame.shape[:2]
        people = [] if result.boxes is None else [
            PersonDetection(box=box, confidence=confidence)
            for box, confidence in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist())
        ]
        return CameraDetections(stream_id=stream_id, width=width, height=height, people=people)
