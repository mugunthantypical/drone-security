import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.models import Incident, Severity
from dronesec.notify.telegram import TelegramNotifier


@pytest.fixture
def camera_report():
    return Incident(id="CAM-example", mission_id="door-1", camera_id="door-1", created_at=100,
                    checkpoint_id="Shop entrance", zone="Fixed camera", type="possible_firearm",
                    severity=Severity.INCIDENT, score=0.0, track_ids=[],
                    explanation="One person and a gun-shaped object were detected in the same frame.",
                    recommended_action="Review the camera and verify the situation.")


@pytest.mark.parametrize(("security", "manager", "roles"), [
    (" -123 ", "-456", [("-123", "telegram:security"), ("-456", "telegram:manager")]),
    ("-123", "-123", [("-123", "telegram:security+manager")]),
    ("", "-456", [("-456", "telegram:manager")]),
    ("", "", []),
])
def test_role_routing(monkeypatch, security, manager, roles):
    monkeypatch.delenv("TELEGRAM_SUPERVISOR_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "patrol-test")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "patrol-only")
    monkeypatch.setenv("TELEGRAM_CAMERA_BOT_TOKEN", "camera-test")
    monkeypatch.setenv("TELEGRAM_SECURITY_CHAT_ID", security)
    monkeypatch.setenv("TELEGRAM_MANAGER_CHAT_ID", manager)
    targets = TelegramNotifier.camera_targets_from_env()
    assert [(t.chat_id, t.name) for t in targets] == roles
    assert all(t.token == "camera-test" for t in targets)
    monkeypatch.delenv("TELEGRAM_CAMERA_BOT_TOKEN")
    assert all(t.token == "patrol-test" for t in TelegramNotifier.camera_targets_from_env())
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    assert TelegramNotifier.camera_targets_from_env() == []


def test_camera_message_keeps_evidence_local(camera_report, monkeypatch, tmp_path):
    sent = []
    def accept(request):
        sent.append(request)
        return httpx.Response(200, json={"ok": True})

    client_type = httpx.AsyncClient
    transport = httpx.MockTransport(accept)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_type(transport=transport, **kw))
    photo = tmp_path / "CAM-example.jpg"
    photo.write_bytes(b"private snapshot")
    target = TelegramNotifier("test", "security-chat", "http://localhost:5175")
    assert asyncio.run(target.send(camera_report, photo))
    assert len(sent) == 1 and sent[0].url.path.endswith("/sendMessage")
    payload = json.loads(sent[0].content)
    assert payload["chat_id"] == "security-chat"
    assert all(field in payload["text"] for field in ("Shop entrance", "CAM-example", "Time:", "supervisor, security, and manager review"))
    assert all(field not in payload["text"] for field in ("0/100", "localhost", "private snapshot"))


def test_camera_review_isolated_from_patrol(make_rt, camera_report, monkeypatch, tmp_path):
    rt = make_rt()
    rt.settings["storage"]["evidence_dir"] = str(tmp_path)
    rt.store.save_incident(camera_report)
    acknowledge = Mock()
    monkeypatch.setattr(rt.agent, "acknowledge", acknowledge)
    shot = tmp_path / "CAM-example.jpg"
    shot.write_bytes(b"camera evidence")
    path = "/api/incidents/CAM-example"
    with TestClient(create_app(rt), base_url="http://localhost", client=("127.0.0.1", 8000)) as client:
        assert client.post(path + "/ack").is_success
        result = client.post(path + "/feedback", json={"verdict": "confirmed"})
        assert result.is_success and result.json() == {"adaptations": []}
        saved = rt.store.incident(camera_report.id)
        assert saved.status == "confirmed"
        assert saved.acknowledged_at <= saved.reviewed_at
        assert saved.staff_deliveries is None  # Routing changes do not fill in old delivery history.
        assert saved.decision_trace is None
        assert [e.data["status"] for e in rt.bus.history if e.type == "incident_updated"] == ["acknowledged", "confirmed"]
        acknowledge.assert_not_called()
        assert client.post("/api/incidents/missing/ack").status_code == 404
        assert client.get("/api/evidence/CAM-example.jpg").content == shot.read_bytes()
        assert client.get("/api/evidence/cam-example.jpg", headers={"Origin": "https://other.example"}).status_code == 403
    with TestClient(create_app(rt), base_url="http://localhost", client=("192.168.1.100", 8000)) as client:
        assert client.get("/api/evidence/CAM-example.jpg").status_code == 403


def test_camera_sighting_reaches_both_staff_roles_and_report(make_rt, monkeypatch):
    import time
    from pathlib import Path

    from dronesec.models import CameraDetections, PersonDetection, SavedCamera
    from dronesec.vision.camera import CameraFeed
    from dronesec.vision.camera_appearance import AppearanceReading, CameraAppearanceCheck
    from dronesec.vision.camera_detection import CameraDetector
    from dronesec.vision.cameras import CameraManager

    rt = make_rt()
    rt.settings["camera_incident"].update(sample_s=0.01, confirm_s=0.02)
    camera = SavedCamera(id="shop", name="Shop entrance", ip="192.0.2.1", username="example")
    jpeg = b"simulated observation"
    state = []
    delivered = set()
    both_sent = asyncio.Event()

    async def camera_start(manager):
        feed = CameraFeed()
        feed.state, feed.stream_id = "live", "one"
        manager._saved[camera.id] = camera
        manager.feeds[camera.id] = feed

    async def appearance_reading(check, feed):
        return AppearanceReading(time.monotonic(), feed.stream_id, jpeg, 0.8, False)

    async def detect(detector, feed, *, frame):
        assert frame.jpeg == jpeg
        person = PersonDetection(box=(0, 0, 10, 10), confidence=0.8)
        return CameraDetections(stream_id=feed.stream_id, width=20, height=20, people=[person])

    async def mock_send(target, incident, evidence):
        assert evidence is None
        delivered.add(target.chat_id)
        if delivered == {"security-test", "manager-test"}:
            both_sent.set()
        return True

    rt.bus.subscribe(lambda e: state.append(e.type))
    monkeypatch.setenv("TELEGRAM_CAMERA_BOT_TOKEN", "test")
    monkeypatch.setenv("TELEGRAM_SECURITY_CHAT_ID", "security-test")
    monkeypatch.setenv("TELEGRAM_MANAGER_CHAT_ID", "manager-test")
    monkeypatch.delenv("TELEGRAM_SUPERVISOR_CHAT_ID", raising=False)
    rt.agent.incidents.camera_notifiers = TelegramNotifier.camera_targets_from_env()
    monkeypatch.setattr(CameraManager, "start", camera_start)
    monkeypatch.setattr(CameraAppearanceCheck, "reading", appearance_reading)
    monkeypatch.setattr(CameraDetector, "detect", detect)
    monkeypatch.setattr(TelegramNotifier, "send", mock_send)

    async def simulate():
        app = create_app(rt)
        async with app.router.lifespan_context(app):
            await asyncio.wait_for(both_sent.wait(), timeout=2)
        report, = rt.store.incidents()
        assert report.camera_id == camera.id and report.checkpoint_id == camera.name
        assert report.status == "open" and report.type == "possible_firearm"
        assert report.notified == ["telegram:security", "telegram:manager"]
        assert report.decision_trace.people_in_trigger_frame == 1
        assert report.decision_trace.matched_duration_s >= report.decision_trace.required_duration_s == 0.02
        assert report.decision_trace.object_threshold == rt.settings["camera_appearance"]["confidence"]
        assert (Path(rt.agent.incidents.evidence_dir) / report.evidence_path).read_bytes() == jpeg
        assert state.count("incident") == 1 and "incident_updated" in state

    asyncio.run(simulate())


def test_supervisor_shares_one_chat_with_other_staff(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CAMERA_BOT_TOKEN", "fake-token")
    for role in ("SUPERVISOR", "SECURITY", "MANAGER"):
        monkeypatch.setenv(f"TELEGRAM_{role}_CHAT_ID", "common-chat")
    target, = TelegramNotifier.camera_targets_from_env()
    assert target.name == "telegram:supervisor+security+manager"
    assert target.camera_roles == ("supervisor", "security", "manager")


@pytest.mark.parametrize("payload", [{"ok": False}, {"ok": "true"}, []])
def test_telegram_200_without_explicit_acceptance_is_not_delivery(camera_report, monkeypatch, payload):
    client_type = httpx.AsyncClient
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_type(transport=transport, **kw))
    assert not asyncio.run(TelegramNotifier("test-token", "example-chat").send(camera_report, None))


def test_operator_records_gunfire_and_actual_contact_without_changing_camera_finding(make_rt, camera_report):
    rt = make_rt()
    rt.store.save_incident(camera_report)
    gunfire = "/api/incidents/CAM-example/report-gunfire"
    police = "/api/incidents/CAM-example/police-contact"
    patrol = camera_report.model_copy(update={"id": "INC-other", "camera_id": None})
    rt.store.save_incident(patrol)
    with TestClient(create_app(rt), base_url="http://localhost", client=("127.0.0.1", 8000)) as client:
        assert client.post(police, json={"contacted": True}).status_code == 409
        assert client.post(gunfire, json={"confirmed": False}).status_code == 422
        assert client.post(gunfire, json={"confirmed": 1}).status_code == 422
        assert client.post(gunfire, json={"confirmed": True}, headers={"Origin": "https://external.example"}).status_code == 403
        assert client.post(gunfire.replace("CAM-example", "INC-other"), json={"confirmed": True}).status_code == 409
        assert rt.store.incident(camera_report.id) == camera_report

        response = client.post(gunfire, json={"confirmed": True})
        assert response.status_code == 200
        reported = response.json()
        assert reported["gunfire_reported_at"] > 0
        assert reported["status"] == "open"
        assert reported["type"] == "possible_firearm"
        assert reported["explanation"] == camera_report.explanation
        assert reported["police_contacted_at"] is None
        assert client.post(gunfire, json={"confirmed": True}).json() == reported

        assert client.post(police, json={"contacted": False}).status_code == 422
        assert client.post(police, json={"contacted": True, "reason": "camera detected shots"}).status_code == 422
        response = client.post(police, json={"contacted": True, "reason": "reported_gunfire"})
        assert response.status_code == 200
        contacted = response.json()
        assert contacted["police_contacted_at"] >= reported["gunfire_reported_at"]
        assert contacted["police_contact_reason"] == "reported_gunfire"
        assert client.post(police, json={"contacted": True, "reason": "immediate_danger"}).json() == contacted
        assert len(rt.bus.history) == 2

    with TestClient(create_app(rt), base_url="http://localhost", client=("192.0.2.1", 8000)) as client:
        assert client.post(gunfire, json={"confirmed": True}).status_code == 403
        assert client.post(police, json={"contacted": True}).status_code == 403
        assert client.get("/api/response/settings").status_code == 403


def test_response_settings_only_expose_validated_number_and_role_readiness(make_rt, monkeypatch):
    rt = make_rt()
    rt.settings["response"] = {"police_phone": " +15550123456 "}
    monkeypatch.delenv("DRONESEC_POLICE_PHONE", raising=False)
    monkeypatch.setenv("TELEGRAM_CAMERA_BOT_TOKEN", "private-test-token")
    monkeypatch.setenv("TELEGRAM_SUPERVISOR_CHAT_ID", "private-chat")
    monkeypatch.delenv("TELEGRAM_SECURITY_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_MANAGER_CHAT_ID", raising=False)
    rt.agent.incidents.camera_notifiers = TelegramNotifier.camera_targets_from_env()
    with TestClient(create_app(rt), base_url="http://localhost", client=("127.0.0.1", 8000)) as client:
        response = client.get("/api/response/settings")
        assert response.status_code == 200
        assert response.json() == {
            "police_phone": "+15550123456",
            "staff": {"supervisor": "ready", "security": "unconfigured", "manager": "unconfigured"},
        }
        monkeypatch.setenv("DRONESEC_POLICE_PHONE", " 0123 ")
        assert client.get("/api/response/settings").json()["police_phone"] == "0123"
        monkeypatch.setenv("DRONESEC_POLICE_PHONE", "123;ext=456")
        rt.agent.incidents.camera_telegram_enabled = False
        response = client.get("/api/response/settings")
        assert response.json() == {
            "police_phone": None,
            "staff": {"supervisor": "disabled", "security": "disabled", "manager": "disabled"},
        }
