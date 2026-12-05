"""Exercise the API worker with generated camera frames, a controlled clock and test outputs."""
import asyncio
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from dronesec import doorway
from dronesec.api.app import create_app
from dronesec.models import CameraDetections, CameraDrillResult, PersonDetection
from dronesec.notify.telegram import TelegramNotifier
from dronesec.vision.camera import CameraFeed
from dronesec.vision.camera_detection import CameraDetector
from dronesec.vision.cameras import CameraManager
from dronesec.vision.doorway_badge import DoorwayBadgeVerifier, _match_reference
from dronesec.vision.scene_review_client import SceneReviewClient


def test_doorway_from_camera_to_feedback(make_rt, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    rt = make_rt()
    rt.settings["doorway"].pop("printed_badge")
    rt.settings["doorway"]["deadline_s"] = 5
    alarm = SimpleNamespace(name="alarm", send=AsyncMock(return_value=True))
    rt.agent.incidents.notifiers.append(alarm)
    telegram = SimpleNamespace(send_message=AsyncMock(return_value=True), send=AsyncMock(side_effect=[True, OSError()]))
    monkeypatch.setattr(TelegramNotifier, "from_env", lambda *_: telegram)
    speaker = SimpleNamespace(play=AsyncMock(), close=AsyncMock())
    laptop_audio = Mock()
    monkeypatch.setattr(doorway, "play_laptop_clip", laptop_audio)
    feed = CameraFeed()
    feed.state, feed.stream_id = "live", "first"
    tick = [0.]
    monkeypatch.setattr(doorway, "monotonic", lambda: tick[0])
    processed = threading.Event()
    original_observe = doorway.Doorway.observe

    async def observed(self, *args):
        await original_observe(self, *args)
        processed.set()

    async def cameras_start(manager):
        manager.feeds["demo"] = feed
        manager.speakers["demo"] = speaker

    def predict(_self, frame, **_):
        # A black fixture square represents a person box. Badge association and prop
        # detection still run against decoded ArUco markers in the actual JPEG.
        if frame[5, 5, 0] < 100:
            return [PersonDetection(box=(0, 0, 200, 200), confidence=.99)]
        return []

    monkeypatch.setattr(doorway.Doorway, "observe", observed)
    monkeypatch.setattr(CameraManager, "start", cameras_start)
    monkeypatch.setattr(CameraDetector, "predict_people", predict)
    with TestClient(create_app(rt), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        url = "/api/cameras/demo/doorway"
        markers = {}
        for role in ("staff", "visitor", "prop"):
            png = client.get(f"/api/cameras/drill/markers/{role}.png").content
            markers[role] = cv2.resize(cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR),
                                       (100, 100), interpolation=cv2.INTER_NEAREST)

        def frame(at, *, person=True, badge=None, prop=False):
            img = np.full((200, 400, 3), 255, np.uint8)
            if person:
                img[:12, :12] = 0
            if badge:
                img[50:150, 50:150] = markers[badge]
            if prop:
                img[50:150, 250:350] = markers["prop"]
            jpeg = cv2.imencode(".jpg", img)[1].tobytes()
            def submit():
                processed.clear()
                tick[0] = feed.frame_time = at
                feed.jpeg = jpeg
            client.portal.call(submit)
            assert processed.wait(4), "doorway worker did not process the new frame"
            return client.get(url).json(), jpeg

        def leave(at):
            frame(at, person=False)
            assert frame(at + 2, person=False)[0]["state"] == "watching"

        assert client.put(url).json()["armed"]
        assert frame(1, person=False)[0]["state"] == "watching"
        pending, _ = frame(2, badge="visitor")
        assert (pending["reason"], pending["remaining_s"], pending["prompt_output"]) == ("wrong_zone", 5, "laptop")
        detections = "/api/cameras/demo/detections"
        assert client.get(detections + "?drill=true").json()["drill"]["badges"][0]["reason"] == "wrong_zone"
        assert "drill" not in client.get(detections).json()
        # Another dashboard arming or reading the same camera shares the running encounter.
        assert client.put(url).json()["encounter_id"] == pending["encounter_id"]
        assert frame(3, person=False)[0]["state"] == "unverified"
        assert frame(4)[0]["encounter_id"] == pending["encounter_id"]
        assert frame(6, badge="staff")[0]["state"] == "authorized"
        frame(23, badge="staff")
        assert telegram.send_message.await_count == 1
        assert client.get("/api/incidents").json() == []
        leave(24)
        frame(27)
        leave(28)
        assert client.get("/api/incidents").json() == []

        frame(31)
        before = client.get("/api/plan").json()
        assert frame(35)[0]["remaining_s"] == 1
        assert all(call.args == ("badge",) for call in laptop_audio.call_args_list)
        timeout, evidence = frame(36)
        frame(52)
        assert timeout["state"] == "badge_timeout"
        inc, = client.get("/api/incidents").json()
        assert (inc["camera_id"], inc["encounter_id"]) == ("demo", timeout["encounter_id"])
        assert inc["checkpoint_id"] == "CP-B" and inc["delivery"] == {"alarm": "sent", "telegram": "sent"}
        assert client.get("/api/evidence/" + inc["evidence_path"]).content == evidence
        feedback = f"/api/incidents/{inc['id']}/feedback"
        assert client.post(feedback, json={"verdict": "confirmed"}).json()["adaptations"]
        assert client.post(feedback, json={"verdict": "confirmed"}).json()["adaptations"] == []
        after = client.get("/api/plan").json()
        assert before[0] == after[0] and after[1]["scan_s"] > before[1]["scan_s"]
        decided, = client.get("/api/incidents").json()
        assert (decided["scan_before_s"], decided["scan_after_s"]) == (before[1]["scan_s"], after[1]["scan_s"])
        leave(53)

        frame(56)
        prop, _ = frame(60, badge="staff", prop=True)
        assert prop["state"] == "marked_prop"
        frame(77, prop=True)
        staged, previous = client.get("/api/incidents").json()
        assert previous["id"] == inc["id"] and staged["id"] != inc["id"]
        assert staged["delivery"] == {"alarm": "sent", "telegram": "failed"}
        assert alarm.send.await_count == 1
        assert telegram.send.await_count == 2
        assert [call.args[0] for call in laptop_audio.call_args_list] == ["badge", "badge", "badge", "siren", "badge"]
        speaker.play.assert_not_awaited()
        assert client.get("/api/status").json()["state"] == "IDLE"
        assert not client.delete(url).json()["armed"]


def test_printed_badge_controls_doorway_even_without_aruco(make_rt, monkeypatch):
    rt = make_rt()
    controller = doorway.Doorway(rt, CameraManager(rt.store), None)
    controller.telegram = None
    verifier = AsyncMock(side_effect=["authorized", "unauthorized", OSError()])
    monkeypatch.setattr(controller.badge_verifier, "verify", verifier)
    monkeypatch.setattr(controller.badge_verifier, "matches_printed_badge", AsyncMock(return_value=False))
    monkeypatch.setattr(doorway, "play_laptop_clip", Mock())
    frame = CameraDetections(stream_id="test", width=200, height=200,
                             people=[PersonDetection(box=(0, 0, 180, 180), confidence=.98)],
                             drill=CameraDrillResult(zone="server_room", badges=[], prop_visible=False))

    async def check():
        await controller.observe("demo", frame, 1, b"jpeg")
        assert controller.encounter.badge_verdict == "unknown"
        await controller.encounter.badge_review
        await controller.observe("demo", frame, 2, b"jpeg")
        assert controller.encounter.state == "authorized"
        assert not rt.store.incidents()

        empty = frame.model_copy(update={"people": []})
        await controller.observe("demo", empty, 3, b"jpeg")
        await controller.observe("demo", empty, 5, b"jpeg")
        await controller.observe("demo", frame, 6, b"jpeg")
        await controller.encounter.badge_review
        assert controller.encounter.badge_verdict == "unauthorized"
        await controller.observe("demo", frame, 11, b"jpeg")
        assert rt.store.incidents()[0].type == "badge_timeout"

        await controller.observe("demo", empty, 12, b"jpeg")
        await controller.observe("demo", empty, 14, b"jpeg")
        await controller.observe("demo", frame, 15, b"jpeg")
        await controller.encounter.badge_review
        assert controller.encounter.badge_verdict == "unknown"
        assert len(rt.store.incidents()) == 1
        await controller.close()

    asyncio.run(check())


def test_badge_review_falls_back_after_rate_limit(monkeypatch):
    monkeypatch.setattr("dronesec.vision.doorway_badge._crop", lambda jpeg, _box: jpeg)
    limited = RuntimeError()
    limited.status_code = 429
    primary = SimpleNamespace(verify_badge=AsyncMock(side_effect=limited))
    fallback = SimpleNamespace(verify_badge=AsyncMock(return_value="authorized"))
    verifier = DoorwayBadgeVerifier("test", 2)
    verifier.clients = [primary, fallback]

    async def check():
        for _ in range(2):
            assert await verifier.verify(b"jpeg", (0, 0, 100, 100)) == "authorized"

    asyncio.run(check())
    assert primary.verify_badge.await_count == 1
    assert fallback.verify_badge.await_count == 2


def test_badge_review_uses_fastest_available_tier(monkeypatch):
    rejected = RuntimeError()
    rejected.status_code, rejected.param = 400, "service_tier"
    reply = SimpleNamespace(status="completed", output_parsed=SimpleNamespace(verdict="authorized"))
    parse = AsyncMock(side_effect=[rejected, reply, reply])
    client = SceneReviewClient("gpt-6.2-astra", 2)
    monkeypatch.setattr(client, "_get_client", lambda: SimpleNamespace(responses=SimpleNamespace(parse=parse)))

    async def check():
        assert await client.verify_badge(b"snapshot") == "authorized"
        assert await client.verify_badge(b"snapshot") == "authorized"

    asyncio.run(check())
    assert [call.kwargs["service_tier"] for call in parse.await_args_list] == ["ultrafast", "priority", "priority"]


def test_local_badge_match_requires_team_number():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    asset = Path(doorway.__file__).parent / "vision/badge_references/team38-3.jpg"
    badge = cv2.imread(str(asset))
    person_box = (0, 0, 240, 360)

    def compose(image):
        frame = np.full((360, 240, 3), 25, np.uint8)
        small = cv2.resize(image, (75, 92), interpolation=cv2.INTER_AREA)
        frame[65:157, 50:125] = small
        return frame

    assert _match_reference(compose(badge), person_box)
    badge[250:299, 155:197] = (30, 30, 180)
    assert not _match_reference(compose(badge), person_box)
