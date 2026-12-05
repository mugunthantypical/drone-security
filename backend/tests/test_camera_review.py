import asyncio
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.vision import scene_review
from dronesec.vision.camera import CameraFeed
from dronesec.vision.camera_appearance import CameraAppearanceCheck
from dronesec.vision.cameras import CameraManager


def live_feed():
    feed = CameraFeed()
    feed.state, feed.stream_id, feed.jpeg = "live", "first", b"sample"
    feed.frame_time = time.monotonic()
    return feed


def test_local_appearance_and_key_setup(make_rt, monkeypatch):
    rt = make_rt()
    feed = live_feed()
    async def start(manager):
        manager.feeds["door"] = feed

    saved = {}
    monkeypatch.setattr(CameraManager, "start", start)
    monkeypatch.setattr(CameraAppearanceCheck, "_check_jpeg",
                        lambda self, data: (0.83, False) if data == b"sample" else (0.41, True))
    monkeypatch.setattr(scene_review, "_read_key", lambda: None)
    monkeypatch.setattr(scene_review, "_save_key", lambda key: saved.update(key=key))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(create_app(rt), base_url="http://localhost:5173", client=("127.0.0.1", 40001)) as client:
        path = "/api/cameras/door/appearance"
        assert client.get(path).json() == {"stream_id": "first", "possible_weapon": True, "bubble_gun": False}
        feed.stream_id, feed.jpeg = "reconnected", b"negative"
        assert client.get(path).json() == {"stream_id": "reconnected", "possible_weapon": False, "bubble_gun": True}
        feed.state = "offline"
        assert client.get(path).json() is None
        feed.state = "live"
        review = "/api/cameras/door/scene-review"
        assert client.get(review).status_code == 405
        assert client.post(review).json()["needs_key"] is True
        key_endpoint = "/api/cameras/scene-review/key"
        payload = {"api_key": "example-value-for-storage"}
        assert client.post(key_endpoint, json=payload, headers={"Origin": "https://another-site.invalid"}).status_code == 403
        assert saved == {}
        assert client.post(key_endpoint, json={"api_key": "short"}).status_code == 422
        response = client.post(key_endpoint, json=payload)
        assert response.status_code == 204 and not response.content
        assert saved["key"] == payload["api_key"]


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_entry_object_change_and_manual_review(make_rt, monkeypatch, anyio_backend):
    np = pytest.importorskip("numpy")
    feed = live_feed()
    people = SimpleNamespace(detect=AsyncMock(return_value=SimpleNamespace(people=[])))
    cfg = make_rt().settings["scene_review"]
    reviewer = scene_review.SceneReviewer(people, None, **cfg)
    external = SimpleNamespace(classify=AsyncMock(return_value=["bubble_gun"]), close=AsyncMock())
    reviewer._client = external

    plain = np.zeros((45, 80, 3), dtype=np.int16)
    added = plain.copy()
    added[9:16, 10:19] = 180  # a stationary handheld object in one part of the scene
    monkeypatch.setattr(scene_review, "_signature", lambda jpeg: added if jpeg == b"changed" else plain)
    monkeypatch.setattr(scene_review, "_snapshot", lambda image, _: image)
    try:
        assert (await reviewer.poll(feed)).state == "watching"
        assert (await reviewer.poll(feed)).state == "watching"
        external.classify.assert_not_awaited()
        people.detect.return_value = SimpleNamespace(people=[object()])
        assert (await reviewer.poll(feed)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert (await reviewer.poll(feed)).labels == ["bubble_gun"]
        assert (await reviewer.poll(feed, check_now=True)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        view = reviewer._views[feed]
        view.last_sent -= cfg["cooldown_s"] + 1
        assert (await reviewer.poll(feed)).state == "reviewed"  # same person, unchanged room
        feed.jpeg = b"changed"
        assert (await reviewer.poll(feed)).state == "reviewed"
        assert (await reviewer.poll(feed)).state == "reviewing"  # object settles in view
        await asyncio.gather(*reviewer._tasks)
        assert external.classify.await_count == 3
        feed.stream_id = "second"
        people.detect.return_value = SimpleNamespace(people=[])
        assert (await reviewer.poll(feed)).labels == []
        assert (await reviewer.poll(feed, check_now=True)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert external.classify.await_count == 4
        # A borderline shape can request a visual review independently of a new person.
        feed.stream_id = "third"
        reading = SimpleNamespace(score=0.41, bubble_gun=False, jpeg=feed.jpeg, time=feed.frame_time)
        reviewer.appearance = SimpleNamespace(recent=lambda *_: reading)
        assert (await reviewer.poll(feed)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert (await reviewer.poll(feed)).captured_at is not None
        assert external.classify.await_count == 5
    finally:
        await reviewer.close()


def test_snapshot_resize_and_exposure_change():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    frame = np.full((720, 1280, 3), 100, np.uint8)
    _, raw = cv2.imencode(".jpg", frame)
    signature = scene_review._signature(raw.tobytes())
    assert not scene_review._changed(signature, signature + 35, 28, 0.25)
    small = cv2.imdecode(np.frombuffer(scene_review._snapshot(raw.tobytes(), 960), np.uint8), cv2.IMREAD_COLOR)
    assert small.shape == (540, 960, 3)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
@pytest.mark.parametrize("pulse", [True, False])
async def test_pulse_reviews_first_changed_frame_and_ignores_steady_view(make_rt, monkeypatch, anyio_backend, pulse):
    np = pytest.importorskip("numpy")
    feed = live_feed()
    cfg = make_rt().settings["scene_review"]
    reviewer = scene_review.SceneReviewer(SimpleNamespace(detect=AsyncMock(return_value=None)), None, **cfg)
    external = SimpleNamespace(classify=AsyncMock(return_value=[]), close=AsyncMock())
    reviewer._client = external
    plain = np.zeros((45, 80, 3), dtype=np.int16)
    changed = plain.copy()
    changed[9:16, 10:19] = 180
    monkeypatch.setattr(scene_review, "_signature", lambda jpg: plain if jpg == b"sample" else changed)
    monkeypatch.setattr(scene_review, "_snapshot", lambda jpg, _: jpg)
    try:
        await reviewer.poll(feed, pulse=pulse)
        reviewer._views[feed].last_sent = time.monotonic() - cfg["pulse_cooldown_s"] - 0.1
        feed.jpeg = b"changed"
        result = await reviewer.poll(feed, pulse=pulse)
        assert result.state == ("reviewing" if pulse else "watching")
        await asyncio.gather(*reviewer._tasks)
        await reviewer.poll(feed, pulse=pulse)
        if pulse:
            external.classify.assert_awaited_once_with(b"changed", pulse=True)
        else:
            external.classify.assert_not_awaited()
    finally:
        await reviewer.close()


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_queued_browser_capture_requires_same_opt_in_session(make_rt, monkeypatch, anyio_backend):
    feed = live_feed()
    reviewer = scene_review.SceneReviewer(None, None, **make_rt().settings["scene_review"])
    release = asyncio.Event()
    sent = []

    async def classify(image, *, pulse=False):
        sent.append((image, pulse))
        await release.wait()
        return []

    reviewer._client = SimpleNamespace(classify=classify, close=AsyncMock())
    monkeypatch.setattr(scene_review, "_snapshot", lambda image, _: image)
    first, second = uuid4(), uuid4()
    try:
        await reviewer.poll(feed, check_now=True, pulse=True, session=first)
        feed.jpeg = b"next"
        assert (await reviewer.poll(feed, check_now=True, pulse=True, session=first)).queued
        release.set()
        await asyncio.gather(*reviewer._tasks)
        # Switching off stops polling. A fresh tab also cannot submit the old tab's pending image.
        assert (await reviewer.poll(feed, object_event=True, session=second)).state == "reviewed"
        assert sent == [(b"sample", True)]
        assert (await reviewer.poll(feed, object_event=True, pulse=True, session=first)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert sent == [(b"sample", True), (b"next", True)]
    finally:
        release.set()
        await reviewer.close()


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_multiple_viewers_share_an_inflight_sample(make_rt, monkeypatch, anyio_backend):
    feed = live_feed()
    appearance = CameraAppearanceCheck(None, 0.5, make_rt().settings["camera_appearance"]["sample_s"])
    started, release = threading.Event(), threading.Event()
    samples = []

    def infer(jpeg):
        samples.append(jpeg)
        started.set()
        assert release.wait(2)
        return 0.8, False

    monkeypatch.setattr(appearance, "_check_jpeg", infer)
    stream = appearance.events(feed)
    event = asyncio.create_task(anext(stream))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        feed.jpeg, feed.frame_time = b"later", time.monotonic()
        second = asyncio.create_task(appearance.check(feed))
        await asyncio.sleep(0)
        release.set()
        assert '"possible_weapon":true' in await event
        assert (await second).possible_weapon
        assert samples == [b"sample"]
        feed.stream_id = "reconnected"
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
    finally:
        release.set()
        await stream.aclose()
        await appearance.close()


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_object_during_cloud_review_keeps_exact_frame(make_rt, monkeypatch, anyio_backend):
    feed = live_feed()
    appearance = CameraAppearanceCheck(None, 0.5, 0)
    monkeypatch.setattr(appearance, "_check_jpeg", lambda data: (0.9 if data == b"brief-object" else 0.0, False))
    people = SimpleNamespace(detect=AsyncMock(side_effect=AssertionError("Fast capture must skip YOLO")))
    reviewer = scene_review.SceneReviewer(people, appearance, **make_rt().settings["scene_review"])
    gate = asyncio.Event()
    sent = []

    async def classify(image, *, pulse=False):
        sent.append(image)
        await gate.wait()
        return []

    reviewer._client = SimpleNamespace(classify=classify, close=AsyncMock())
    monkeypatch.setattr(scene_review, "_snapshot", lambda image, _: image)
    try:
        assert (await reviewer.poll(feed, check_now=True)).captured_at is not None
        feed.jpeg, feed.frame_time = b"brief-object", time.monotonic()
        await appearance.check(feed)
        feed.jpeg, feed.frame_time = b"empty-again", time.monotonic()
        await appearance.check(feed)
        assert (await reviewer.poll(feed, object_event=True)).queued
        assert (await reviewer.poll(feed, object_event=True)).queued
        gate.set()
        await asyncio.gather(*reviewer._tasks)
        assert sent == [b"sample", b"brief-object"]
        feed.stream_id = "new-session"
        assert (await reviewer.poll(feed, object_event=True)).state == "watching"
    finally:
        await reviewer.close()
