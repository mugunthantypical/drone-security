import threading
from contextlib import contextmanager
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from scripts import ky_ufo_viewer as viewer
from test_ky_ufo_viewer_lease import FakeCamera, HEADERS


HOST = "127.0.0.1:5174"
ORIGIN = f"http://{HOST}"
AXES = dict.fromkeys(("throttle", "roll", "pitch", "yaw"), 128)


class FakeLink:
    def __init__(self, camera):
        self.camera = camera
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.inputs = []
        self.fail_on = None

    def open(self):
        assert self.camera.closed.is_set()
        if self.fail_on == "open":
            raise RuntimeError("Drone link unavailable")

    def step(self, keys, travel):
        if self.fail_on == "step":
            raise OSError("Drone link lost")
        with self.lock:
            self.inputs.append((list(keys), travel))
            frames = sum(bool(pressed) for pressed, _ in self.inputs)
        axes = {**AXES, "throttle": 164 if "ArrowUp" in keys else 128}
        return {"frames": frames, "axes": axes, "reply_age_s": 0.1}

    def close(self):
        self.closed.set()


@contextmanager
def running_viewer(peer="127.0.0.1"):
    camera = FakeCamera()
    link = FakeLink(camera)
    app = viewer.create_app(camera, manual_factory=lambda: link)
    with TestClient(app, client=(peer, 43210), base_url=ORIGIN) as client:
        assert camera.opened.wait(2)
        yield client, camera, link


def connect(client, host=HOST, origin=ORIGIN):
    headers = {"Origin": origin} if origin is not None else {}
    return client.websocket_connect(f"ws://{host}/manual", headers=headers)


def expect_denied(session):
    try:
        with session as ws:
            assert ws.receive_json()["type"] == "error"
    except WebSocketDisconnect:
        pass


def next_tick(ws):
    tick = ws.receive_json()
    assert tick["type"] == "tick"
    assert isinstance(tick["seq"], int)
    return tick


@pytest.mark.parametrize(("host", "origin", "peer"), [
    (HOST, None, "127.0.0.1"),
    (HOST, "null", "127.0.0.1"),
    (HOST, "http://other.example", "127.0.0.1"),
    (HOST, "http://127.0.0.1:5555", "127.0.0.1"),
    ("other.example:5174", "http://other.example:5174", "127.0.0.1"),
    (HOST, ORIGIN, "192.168.1.7"),
])
def test_manual_requires_same_origin_and_loopback(host, origin, peer):
    with running_viewer(peer) as (client, camera, link):
        expect_denied(connect(client, host, origin))
        assert not camera.closed.is_set()
        assert not link.inputs


def check_socket(client, origin=ORIGIN, query="check=1"):
    return client.websocket_connect(f"ws://{HOST}/manual?{query}", headers={"Origin": origin})


def test_socket_check_leaves_camera_and_hardware_untouched():
    camera = FakeCamera()
    factory = Mock(side_effect=AssertionError("A connection check opened a hardware link"))
    with TestClient(viewer.create_app(camera, manual_factory=factory),
                    base_url=ORIGIN, client=("127.0.0.1", 43210)) as client:
        assert camera.opened.wait(2)
        assert client.get("/").headers["cache-control"] == "no-store"
        assert client.get("/status").json()["manual_check_available"] is True
        with check_socket(client) as ws:
            assert ws.receive_json() == {"type": "check", "ok": True}
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == 1000
        assert not camera.closed.is_set()
        expect_denied(check_socket(client, origin="http://other.example"))
        expect_denied(check_socket(client, query="check=0"))
        assert client.get("/status").json()["manual"] is None
        factory.assert_not_called()


def test_socket_check_during_bench_lease_preserves_last_session():
    with running_viewer() as (client, camera, link):
        with connect(client) as ws:
            next_tick(ws)
            ws.close()
            assert camera.reopened.wait(2)
        lease = client.post("/bench/pause", headers=HEADERS)
        assert lease.status_code == 200
        previous = client.get("/status").json()["manual"]
        assert previous is not None and not previous["active"]
        with check_socket(client) as ws:
            assert ws.receive_json() == {"type": "check", "ok": True}
        assert client.get("/status").json()["manual"] == previous
        assert client.post("/bench/resume", headers={**HEADERS, "X-KY-Lease": lease.json()["token"]}).status_code == 200
        assert not link.inputs


@pytest.mark.parametrize("host", [HOST, "localhost:5174"])
def test_only_sent_inputs_update_frame_count_and_disconnect_restores_camera(host):
    with running_viewer() as (client, camera, link):
        assert client.get("/status").json()["manual"] is None
        with connect(client, host, f"http://{host}") as ws:
            tick = next_tick(ws)
            assert tick["frames"] == 0 and not link.inputs
            ws.send_json({"seq": tick["seq"], "keys": ["ArrowUp", "KeyD"], "travel": 50})
            following = next_tick(ws)
            assert following["seq"] != tick["seq"] and following["frames"] == 1
            ws.send_json({"seq": following["seq"], "keys": [], "travel": 50})
            assert next_tick(ws)["frames"] == 1
            assert link.inputs == [(["ArrowUp", "KeyD"], 50), ([], 50)]
            assert not camera.reopened.is_set()
            ws.close()
            assert link.closed.wait(2)
            assert camera.reopened.wait(2)
            report = client.get("/status").json()["manual"]
            assert report["active"] is False
            assert report["frames"] == 1 and report["peak_throttle"] == 164
            assert report["last_motion_keys"] == ["ArrowUp", "KeyD"]
            assert "disconnected" in report["reason"].lower()


def test_native_and_browser_controllers_are_mutually_exclusive():
    with running_viewer() as (client, camera, link):
        lease = client.post("/bench/pause", headers=HEADERS)
        assert lease.status_code == 200
        expect_denied(connect(client))
        assert not link.inputs
        headers = {**HEADERS, "X-KY-Lease": lease.json()["token"]}
        assert client.post("/bench/resume", headers=headers).status_code == 200
        assert camera.reopened.wait(2)
        with connect(client) as ws:
            next_tick(ws)
            expect_denied(connect(client))
            assert client.post("/bench/pause", headers=HEADERS).status_code == 409
            assert not link.closed.is_set()


@pytest.mark.parametrize("invalid", [
    {"seq": -1}, {"seq": True}, {"keys": ["takeoff"]}, {"keys": "ArrowUp"}, {"travel": 99},
])
def test_invalid_input_disarms_before_applying_it(invalid):
    with running_viewer() as (client, camera, link):
        with connect(client) as ws:
            tick = next_tick(ws)
            ws.send_json({"seq": tick["seq"], "keys": ["ArrowUp"], "travel": 25, **invalid})
            assert link.closed.wait(2)
            assert not link.inputs
            assert camera.reopened.wait(2)


def test_queued_repeat_cannot_extend_a_hold_using_an_expired_tick():
    with running_viewer() as (client, camera, link):
        with connect(client) as ws:
            tick = next_tick(ws)
            held = {"seq": tick["seq"], "keys": ["ArrowUp"], "travel": 25}
            ws.send_json(held)
            ws.send_json(held)
            assert link.closed.wait(2)
            assert link.inputs == [(["ArrowUp"], 25)]
            assert camera.reopened.wait(2)


def test_silent_browser_cannot_keep_a_previous_arrow_pressed():
    with running_viewer() as (client, camera, link):
        with connect(client) as ws:
            tick = next_tick(ws)
            ws.send_json({"seq": tick["seq"], "keys": ["ArrowUp"], "travel": 25})
            next_tick(ws)
            assert link.closed.wait(2)
            assert link.inputs == [(["ArrowUp"], 25)]
            assert camera.reopened.wait(2)


@pytest.mark.parametrize("failed_stage", ["open", "step"])
def test_link_failure_releases_the_manual_session(failed_stage):
    with running_viewer() as (client, camera, link):
        link.fail_on = failed_stage
        with connect(client) as ws:
            if failed_stage == "step":
                tick = next_tick(ws)
                ws.send_json({"seq": tick["seq"], "keys": ["ArrowUp"], "travel": 25})
            assert link.closed.wait(2)
            assert camera.reopened.wait(2)
        link.fail_on = None
        with connect(client) as ws:
            assert next_tick(ws)["frames"] == 0
