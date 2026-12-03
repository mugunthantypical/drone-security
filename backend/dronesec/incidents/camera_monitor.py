"""Turn sustained fixed-camera observations into alerts for human review."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ..models import CameraDecisionTrace, CameraIncidentMonitorStatus, SavedCamera
from ..vision.camera import CameraFeed, CameraFrame
from ..vision.camera_appearance import AppearanceReading, CameraAppearanceCheck
from ..vision.camera_detection import CameraDetector
from ..vision.cameras import CameraManager
from .manager import CameraIncidentNotSaved

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _ReportSample:
    jpeg: bytes
    trace: CameraDecisionTrace


@dataclass
class _ObservationWindow:
    stream_id: str | None = None
    last_sample: float | None = None
    stream_seen_at: float | None = None
    last_evaluation_at: float | None = None
    candidate_since: float | None = None
    clear_since: float | None = None
    alerted: bool = False
    unavailable: bool = False
    report_token: object | None = None
    retry_sample: _ReportSample | None = None

    def interrupt(self) -> None:
        self.candidate_since = self.clear_since = None
        self.report_token = None
        self.retry_sample = None

    def change_stream(self, stream_id: str | None, observed_at: float) -> None:
        if self.stream_id != stream_id:
            self.stream_id = stream_id
            self.stream_seen_at = observed_at
            self.last_evaluation_at = self.last_sample = None
            self.unavailable = False
            self.interrupt()


class CameraIncidentMonitor:
    def __init__(
        self,
        cameras: CameraManager,
        appearance: CameraAppearanceCheck,
        detector: CameraDetector,
        report: Callable[[SavedCamera, bytes, CameraDecisionTrace], Awaitable[None]],
        *,
        sample_s: float,
        confirm_s: float,
        clear_s: float,
        max_gap_s: float,
        shutdown_grace_s: float,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if not (0 < sample_s < max_gap_s and confirm_s > 0 and clear_s > 0 and shutdown_grace_s >= 0):
            raise ValueError("Invalid fixed-camera alert timing")
        self.cameras = cameras
        self.appearance = appearance
        self.detector = detector
        self.report = report
        self.sample_s = sample_s
        self.confirm_s = confirm_s
        self.clear_s = clear_s
        self.max_gap_s = max_gap_s
        self.shutdown_grace_s = shutdown_grace_s
        self.monotonic = monotonic
        self._windows: dict[str, _ObservationWindow] = {}
        self._reports: set[asyncio.Task[None]] = set()
        self._task: asyncio.Task[None] | None = None
        self._last_poll_at = monotonic()

    def start(self) -> None:
        if self._task is None:
            self._last_poll_at = self.monotonic()
            self._task = asyncio.create_task(self._run())

    def status(self, camera_id: str) -> CameraIncidentMonitorStatus:
        """Read health from the background loop without sampling a camera."""
        now = self.monotonic()
        feed = self.cameras.feeds.get(camera_id)
        stream_id = feed.stream_id if feed is not None and feed.state == "live" else None
        window = self._windows.get(camera_id)
        if window is not None and (stream_id is None or window.stream_id != stream_id):
            window = None
        last_evaluation_at = window.last_evaluation_at if window is not None else None
        age_s = max(0.0, now - last_evaluation_at) if last_evaluation_at is not None else None

        if self._task is None or self._task.done():
            return CameraIncidentMonitorStatus(state="unavailable", age_s=age_s)
        if stream_id is None:
            return CameraIncidentMonitorStatus(state="waiting")
        if window is not None and window.unavailable:
            return CameraIncidentMonitorStatus(state="unavailable", age_s=age_s)
        if age_s is not None:
            state = "monitoring" if age_s <= self.max_gap_s else "unavailable"
            return CameraIncidentMonitorStatus(state=state, age_s=age_s)
        started_at = window.stream_seen_at if window is not None else self._last_poll_at
        if started_at is not None and now - started_at > self.max_gap_s:
            return CameraIncidentMonitorStatus(state="unavailable")
        return CameraIncidentMonitorStatus(state="waiting")

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        pending = tuple(self._reports)
        if pending:
            _, unfinished = await asyncio.wait(pending, timeout=self.shutdown_grace_s)
            for report in unfinished:
                report.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            await self.poll()
            await asyncio.sleep(self.sample_s)

    async def poll(self) -> None:
        self._last_poll_at = self.monotonic()
        feeds = self.cameras.saved_feeds()
        self._windows = {camera.id: self._windows.get(camera.id, _ObservationWindow()) for camera, _ in feeds}
        await asyncio.gather(*(self._observe(camera, feed, self._windows[camera.id]) for camera, feed in feeds))

    async def _observe(self, camera: SavedCamera, feed: CameraFeed, window: _ObservationWindow) -> None:
        stream_id = feed.stream_id if feed.state == "live" else None
        window.change_stream(stream_id, self.monotonic())
        if stream_id is None:
            return
        try:
            reading = await self.appearance.reading(feed)
            if (reading is None or reading.stream_id != stream_id
                    or self.monotonic() - reading.time > self.max_gap_s):
                window.interrupt()
                return
            if window.last_sample is not None and reading.time <= window.last_sample:
                return

            people = 0
            object_threshold = self.appearance.confidence
            if reading.score >= object_threshold and not reading.bubble_gun:
                frame = CameraFrame(stream_id, reading.jpeg, reading.time)
                result = await self.detector.detect(feed, frame=frame)
                if result is None or result.stream_id != stream_id:
                    window.interrupt()
                    return
                people = len(result.people)

            if (self.cameras.feeds.get(camera.id) is not feed or feed.state != "live"
                    or feed.stream_id != stream_id or self.monotonic() - reading.time > self.max_gap_s):
                window.interrupt()
                return
        except Exception:
            window.interrupt()
            if not window.unavailable:
                log.warning("Fixed-camera alert analysis unavailable for %s", camera.id, exc_info=True)
                window.unavailable = True
            return

        window.unavailable = False
        window.last_evaluation_at = self.monotonic()
        is_retry = window.alerted
        sample = self._ready(window, reading, people, object_threshold)
        if sample is not None:
            token = window.report_token = object()
            report = asyncio.create_task(self._deliver(camera, sample, window, token, is_retry))
            self._reports.add(report)
            report.add_done_callback(self._reports.discard)

    def _ready(self, window: _ObservationWindow, reading: AppearanceReading, people: int,
               object_threshold: float) -> _ReportSample | None:
        sampled_at = reading.time
        if window.last_sample is not None and sampled_at - window.last_sample > self.max_gap_s:
            window.interrupt()
        window.last_sample = sampled_at
        if not people:
            window.candidate_since = None
            if window.alerted:
                if window.clear_since is None:
                    window.clear_since = sampled_at
                elif sampled_at - window.clear_since >= self.clear_s:
                    window.alerted = False
                    window.interrupt()
            return None

        window.clear_since = None
        if window.alerted:
            retry_sample = window.retry_sample
            window.retry_sample = None
            return retry_sample
        if window.candidate_since is None:
            window.candidate_since = sampled_at
            return None
        matched_duration = sampled_at - window.candidate_since
        if matched_duration < self.confirm_s:
            return None
        window.alerted = True
        window.candidate_since = None
        return _ReportSample(reading.jpeg, CameraDecisionTrace(
            matched_duration_s=matched_duration,
            required_duration_s=self.confirm_s,
            people_in_trigger_frame=people,
            object_threshold=object_threshold,
        ))

    async def _deliver(
        self, camera: SavedCamera, sample: _ReportSample, window: _ObservationWindow, token: object, is_retry: bool,
    ) -> None:
        try:
            await self.report(camera, sample.jpeg, sample.trace)
        except CameraIncidentNotSaved:
            if not is_retry and window.report_token is token:
                window.retry_sample = sample
            log.exception("Could not save fixed-camera alert for %s", camera.id)
        except Exception:
            log.exception("Could not report fixed-camera alert for %s", camera.id)
