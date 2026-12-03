import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.models import PersonDetection
from dronesec.vision.camera import CameraFeed
from dronesec.vision.camera_drill import CameraDrill
from dronesec.vision.cameras import CameraManager


def drill_for(rt):
    return CameraDrill(rt.agent.risk.registry, rt.settings["vision"]["aruco_dict"], **rt.settings["camera_drill"])


def person(left=0, top=0, right=100, bottom=100):
    return PersonDetection(box=(left, top, right, bottom), confidence=0.9)


def test_drill_checks_badge_clearance_in_the_selected_space(make_rt):
    rt = make_rt()
    drill = drill_for(rt)
    current = [person(), person(100, 0, 200, 100), person(200, 0, 300, 100), person(300, 0, 400, 100)]
    tags = [(8, (10, 10, 20, 20)), (9, (110, 10, 120, 20)), (13, (210, 10, 220, 20)),
            (41, (310, 10, 320, 20)), (18, (420, 10, 430, 20))]
    result = drill.associate_badges(current, tags)
    assert [(b.person_index, b.status.value, b.reason, b.marker_id) for b in result] == [
        (0, "authorized", "allowed", 8),
        (1, "unregistered", "wrong_zone", 9),
        (2, "unregistered", "unknown", 13),
        (3, "unverified", "missing", None),
    ]
    rt.settings["camera_drill"]["zone"] = "public"
    assert drill_for(rt).associate_badges(current, tags)[1].reason == "allowed"
    assert all(b.reason == "missing" for b in drill.associate_badges(current, []))


@pytest.mark.parametrize(("people", "markers"), [
    ([person(), person(50, 0, 150, 100)], [(8, (55, 10, 70, 30))]),  # overlapping people
    ([person()], [(8, (90, 80, 110, 95))]),                         # partially outside
    ([person()], [(8, (10, 10, 20, 20)), (9, (30, 30, 40, 40))]),   # two badges on one box
    ([person(), person(100, 0, 200, 100)], [(8, (10, 10, 20, 20)), (8, (120, 10, 130, 20))]),
])
def test_ambiguous_badges_never_grant_clearance(make_rt, people, markers):
    for row in drill_for(make_rt()).associate_badges(people, markers):
        assert (row.status.value, row.reason, row.marker_id) == ("unverified", "ambiguous", None)


def test_marker_links_and_detections_route_agree(make_rt, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV contrib is optional for the sim test suite")
    rt = make_rt()
    drill = drill_for(rt)
    frame = np.full((220, 660, 3), 255, np.uint8)
    people = [person(0, 0, 220, 220), person(220, 0, 440, 220), person(440, 0, 660, 220)]
    boxes = SimpleNamespace(xyxy=np.array([p.box for p in people]), conf=np.array([p.confidence for p in people]))
    model = SimpleNamespace(predict=lambda *a, **kw: [SimpleNamespace(boxes=boxes)])
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=lambda name: model))
    feed = CameraFeed()
    feed.state, feed.stream_id = "live", "drill-stream"

    async def start(manager):
        manager.feeds["demo"] = feed

    monkeypatch.setattr(CameraManager, "start", start)
    with TestClient(create_app(rt), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        for index, role in enumerate(("staff", "visitor", "prop")):
            response = client.get(f"/api/cameras/drill/markers/{role}.png")
            assert response.status_code == 200 and response.headers["content-type"] == "image/png"
            image = cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)
            tile = cv2.resize(image, (120, 120), interpolation=cv2.INTER_NEAREST)
            left = index * 220 + 50
            frame[50:170, left:left + 120] = tile
        assert client.get("/api/cameras/drill/markers/other.png").status_code == 422
        assert client.get("/api/cameras/drill/markers/staff.png", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        ok, jpeg = cv2.imencode(".jpg", frame)
        assert ok
        feed.jpeg = jpeg.tobytes()
        url = "/api/cameras/demo/detections"
        assert "drill" not in client.get(url).json()
        seen = client.get(url, params={"drill": "true"}).json()["drill"]
        assert seen["zone"] == "server_room" and seen["prop_visible"]
        assert [(b["marker_id"], b["reason"]) for b in seen["badges"]] == [(8, "allowed"), (9, "wrong_zone"), (None, "missing")]
    remaining_prop = drill.assess(frame, [])
    assert remaining_prop.prop_visible and remaining_prop.badges == []
    frame[:, 440:] = 255
    assert drill.assess(frame, people).prop_visible is False


def test_older_settings_can_run_without_optional_drill(make_rt):
    rt = make_rt()
    rt.settings.pop("camera_drill")
    with TestClient(create_app(rt), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/cameras").status_code == 200
        assert client.get("/api/cameras/drill/markers/prop.png").status_code == 503
