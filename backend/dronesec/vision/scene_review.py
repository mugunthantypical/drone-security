"""Send an opted-in snapshot on a change in a fixed camera view."""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from uuid import UUID
from weakref import WeakKeyDictionary

from ..models import CameraSceneReview
from ..storage.camera_secrets import CameraSecretsUnavailable, native_vault
from .camera import CameraFeed
from .camera_appearance import CameraAppearanceCheck
from .camera_detection import CameraDetector
from .scene_review_client import SceneReviewClient, SceneReviewUnavailable


def _read_key() -> str | None:
    with native_vault() as vault:
        return vault.get_password("Drone Security Agent", "openai-scene-review")


def _save_key(value: str) -> None:
    with native_vault() as vault:
        vault.set_password("Drone Security Agent", "openai-scene-review", value)


def _decode(jpeg: bytes, reduced: bool = False):
    import cv2
    import numpy as np
    mode = cv2.IMREAD_REDUCED_COLOR_4 if reduced else cv2.IMREAD_COLOR
    frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), mode)
    if frame is None:
        raise ValueError("Invalid camera image")
    return frame


def _signature(jpeg: bytes):
    import cv2
    import numpy as np
    # Small color tiles detect a new object even when most of the room is stationary.
    return cv2.resize(_decode(jpeg, reduced=True), (80, 50), interpolation=cv2.INTER_AREA)[5:].astype(np.int16)


def _snapshot(jpeg: bytes, max_width: int) -> bytes:
    import cv2
    frame = _decode(jpeg)
    height, width = frame.shape[:2]
    if width > max_width:
        frame = cv2.resize(frame, (max_width, max(1, round(height * max_width / width))),
                           interpolation=cv2.INTER_AREA)
    encoded, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not encoded:
        raise ValueError("Could not prepare camera snapshot")
    return buffer.tobytes()


def _changed(first, second, pixel_delta: int, block_fraction: float) -> bool:
    import numpy as np
    delta = first - second
    # Reject a uniform exposure shift. Ignore the top timestamp strip in _prepare.
    delta = delta - np.median(delta, axis=(0, 1))
    changed = np.max(np.abs(delta), axis=2) >= pixel_delta
    blocks = changed.reshape(5, 9, 8, 10)
    return float(blocks.mean(axis=(1, 3)).max()) >= block_fraction


@dataclass
class _Snapshot:
    jpeg: bytes
    captured_at: float
    priority: int  # routine < local object cue < operator
    pulse: bool
    session: UUID | None

    @classmethod
    def at(cls, jpeg: bytes, frame_time: float, priority: int, pulse: bool, session: UUID | None):
        return cls(jpeg, time.time() - max(0, time.monotonic() - frame_time), priority, pulse, session)


@dataclass
class _View:
    epoch: str
    baseline: object = None
    previous: object = None
    last_sent: float = float("-inf")
    last_people: int = 0
    fewer_since: float | None = None
    pending_count: int = 0
    last_weapon: bool = False
    last_weapon_sent: float = float("-inf")
    sampling: bool = False
    active: _Snapshot | None = None
    pending: _Snapshot | None = None
    observation: CameraSceneReview | None = None
    task: asyncio.Task | None = None

    def status(self, session: UUID | None) -> CameraSceneReview:
        pending = self.pending if self.pending and self.pending.session == session else None
        capture = pending or self.active
        if capture:
            return CameraSceneReview(stream_id=self.epoch, state="reviewing", captured_at=capture.captured_at,
                                     queued=pending is not None)
        return self.observation or CameraSceneReview(stream_id=self.epoch, state="watching")

    def entered(self, count: int, now: float, absence_s: float) -> bool:
        if count < self.last_people:
            if self.fewer_since is None:
                self.fewer_since = now
            elif now - self.fewer_since >= absence_s:
                self.last_people, self.pending_count = count, 0
        else:
            self.fewer_since = None
        if count > self.last_people:
            self.last_people = self.pending_count = count
        return self.pending_count > 0 and count >= self.pending_count


class SceneReviewer:
    def __init__(self, people: CameraDetector, appearance: CameraAppearanceCheck | None, *, model: str,
                 timeout_s: float, cooldown_s: float, absence_s: float, max_width: int,
                 pixel_delta: int, block_fraction: float, candidate_confidence: float, signal_reuse_s: float = 0.35,
                 pulse_cooldown_s: float = 2):
        self.people = people
        self.appearance = appearance
        self.model = os.getenv("OPENAI_SCENE_MODEL") or model
        self.timeout_s = timeout_s
        self.cooldown_s = cooldown_s
        self.pulse_cooldown_s = pulse_cooldown_s
        self.absence_s = absence_s
        self.max_width = max_width
        self.pixel_delta = pixel_delta
        self.block_fraction = block_fraction
        self.candidate_confidence = candidate_confidence
        self.signal_reuse_s = signal_reuse_s
        self._lock = asyncio.Lock()
        self._client: SceneReviewClient | None = None
        self._views: WeakKeyDictionary[CameraFeed, _View] = WeakKeyDictionary()
        self._tasks: set[asyncio.Task] = set()

    async def set_key(self, key: str) -> None:
        async with self._lock:
            await asyncio.to_thread(_save_key, key)
            await self.close()
            self._client = SceneReviewClient(self.model, self.timeout_s, api_key=key)

    async def _client_for_review(self) -> SceneReviewClient | None:
        if self._client is None:
            try:
                key = await asyncio.to_thread(_read_key)
            except CameraSecretsUnavailable:
                key = None
            key = key or os.environ.get("OPENAI_API_KEY")
            if key:
                self._client = SceneReviewClient(self.model, self.timeout_s, api_key=key)
        return self._client

    def _offer(self, feed: CameraFeed, view: _View, client: SceneReviewClient, capture: _Snapshot):
        if view.task is not None:
            if (capture.priority and view.active and capture.jpeg is not view.active.jpeg
                    and (view.pending is None or capture.priority >= view.pending.priority)):
                view.pending = capture
            return
        view.active = capture
        view.task = asyncio.create_task(self._review(feed, view, client))
        self._tasks.add(view.task)
        view.task.add_done_callback(self._tasks.discard)

    async def _review(self, feed: CameraFeed, view: _View, client: SceneReviewClient):
        try:
            while view.active and feed.stream_id == view.epoch and feed.state == "live":
                capture = view.active
                try:
                    snapshot = await asyncio.to_thread(_snapshot, capture.jpeg, self.max_width)
                    if feed.stream_id != view.epoch or feed.state != "live":
                        return
                    labels = await client.classify(snapshot, pulse=capture.pulse)
                    view.observation = CameraSceneReview(stream_id=view.epoch, state="reviewed", labels=labels,
                                                         captured_at=capture.captured_at)
                except SceneReviewUnavailable as exc:
                    view.pending = None
                    view.observation = CameraSceneReview(stream_id=view.epoch, state="unavailable", detail=str(exc),
                                                         needs_key="key" in str(exc).lower())
                    return
                except (ImportError, OSError, ValueError, RuntimeError):
                    view.pending = None
                    view.observation = CameraSceneReview(stream_id=view.epoch, state="unavailable",
                                                         detail="Could not prepare the camera snapshot.")
                    return
                # A browser-owned queued frame requires another poll from the same opt-in session.
                if view.pending and view.pending.session is not None:
                    break
                view.active, view.pending = view.pending, None
        finally:
            view.active = None
            view.task = None

    async def _people_count(self, feed: CameraFeed) -> int:
        try:
            people = await self.people.detect(feed, reuse_s=self.signal_reuse_s)
            return len(people.people) if people else 0
        except (ImportError, OSError, RuntimeError, ValueError):
            return 0

    async def _appearance_reading(self, feed: CameraFeed):
        if self.appearance is None:
            return None
        reading = self.appearance.recent(feed, self.signal_reuse_s)
        if reading is None:
            try:
                await self.appearance.check(feed)
                reading = self.appearance.recent(feed, self.absence_s)
            except (ImportError, OSError, RuntimeError, ValueError):
                pass
        return reading

    async def poll(self, feed: CameraFeed, *, check_now: bool = False, object_event: bool = False,
                   pulse: bool = False, session: UUID | None = None) -> CameraSceneReview | None:
        epoch, jpeg, frame_time = feed.stream_id, feed.jpeg, feed.frame_time
        if feed.state != "live" or not epoch or not jpeg:
            return None
        async with self._lock:
            client = await self._client_for_review()
            if client is None:
                return CameraSceneReview(stream_id=epoch, state="unavailable", needs_key=True,
                                         detail="Add an OpenAI API key to enable snapshot review.")
            view = self._views.get(feed)
            if view is None or view.epoch != epoch:
                view = self._views[feed] = _View(epoch)
        if feed.stream_id != epoch or feed.state != "live":
            return None
        cooldown = self.pulse_cooldown_s if pulse else self.cooldown_s
        if view.task is None and view.pending:
            pending = view.pending
            if time.time() - pending.captured_at > self.timeout_s:
                view.pending = None
            elif pending.session == session:
                view.pending = None
                if not check_now and pending.pulse == pulse:
                    self._offer(feed, view, client, pending)
        if check_now:
            view.last_sent = time.monotonic()
            self._offer(feed, view, client, _Snapshot.at(jpeg, frame_time, 2, pulse, session))
            return view.status(session)
        if object_event:
            hit = self.appearance.recent(feed, self.absence_s, positive=True) if self.appearance else None
            now = time.monotonic()
            if hit and now - view.last_weapon_sent >= cooldown:
                self._offer(feed, view, client, _Snapshot.at(hit.jpeg, hit.time, 1, pulse, session))
                view.last_weapon_sent = view.last_sent = now
                view.last_weapon = True
            return view.status(session)
        if view.sampling:
            return view.status(session)
        view.sampling = True
        try:
            count, reading, signature = await asyncio.gather(
                self._people_count(feed), self._appearance_reading(feed), asyncio.to_thread(_signature, jpeg))
            if self._views.get(feed) is not view or feed.stream_id != epoch or feed.state != "live":
                return None
            now = time.monotonic()
            entered = view.entered(count, now, self.absence_s)
            candidate = bool(reading and (reading.bubble_gun or reading.score >= self.candidate_confidence))
            new_object = candidate and not view.last_weapon
            view.last_weapon = candidate
            changed = (view.baseline is not None and
                       _changed(signature, view.baseline, self.pixel_delta, self.block_fraction))
            settled = (view.previous is not None and
                       not _changed(signature, view.previous, self.pixel_delta, self.block_fraction))
            view.previous = signature
            if view.baseline is None:
                view.baseline = signature
            if new_object and now - view.last_weapon_sent >= cooldown:
                # Keep the exact frame that scored positive, including a brief object reveal.
                self._offer(feed, view, client, _Snapshot.at(reading.jpeg, reading.time, 1, pulse, session))
                view.last_weapon_sent = view.last_sent = now
                view.pending_count, view.baseline = 0, signature
            elif (entered or changed and (pulse or settled)) and not view.task and now - view.last_sent >= cooldown:
                self._offer(feed, view, client, _Snapshot.at(jpeg, frame_time, 0, pulse, session))
                view.last_sent, view.baseline = now, signature
                view.pending_count = 0
            return view.status(session)
        finally:
            view.sampling = False

    async def close(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._client is not None:
            await self._client.close()
            self._client = None
        self._views.clear()
