import asyncio
import sys
import time
from itertools import count
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.models import CameraDetections, PersonDetection
from dronesec.storage import camera_secrets
from dronesec.vision import camera, cameras
from dronesec.vision.camera_detection import CameraDetector


@pytest.fixture
def password_vault(monkeypatch):
    saved = {}
    monkeypatch.setattr(camera_secrets, "get_password", saved.get)
    monkeypatch.setattr(camera_secrets, "set_password", saved.__setitem__)
    monkeypatch.setattr(camera_secrets, "remove_password", lambda camera_id: saved.pop(camera_id, None))
    return saved


def wait_for_camera(client, camera_id, state):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        camera = next(item for item in client.get("/api/cameras").json() if item["id"] == camera_id)
        if camera["state"] == state:
            return camera
        time.sleep(0.01)
    pytest.fail(f"Camera did not become {state}: {camera}")


def test_camera_stream_and_remove(make_rt, monkeypatch, password_vault):
    frame_numbers = count()

    class Capture:
        released = False

        def isOpened(self):
            return True

        def read(self):
            time.sleep(0.01)
            return True, f"test-jpeg-{next(frame_numbers)}".encode()

        def release(self):
            self.released = True

    capture = Capture()
    main_stream = Capture()
    main_stream.isOpened = lambda: False

    def open_camera(url, backend, options):
        stream_url = "rtsp://Camera:example%40password@192.168.1.50:554/"
        assert url in (stream_url + "stream1", stream_url + "stream2")
        assert backend == cv2.CAP_FFMPEG
        assert options == [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
                           cv2.CAP_PROP_N_THREADS, 1]
        return main_stream if url.endswith("/stream1") else capture

    def encode_frame(extension, frame):
        assert extension == ".jpg"
        return True, memoryview(frame)

    cv2 = SimpleNamespace(VideoCapture=open_camera, imencode=encode_frame, CAP_FFMPEG=1900,
                          CAP_PROP_OPEN_TIMEOUT_MSEC=53, CAP_PROP_READ_TIMEOUT_MSEC=54, CAP_PROP_N_THREADS=70)

    # Bound the stream so TestClient can buffer the multipart response to completion.
    stream = camera.CameraFeed.mjpeg

    async def two_frames(feed):
        frames = stream(feed)
        try:
            yield await anext(frames)
            yield await asyncio.wait_for(anext(frames), timeout=1)
        finally:
            await frames.aclose()

    def predict(_detector, history, jpeg, frame_time, drill):
        assert jpeg.startswith(b"test-jpeg-")
        assert frame_time > 0
        return CameraDetections(stream_id=history.stream_id, width=640, height=360,
                                people=[PersonDetection(box=(25, 45, 90, 180), confidence=0.92)])

    monkeypatch.setitem(sys.modules, "cv2", cv2)
    monkeypatch.setattr(camera.CameraFeed, "mjpeg", two_frames)
    monkeypatch.setattr(CameraDetector, "_predict", predict)
    with TestClient(create_app(make_rt()), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/cameras/missing/video.mjpg").status_code == 404
        config = {"name": "Entrance", "ip": "192.168.1.50", "username": "Camera", "password": "example@password"}
        response = client.post("/api/cameras", json=config, headers={"Origin": "http://localhost:5173"})
        assert response.status_code == 201
        camera_id = response.json()["id"]
        assert config["password"] not in response.text
        assert password_vault[camera_id] == config["password"]
        live = wait_for_camera(client, camera_id, "live")
        assert main_stream.released
        assert client.get(f"/api/cameras/{camera_id}/detections").json() == {
            "stream_id": live["stream_id"], "width": 640, "height": 360,
            "people": [{"box": [25, 45, 90, 180], "confidence": 0.92}],
        }
        frame = client.get(f"/api/cameras/{camera_id}/video.mjpg")
        assert frame.headers["content-type"].startswith("multipart/x-mixed-replace")
        assert b"test-jpeg" in frame.content
        assert frame.content.count(b"Content-Type: image/jpeg") == 2
        assert client.delete(f"/api/cameras/{camera_id}").status_code == 204
        assert client.get("/api/cameras").json() == []
        assert capture.released
        assert camera_id not in password_vault


def test_camera_configuration_is_local_and_redacted(make_rt):
    app = create_app(make_rt())
    with TestClient(app, base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        payload = {"name": "Entrance", "ip": "8.8.8.8", "username": "camera", "password": "example-password"}
        response = client.post("/api/cameras", json=payload)
        assert response.status_code == 422
        assert payload["password"] not in response.text
        assert client.get("/api/cameras", headers={"Host": "external.example"}).status_code == 403
        assert client.get("/api/cameras", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.post("/api/cameras", json=payload, headers={"Origin": "http://external.example"}).status_code == 403
    with TestClient(app, base_url="http://localhost:5173", client=("192.168.1.20", 50000)) as client:
        assert client.get("/api/cameras").status_code == 403


def test_saved_cameras_reconnect_independently_and_restore(make_rt, monkeypatch, password_vault):
    active_ips = {"192.168.1.50", "192.168.1.51", "192.168.1.80"}
    expected = {"192.168.1.50": "door-pass", "192.168.1.51": "desk-pass", "192.168.1.80": "door-pass"}

    class Source:
        def __init__(self, account, **_options):
            self.ip = str(account.ip)
            assert account.password.get_secret_value() == expected[self.ip]

        def open(self):
            return self.ip in active_ips

        def read_jpeg(self):
            time.sleep(0.01)
            return bytes(self.ip, "ascii") if self.ip in active_ips else None

        def close(self):
            pass

    monkeypatch.setattr(cameras, "TapoCameraSource", Source)
    rt = make_rt()
    rt.settings["camera"].update(retry_s=0.05, max_retry_s=0.1)
    options = {"base_url": "http://localhost:5173", "client": ("127.0.0.1", 50000)}
    with TestClient(create_app(rt), **options) as client:
        door = client.post("/api/cameras", json={"name": "Door", "ip": "192.168.1.50", "username": "Door", "password": "door-pass"}).json()
        desk = client.post("/api/cameras", json={"name": "Desk", "ip": "192.168.1.51", "username": "Desk", "password": "desk-pass"}).json()
        first_stream = wait_for_camera(client, door["id"], "live")["stream_id"]
        desk_stream = wait_for_camera(client, desk["id"], "live")["stream_id"]
        active_ips.remove(door["ip"])
        wait_for_camera(client, door["id"], "offline")
        assert wait_for_camera(client, desk["id"], "live")["stream_id"] == desk_stream
        active_ips.add(door["ip"])
        assert wait_for_camera(client, door["id"], "live")["stream_id"] != first_stream
        updated = client.put(f"/api/cameras/{door['id']}", json={"name": "Door", "ip": "192.168.1.80", "username": "Door"})
        assert updated.status_code == 200
        assert password_vault[door["id"]] == "door-pass"
        assert wait_for_camera(client, door["id"], "live")["ip"] == "192.168.1.80"
    with TestClient(create_app(rt), **options) as client:
        assert wait_for_camera(client, door["id"], "live")["ip"] == "192.168.1.80"
        wait_for_camera(client, desk["id"], "live")


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_weak_person_box_requires_recent_evidence_on_the_same_feed(make_rt, monkeypatch, anyio_backend):
    detector = CameraDetector(**make_rt().settings["camera_detection"])
    strong = PersonDetection(box=(10, 10, 110, 190), confidence=0.78)
    weak = PersonDetection(box=(15, 12, 113, 187), confidence=0.34)
    elsewhere = PersonDetection(box=(140, 10, 240, 190), confidence=0.40)
    duplicate = PersonDetection(box=(17, 16, 108, 183), confidence=0.31)
    samples = {b"strong": [strong], b"weak": [weak, elsewhere, duplicate], b"empty": []}

    def predict(history, jpeg, timestamp, drill):
        people = history.select(samples[jpeg], timestamp, detector.confidence,
                                detector.continuation_s, detector.match_iou)
        return CameraDetections(stream_id=history.stream_id, width=320, height=240, people=people)

    monkeypatch.setattr(detector, "_predict", predict)
    door, desk = camera.CameraFeed(), camera.CameraFeed()
    door.state = desk.state = "live"
    door.stream_id, desk.stream_id = "door", "desk"

    async def observe(feed, frame, timestamp):
        feed.jpeg, feed.frame_time = frame, timestamp
        return (await detector.detect(feed)).people

    assert await observe(door, b"weak", 10) == []
    assert await observe(door, b"strong", 10.1) == [strong]
    assert await observe(door, b"empty", 10.2) == []
    assert await observe(door, b"weak", 10.3) == [weak]
    assert await observe(desk, b"weak", 10.4) == []
    assert await observe(door, b"weak", 11.1) == []
    assert await observe(door, b"strong", 11.2) == [strong]
    door.stream_id = "door-reconnected"
    assert await observe(door, b"weak", 11.3) == []


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_arrival_cue_fades_and_rearms_after_absence(make_rt, monkeypatch, anyio_backend):
    detector = CameraDetector(**make_rt().settings["camera_detection"])
    person = PersonDetection(box=(1, 1, 20, 30), confidence=0.8)
    feed = camera.CameraFeed()
    feed.state, feed.stream_id = "live", "door"

    def predict(history, jpeg, timestamp, drill):
        return CameraDetections(stream_id=history.stream_id, width=50, height=50, people=[person] * int(jpeg))

    monkeypatch.setattr(detector, "_predict", predict)

    async def sample(count, when):
        feed.jpeg, feed.frame_time = str(count).encode(), when
        return (await detector.detect(feed, activity=True)).arrival

    assert (await sample(1, 10)).already_in_view
    assert (await detector.detect(feed)).arrival is None  # Legacy callers keep their original response.
    assert (await sample(2, 10.3)).model_dump() == {"count": 1, "already_in_view": False}
    assert await sample(1, 11.8)
    assert await sample(2, 12.2)
    assert await sample(2, 13) is None  # A short missed detection did not restart the label timer.
    assert await sample(0, 14) is None
    assert await sample(0, 15) is None
    assert (await sample(1, 15.2)).model_dump() == {"count": 1, "already_in_view": False}
    feed.stream_id = "reconnected"
    assert (await sample(2, 15.3)).model_dump() == {"count": 2, "already_in_view": True}
