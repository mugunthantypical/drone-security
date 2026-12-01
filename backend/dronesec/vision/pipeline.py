"""Real perception: frames -> YOLO person detection + ByteTrack -> ArUco badges -> TrackObservation.

Heavy deps (opencv, ultralytics) are imported lazily so sim mode and tests never need them.
Works on any FrameSource: Tello video, webcam, or a recorded .mp4 (replay mode).
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from ..config import Checkpoint
from ..models import TrackObservation
from .perception import Perception
from .sources import FrameSource


class VisionPerception(Perception):
    def __init__(self, source: FrameSource, cfg: dict[str, Any]) -> None:
        import cv2  # noqa: F401  (fail early with a clear error if missing)
        from ultralytics import YOLO

        self.cv2 = __import__("cv2")
        self.source = source
        self.cfg = cfg
        self.model = YOLO(cfg["model"])
        aruco = self.cv2.aruco
        self.aruco = aruco.ArucoDetector(aruco.getPredefinedDictionary(getattr(aruco, cfg["aruco_dict"])),
                                         aruco.DetectorParameters())
        self.cp: Checkpoint | None = None
        self.tracks: dict[int, TrackObservation] = {}
        self.frame_i = 0
        self.last_annotated = None
        self.last_checkpoint_marker: int | None = None

    def begin_checkpoint(self, cp: Checkpoint) -> None:
        self.cp, self.tracks = cp, {}

    def snapshot(self):
        return self.last_annotated

    async def observe(self) -> list[TrackObservation]:
        frame = await self.source.read()
        if frame is None:
            return []
        self.frame_i += 1
        if self.frame_i % self.cfg["process_every_n_frames"]:
            return [t.model_copy() for t in self.tracks.values()]
        return await asyncio.to_thread(self._process, frame)

    def _process(self, frame) -> list[TrackObservation]:
        now = time.time()
        res = self.model.track(frame, persist=True, classes=[0], conf=self.cfg["confidence"],
                               tracker=self.cfg["tracker"], imgsz=self.cfg["imgsz"], verbose=False)[0]
        corners, ids, _ = self.aruco.detectMarkers(frame)
        markers = []  # (id, cx, cy)
        if ids is not None:
            for c, i in zip(corners, ids.flatten()):
                cx, cy = c[0][:, 0].mean(), c[0][:, 1].mean()
                if 40 <= i <= 49:
                    self.last_checkpoint_marker = int(i)  # checkpoint arrival confirmation
                else:
                    markers.append((int(i), cx, cy))
        visible = []
        if res.boxes is not None and res.boxes.id is not None:
            for box, tid, conf in zip(res.boxes.xyxy.tolist(), res.boxes.id.int().tolist(),
                                      res.boxes.conf.tolist()):
                x1, y1, x2, y2 = box
                badge = next((m for m, cx, cy in markers if x1 <= cx <= x2 and y1 <= cy <= y2), None)
                obs = self.tracks.get(tid)
                if obs is None:
                    obs = TrackObservation(track_id=tid, confidence=conf, bbox=tuple(box),
                                           marker_id=badge, first_seen=now, last_seen=now)
                    self.tracks[tid] = obs
                else:
                    obs.last_seen, obs.frames_seen = now, obs.frames_seen + 1
                    obs.bbox, obs.confidence = tuple(box), 0.7 * obs.confidence + 0.3 * conf  # smoothed
                    obs.marker_id = obs.marker_id or badge  # once verified, stays verified for the track
                visible.append(obs.model_copy())
        self.last_annotated = res.plot()
        if ids is not None:
            self.cv2.aruco.drawDetectedMarkers(self.last_annotated, corners, ids)
        return visible
