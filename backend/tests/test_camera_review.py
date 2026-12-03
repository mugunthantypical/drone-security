import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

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
    monkeypatch.setattr(scene_review, "_prepare", lambda jpeg: (added if jpeg == b"changed" else plain, jpeg))
    monkeypatch.setattr(scene_review, "_snapshot", lambda image, _: image)
    try:
        assert (await reviewer.poll(feed)).state == "watching"
        assert (await reviewer.poll(feed)).state == "watching"
        external.classify.assert_not_awaited()
        people.detect.return_value = SimpleNamespace(people=[object()])
        assert (await reviewer.poll(feed)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert (await reviewer.poll(feed)).labels == ["bubble_gun"]
        assert "Next snapshot" in (await reviewer.poll(feed, check_now=True)).detail
        view = reviewer._views[feed]
        view.last_sent -= cfg["cooldown_s"] + 1
        assert (await reviewer.poll(feed)).state == "reviewed"  # same person, unchanged room
        feed.jpeg = b"changed"
        assert (await reviewer.poll(feed)).state == "reviewed"
        assert (await reviewer.poll(feed)).state == "reviewing"  # object settles in view
        await asyncio.gather(*reviewer._tasks)
        assert external.classify.await_count == 2
        feed.stream_id = "second"
        people.detect.return_value = SimpleNamespace(people=[])
        assert (await reviewer.poll(feed)).labels == []
        assert (await reviewer.poll(feed, check_now=True)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert external.classify.await_count == 3
        # A borderline shape can request a visual review independently of a new person.
        feed.stream_id = "third"
        reviewer.appearance = SimpleNamespace(sample_s=0.5, recent=lambda *_: SimpleNamespace(score=0.41, bubble_gun=False))
        assert (await reviewer.poll(feed)).state == "reviewing"
        await asyncio.gather(*reviewer._tasks)
        assert (await reviewer.poll(feed)).captured_at is not None
        assert external.classify.await_count == 4
    finally:
        await reviewer.close()


def test_snapshot_resize_and_exposure_change():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    frame = np.full((720, 1280, 3), 100, np.uint8)
    _, raw = cv2.imencode(".jpg", frame)
    signature, decoded = scene_review._prepare(raw.tobytes())
    assert not scene_review._changed(signature, signature + 35, 28, 0.25)
    small = cv2.imdecode(np.frombuffer(scene_review._snapshot(decoded, 960), np.uint8), cv2.IMREAD_COLOR)
    assert small.shape == (540, 960, 3)
