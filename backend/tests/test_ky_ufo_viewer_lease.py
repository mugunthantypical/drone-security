import threading
import time

import pytest
from fastapi.testclient import TestClient

from scripts import ky_ufo_viewer as viewer


HEADERS = {"X-KY-Bench": "1"}


class FakeCamera:
    message = "camera"

    def __init__(self):
        self.opened = threading.Event()
        self.reopened = threading.Event()
        self.closed = threading.Event()

    def open(self):
        if self.opened.is_set():
            self.reopened.set()
        self.opened.set()
        return True

    def close(self):
        self.closed.set()

    def read_jpeg(self):
        time.sleep(0.005)
        return b"picture"

    def controller_profile(self):
        return {"state": "unknown"}


def client_for(camera, peer="127.0.0.1"):
    return TestClient(viewer.create_app(camera), base_url="http://localhost", client=(peer, 8000))


def test_camera_closes_before_exclusive_lease_and_reopens_only_for_owner():
    camera = FakeCamera()
    with client_for(camera) as client:
        assert camera.opened.wait(2)
        lease = client.post("/bench/pause", headers=HEADERS)
        assert lease.status_code == 200
        assert camera.closed.is_set() and not camera.reopened.is_set()
        assert "paused" in client.get("/status").json()["message"]
        assert client.get("/video").status_code == 503
        assert client.post("/bench/pause", headers=HEADERS).status_code == 409
        assert client.post("/bench/resume", headers=HEADERS).status_code == 409
        assert client.post("/bench/resume", headers={**HEADERS, "X-KY-Lease": "stale"}).status_code == 409
        assert not camera.reopened.is_set()
        headers = {**HEADERS, "X-KY-Lease": lease.json()["token"]}
        assert client.post("/bench/pause", headers={**HEADERS, "X-KY-Lease": "stale"}).status_code == 409
        assert client.post("/bench/pause", headers=headers).json() == lease.json()
        assert not camera.reopened.is_set()
        assert client.post("/bench/resume", headers=headers).status_code == 200
        assert camera.reopened.wait(2)


def test_expired_lease_automatically_reopens_camera(monkeypatch):
    monkeypatch.setattr(viewer, "BENCH_LEASE_SECONDS", 0.05)
    camera = FakeCamera()
    with client_for(camera) as client:
        assert camera.opened.wait(2)
        lease = client.post("/bench/pause", headers=HEADERS)
        assert lease.status_code == 200
        assert camera.reopened.wait(2)
        assert client.post("/bench/resume", headers={**HEADERS, "X-KY-Lease": lease.json()["token"]}).status_code == 409


@pytest.mark.parametrize(("peer", "headers"), [
    ("127.0.0.1", {}),
    ("127.0.0.1", {**HEADERS, "Origin": "http://localhost"}),
    ("192.168.1.5", HEADERS),
])
def test_only_native_local_client_can_pause(peer, headers):
    camera = FakeCamera()
    with client_for(camera, peer) as client:
        assert camera.opened.wait(2)
        assert client.post("/bench/pause", headers=headers).status_code == 403
        assert not camera.closed.is_set()
