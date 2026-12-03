"""Send an opted-in snapshot on a change in a fixed camera view."""
from __future__ import annotations

import asyncio
import math
import os
import time
from dataclasses import dataclass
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


def _prepare(jpeg: bytes):
    import cv2
    import numpy as np
    frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("Invalid camera image")
    # Small color tiles detect a new object even when most of the room is stationary.
    signature = cv2.resize(frame, (80, 50), interpolation=cv2.INTER_AREA)[5:].astype(np.int16)
    return signature, frame


def _snapshot(frame, max_width: int) -> bytes:
    import cv2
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
class _View:
    epoch: str
    baseline: object = None
    previous: object = None
    last_sent: float = float("-inf")
    last_people: int = 0
    fewer_since: float | None = None
    pending_count: int = 0
    last_weapon: bool = False
    observation: CameraSceneReview | None = None
    task: asyncio.Task | None = None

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
                 pixel_delta: int, block_fraction: float, candidate_confidence: float):
        self.people = people
        self.appearance = appearance
        self.model = os.getenv("OPENAI_SCENE_MODEL") or model
        self.timeout_s = timeout_s
        self.cooldown_s = cooldown_s
        self.absence_s = absence_s
        self.max_width = max_width
        self.pixel_delta = pixel_delta
        self.block_fraction = block_fraction
        self.candidate_confidence = candidate_confidence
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

    async def _review(self, view: _View, client: SceneReviewClient, snapshot: bytes, captured_at: float):
        try:
            labels = await client.classify(snapshot)
            view.observation = CameraSceneReview(stream_id=view.epoch, state="reviewed", labels=labels,
                                                 captured_at=captured_at)
        except SceneReviewUnavailable as exc:
            view.observation = CameraSceneReview(stream_id=view.epoch, state="unavailable", detail=str(exc),
                                                 needs_key="key" in str(exc).lower())
        finally:
            view.task = None

    async def _local_signals(self, feed: CameraFeed) -> tuple[int, bool]:
        # Frame changes and the operator button still work if one optional local model is missing.
        try:
            people = await self.people.detect(feed)
        except (ImportError, OSError, RuntimeError, ValueError):
            people = None
        local = None
        if self.appearance:
            local = self.appearance.recent(feed, self.appearance.sample_s)
            if local is None:
                try:
                    await self.appearance.check(feed)
                    local = self.appearance.recent(feed, self.absence_s)
                except (ImportError, OSError, RuntimeError, ValueError):
                    pass
        return len(people.people) if people else 0, bool(local and (local.bubble_gun or local.score >= self.candidate_confidence))

    async def poll(self, feed: CameraFeed, *, check_now: bool = False) -> CameraSceneReview | None:
        async with self._lock:
            epoch = feed.stream_id
            if feed.state != "live" or not epoch or not feed.jpeg:
                return None
            client = await self._client_for_review()
            if client is None:
                return CameraSceneReview(stream_id=epoch, state="unavailable", needs_key=True,
                                         detail="Add an OpenAI API key to enable snapshot review.")
            view = self._views.get(feed)
            if view is None or view.epoch != epoch:
                view = self._views[feed] = _View(epoch)
            if view.task is not None:
                return CameraSceneReview(stream_id=epoch, state="reviewing")

            count, candidate = await self._local_signals(feed)
            jpeg = feed.jpeg
            captured_at = time.time() - max(0, time.monotonic() - feed.frame_time)
            if feed.stream_id != epoch or feed.state != "live" or not jpeg:
                return None
            signature, frame = await asyncio.to_thread(_prepare, jpeg)
            if feed.stream_id != epoch or feed.state != "live":
                return None
            now = time.monotonic()
            entered = view.entered(count, now, self.absence_s)

            if not candidate:
                view.last_weapon = False
            changed = (view.baseline is not None and
                       _changed(signature, view.baseline, self.pixel_delta, self.block_fraction))
            settled = (view.previous is not None and
                       not _changed(signature, view.previous, self.pixel_delta, self.block_fraction))
            view.previous = signature
            if view.baseline is None:
                view.baseline = signature
            trigger = check_now or entered or (candidate and not view.last_weapon) or (changed and settled)
            remaining = self.cooldown_s - (now - view.last_sent)
            if check_now and remaining > 0:
                return CameraSceneReview(stream_id=epoch, state="watching",
                                         detail=f"Next snapshot available in {math.ceil(remaining)} s.")
            if trigger and remaining <= 0:
                snapshot = await asyncio.to_thread(_snapshot, frame, self.max_width)
                if feed.stream_id != epoch or feed.state != "live":
                    return None
                view.last_sent, view.baseline, view.last_weapon = now, signature, candidate
                view.pending_count = 0
                view.observation = None
                view.task = asyncio.create_task(self._review(view, client, snapshot, captured_at))
                self._tasks.add(view.task)
                view.task.add_done_callback(self._tasks.discard)
            if view.task is not None:
                return CameraSceneReview(stream_id=epoch, state="reviewing")
            return view.observation or CameraSceneReview(stream_id=epoch, state="watching")

    async def close(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._client is not None:
            await self._client.close()
            self._client = None
        self._views.clear()
