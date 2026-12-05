import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, call
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.models import CameraPosition
from dronesec.vision.cameras import CameraManager
from dronesec.vision.tapo import TapoCameraAccount
from dronesec.vision.tapo_ptz import NS, PanTiltBusy, PanTiltUnavailable, TapoPanTilt


def test_pan_tilt_tool_is_local_and_bounded(make_rt, monkeypatch):
    control = SimpleNamespace(position=AsyncMock(side_effect=[CameraPosition(pan=0, tilt=0),
                                                               CameraPosition(pan=0.2, tilt=-0.1)]),
                              move=AsyncMock(return_value=CameraPosition(pan=0.04, tilt=0)))

    async def start(manager):
        manager.feeds["desk"] = SimpleNamespace(state="live", disconnect=AsyncMock())
        manager.controls["desk"] = control

    monkeypatch.setattr(CameraManager, "start", start)
    with TestClient(create_app(make_rt()), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        path = "/api/cameras/desk/pan-tilt"
        reading = client.get(path)
        assert reading.json() == {"pan": 0, "tilt": 0}
        assert reading.headers["Cache-Control"] == "no-store"
        assert client.get(path).json() == {"pan": 0.2, "tilt": -0.1}
        control.move.assert_not_awaited()
        directions = ("right", "left", "up", "down")
        for direction in directions:
            assert client.post(path, json={"direction": direction}).is_success
        assert client.post(path, json={"direction": "track"}).status_code == 422
        assert client.post(path, json={"direction": "up"}, headers={"Origin": "https://elsewhere.invalid"}).status_code == 403
        assert control.move.await_args_list == [call(direction) for direction in directions]
        control.move.side_effect = PanTiltBusy("Moving")
        assert client.post(path, json={"direction": "up"}).status_code == 409


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_onvif_command_clamps_at_limit_and_stays_on_camera(make_rt, monkeypatch, anyio_backend):
    ctl = TapoPanTilt(TapoCameraAccount(ip="192.168.1.10", username="local", password="example"),
                      **make_rt().settings["camera"]["pan_tilt"])
    with pytest.raises(PanTiltUnavailable):
        ctl._path("http://192.168.1.11:2020/onvif/ptz")
    ctl._service, ctl._token = "/onvif/service", "profile"
    targets = []
    measured = (0.98, -0.3)

    def respond(req):
        assert req.url.host == "192.168.1.10" and req.url.port == 2020
        assert b"PasswordDigest" in req.content and b"example" not in req.content
        root = ET.fromstring(req.content)
        if root.find(".//ptz:GetStatus", NS) is not None:
            pan, tilt = measured
            content = (f'<Status xmlns:tt="{NS["tt"]}"><tt:Position>'
                       f'<tt:PanTilt x="{pan}" y="{tilt}"/></tt:Position></Status>')
        else:
            axes = root.find(".//ptz:AbsoluteMove/ptz:Position/tt:PanTilt", NS)
            targets.append((float(axes.attrib["x"]), float(axes.attrib["y"])))
            content = "<Acknowledged/>"
        return httpx.Response(200, text=content)

    monkeypatch.setattr(ctl, "_client", lambda: httpx.AsyncClient(base_url="http://192.168.1.10:2020",
                                                                  transport=httpx.MockTransport(respond)))
    assert await ctl.position() == CameraPosition(pan=0.98, tilt=-0.3)
    measured = (0.99, -0.3)  # An external operator changed the camera's pose.
    assert await ctl.position() == CameraPosition(pan=0.99, tilt=-0.3)
    assert targets == []
    assert await ctl.move("right") == CameraPosition(pan=1, tilt=-0.3)
    assert await ctl.position() == CameraPosition(pan=0.99, tilt=-0.3)
    measured = (1, -0.3)
    assert await ctl.position() == CameraPosition(pan=1, tilt=-0.3)
    assert targets == [(1, -0.3)]
    with pytest.raises(PanTiltBusy):
        await ctl.move("left")


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_one_manual_step_waits_for_a_position_read(make_rt, monkeypatch, anyio_backend):
    ctl = TapoPanTilt(TapoCameraAccount(ip="192.168.1.10", username="local", password="example"),
                      **make_rt().settings["camera"]["pan_tilt"])
    waiting_read = asyncio.Event()
    release_read = asyncio.Event()
    position = CameraPosition(pan=0.1, tilt=0)

    async def read_position(_client):
        waiting_read.set()
        await release_read.wait()
        return position

    send = AsyncMock()
    monkeypatch.setattr(ctl, "_position", read_position)
    monkeypatch.setattr(ctl, "_call", send)
    tasks = [asyncio.create_task(ctl.position())]
    try:
        await asyncio.wait_for(waiting_read.wait(), timeout=1)
        step = asyncio.create_task(ctl.move("up"))
        tasks.append(step)
        await asyncio.sleep(0)
        assert not step.done()
        with pytest.raises(PanTiltBusy):
            await asyncio.wait_for(ctl.move("down"), timeout=1)
        send.assert_not_awaited()
    finally:
        release_read.set()
        results = await asyncio.gather(*tasks, return_exceptions=True)

    assert results == [position, CameraPosition(pan=0.1, tilt=ctl.tilt_step)]
    send.assert_awaited_once()
    assert send.await_args.args[2] == "ptz:AbsoluteMove"


@pytest.mark.parametrize("interval", [0, 249, 250.5, float("inf"), float("nan"), 2_147_483_648])
def test_camera_position_poll_interval_rejects_invalid_values(make_rt, interval):
    with pytest.raises(ValueError, match="Camera position poll interval"):
        CameraManager(make_rt().store, position_poll_interval_ms=interval)
