import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, update

from dronesec import runtime
from dronesec.api.app import create_app
from dronesec.models import AuthStatus, Incident, RiskAssessment, SavedCamera, Severity
from dronesec.storage.db import IncidentRow
from dronesec.vision import pipeline, sources


def test_live_api_filters_rows_before_limit_and_keeps_legacy_camera_history(make_rt):
    rt = make_rt()

    def record(incident_id, created_at, *, mission_id="unknown", camera_id=None, source=None):
        rt.store.save_incident(Incident(
            id=incident_id, mission_id=mission_id, created_at=created_at,
            camera_id=camera_id, capture_source=source, checkpoint_id="Example",
            zone="Example", type="possible_firearm", severity=Severity.INCIDENT,
            score=0.0, track_ids=[], explanation="Example evidence.", recommended_action="Review.",
        ))

    rt.store.mission_started("demo", "Demo", "sim")
    rt.store.mission_started("old-drone", "Old drone", "tello")
    rt.store.mission_started("recording", "Recording", "replay")
    record("legacy-camera", 1, camera_id="fixed-1")
    with rt.store.engine.begin() as connection:
        connection.execute(update(IncidentRow).where(IncidentRow.id == "legacy-camera")
                           .values(data=func.json_remove(IncidentRow.data, "$.capture_source")))
    record("new-onboard", 2, source="drone_camera")
    record("legacy-drone", 3, mission_id="old-drone")
    record("legacy-replay", 4, mission_id="recording")
    record("external-video", 5, mission_id="old-drone", source="video_input")
    record("unknown", 6)
    record("blank-camera", 7, camera_id="   ")
    record("contradictory-camera", 8, camera_id="fixed-1", source="scripted_sim")
    for offset in range(60):
        record(f"demo-{offset}", 10 + offset, mission_id="demo", source="scripted_sim")

    with TestClient(create_app(rt)) as client:
        ordinary = client.get("/api/incidents")
        assert ordinary.status_code == 200
        assert len(ordinary.json()) == 50
        assert all(incident["capture_source"] == "scripted_sim" for incident in ordinary.json())

        live = client.get("/api/incidents?live_only=true")
        assert live.status_code == 200
        assert [incident["id"] for incident in live.json()] == ["new-onboard", "legacy-camera"]
        assert live.json()[1]["capture_source"] is None
        assert len(rt.store.incidents(limit=100)) == 68


def test_scripted_mission_and_saved_camera_use_different_capture_sources(make_rt):
    rt = make_rt("intrusion")
    summary = asyncio.run(rt.agent.run_mission(rt.mission()))
    assert summary["incidents"]
    assert all(rt.store.incident(report_id).capture_source == "scripted_sim" for report_id in summary["incidents"])
    assert rt.store.incidents(live_only=True) == []

    camera = SavedCamera(id="lobby", name="Lobby", ip="192.0.2.10", username="test")
    fixed_report = asyncio.run(rt.agent.incidents.report_camera_incident(camera, b"fake frame", 1, rt.bus))
    assert fixed_report.capture_source == "fixed_camera"
    assert rt.store.incidents(live_only=True) == [fixed_report]


@pytest.mark.parametrize(("mode", "video", "capture_source"), [
    ("tello", None, "drone_camera"),
    ("esp32", None, "drone_camera"),
    ("tello", "demo.mp4", "video_input"),
    ("esp32", "rtsp://example.invalid/stream", "video_input"),
    ("replay", "recording.mp4", "video_input"),
    ("replay", "0", "video_input"),
])
def test_runtime_tags_the_selected_patrol_input(make_rt, monkeypatch, tmp_path, mode, video, capture_source):
    fixture = make_rt()
    monkeypatch.setattr(runtime, "make_drone", lambda *_: fixture.agent.drone)
    monkeypatch.setattr(pipeline, "VisionPerception", lambda source, _: SimpleNamespace(source=source))
    monkeypatch.setattr(sources, "VideoSource", lambda path: SimpleNamespace(path=path))
    rt = runtime.build({
        "mode": mode,
        "notify": {},
        "llm": {"enabled": False},
        "storage": {"db_url": f"sqlite:///{tmp_path / 'capture.db'}", "evidence_dir": str(tmp_path)},
    }, video=video)

    source = rt.agent.perception.source
    if video is None:
        assert isinstance(source, sources.DroneSource)
    else:
        assert source.path == video
    assessment = RiskAssessment(
        track_id=1, checkpoint_id="lobby", zone="Lobby", auth=AuthStatus.UNVERIFIED,
        score=80, severity=Severity.INCIDENT, factors=[], explanation="Example.",
        recommended_action="Review.", threshold_incident=75,
    )
    incident = asyncio.run(rt.agent.incidents.raise_incident("new-mission", assessment, None))
    assert rt.store.incident(incident.id).capture_source == capture_source
    assert rt.store.incidents(live_only=True) == ([incident] if capture_source == "drone_camera" else [])
