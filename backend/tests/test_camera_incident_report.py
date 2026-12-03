import asyncio

import pytest

from dronesec.incidents.manager import CameraIncidentNotSaved
from dronesec.models import Feedback, FeedbackVerdict, SavedCamera
from dronesec.notify.base import ConsoleNotifier
from dronesec.notify.telegram import TelegramNotifier


def test_report_publishes_before_delivery_and_keeps_review(make_rt, monkeypatch):
    rt = make_rt()
    manager = rt.agent.incidents
    camera = SavedCamera(id="cam-1", name="Lobby camera", ip="192.168.0.91", username="operator")
    jpeg = b"camera evidence bytes"
    deliveries = []

    class LocalConsole(ConsoleNotifier):
        async def send(self, inc, evidence):
            return True

    class StaffNotifier:
        def __init__(self, role, result):
            self.name = f"telegram:{role}"
            self.camera_roles = (role,)
            self.result = result

        async def send(self, inc, evidence):
            assert evidence is None
            deliveries.append(self.name)
            if self.name == "telegram:security":
                assert rt.bus.history[0].data["id"] == inc.id
                assert rt.store.incident(inc.id).status == "open"
                rt.store.acknowledge_incident(inc.id)
                assert rt.store.incident(inc.id).status == "acknowledged"
            else:
                assert rt.store.incident(inc.id).notified == ["console", "telegram:security"]
                assert rt.adapter.apply(Feedback(incident_id=inc.id, verdict=FeedbackVerdict.CONFIRMED)) == []
                rt.store.acknowledge_incident(inc.id)
            return self.result

    async def legacy_delivery(*_args):
        deliveries.append("patrol-telegram")
        raise AssertionError("The patrol destination must not receive camera alerts")

    legacy = TelegramNotifier("test-token", "legacy-chat")
    monkeypatch.setattr(legacy, "send", legacy_delivery)
    manager.notifiers = [legacy, LocalConsole()]
    manager.camera_notifiers = [StaffNotifier("security", True), StaffNotifier("manager", False)]

    incident = asyncio.run(manager.report_camera_incident(camera, jpeg, 2, rt.bus))
    assert 0 < incident.created_at
    assert incident.checkpoint_id == camera.name
    assert incident.camera_id == camera.id
    assert incident.zone == "Fixed camera"
    assert incident.type == "possible_firearm"
    assert "2 people" in incident.explanation
    assert (manager.evidence_dir / incident.evidence_path).read_bytes() == jpeg
    assert deliveries == ["telegram:security", "telegram:manager"]
    assert [event.type for event in rt.bus.history] == ["incident", "incident_updated"]
    assert rt.bus.history[0].data["notified"] == []
    pending = rt.bus.history[0].data["staff_deliveries"]
    assert {role: delivery["status"] for role, delivery in pending.items()} == {
        "supervisor": "unconfigured", "security": "pending", "manager": "pending",
    }
    assert {role: delivery.status for role, delivery in incident.staff_deliveries.items()} == {
        "supervisor": "unconfigured", "security": "accepted", "manager": "failed",
    }
    assert all(delivery.updated_at >= incident.created_at for delivery in incident.staff_deliveries.values())
    assert rt.bus.history[-1].data["notified"] == ["console", "telegram:security"]
    assert rt.bus.history[-1].data["status"] == "confirmed"
    assert rt.store.incident(incident.id) == incident
    assert rt.adapter.apply(Feedback(incident_id=incident.id, verdict=FeedbackVerdict.DISMISSED)) == []
    assert rt.store.incident(incident.id).status == "confirmed"
    assert rt.store.policies() == {}
    assert rt.store.adaptations() == []


def test_evidence_failure_still_saves_and_publishes_report(make_rt, tmp_path):
    rt = make_rt()
    manager = rt.agent.incidents
    manager.evidence_dir = tmp_path / "unavailable"
    camera = SavedCamera(id="cam-2", name="Entry", ip="192.168.0.92", username="operator")

    incident = asyncio.run(manager.report_camera_incident(camera, b"camera evidence bytes", 1, rt.bus))

    assert incident.evidence_path is None
    assert rt.store.incident(incident.id) == incident
    assert [event.type for event in rt.bus.history] == ["incident"]
    assert "one person" in incident.explanation


def test_failed_report_save_cleans_evidence_and_returns_retryable_error(make_rt, monkeypatch):
    rt = make_rt()
    manager = rt.agent.incidents
    camera = SavedCamera(id="cam-3", name="Entry", ip="192.168.0.93", username="operator")

    def save_fails(inc):
        assert (manager.evidence_dir / inc.evidence_path).exists()
        raise OSError("database unavailable")

    monkeypatch.setattr(rt.store, "save_incident", save_fails)

    with pytest.raises(CameraIncidentNotSaved) as excinfo:
        asyncio.run(manager.report_camera_incident(camera, b"camera evidence bytes", 1, rt.bus))

    assert isinstance(excinfo.value.__cause__, OSError)
    assert list(manager.evidence_dir.glob("CAM-*.jpg")) == []
    assert rt.store.incidents() == []
    assert rt.bus.history == []
