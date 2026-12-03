import asyncio
import sys
import time
from itertools import count
from types import SimpleNamespace

from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.vision import camera


def test_camera_stream_and_disconnect(make_rt, monkeypatch):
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

    def open_camera(url, backend, options):
        assert url == "rtsp://Camera:example%40password@192.168.1.50:554/stream2"
        assert backend == cv2.CAP_FFMPEG
        assert options == [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
                           cv2.CAP_PROP_N_THREADS, 1]
        return capture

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

    monkeypatch.setitem(sys.modules, "cv2", cv2)
    monkeypatch.setattr(camera.CameraFeed, "mjpeg", two_frames)
    with TestClient(create_app(make_rt()), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/camera/video.mjpg").status_code == 503
        config = {"ip": "192.168.1.50", "username": "Camera", "password": "example@password"}
        response = client.put("/api/camera", json=config, headers={"Origin": "http://localhost:5173"})
        assert response.json() == {"state": "connecting", "message": ""}
        for _ in range(100):
            if client.get("/api/camera").json()["state"] == "live":
                break
            time.sleep(0.01)
        frame = client.get("/api/camera/video.mjpg")
        assert frame.headers["content-type"].startswith("multipart/x-mixed-replace")
        assert b"test-jpeg" in frame.content
        assert frame.content.count(b"Content-Type: image/jpeg") == 2
        assert client.delete("/api/camera").json()["state"] == "disconnected"
        assert capture.released


def test_camera_configuration_is_local_and_redacted(make_rt):
    app = create_app(make_rt())
    with TestClient(app, base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        payload = {"ip": "8.8.8.8", "username": "camera", "password": "example-password"}
        response = client.put("/api/camera", json=payload)
        assert response.status_code == 422
        assert payload["password"] not in response.text
        assert client.get("/api/camera", headers={"Host": "external.example"}).status_code == 403
        assert client.get("/api/camera", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.put("/api/camera", json=payload, headers={"Origin": "http://external.example"}).status_code == 403
    with TestClient(app, base_url="http://localhost:5173", client=("192.168.1.20", 50000)) as client:
        assert client.get("/api/camera").status_code == 403
