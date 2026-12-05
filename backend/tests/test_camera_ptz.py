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
    control = SimpleNamespace(position=AsyncMock(return_value=CameraPosition(pan=0, tilt=0)),
                              move=AsyncMock(return_value=CameraPosition(pan=0.04, tilt=0)))

    async def start(manager):
        manager.feeds["desk"] = SimpleNamespace(state="live", disconnect=AsyncMock())
        manager.controls["desk"] = control

    monkeypatch.setattr(CameraManager, "start", start)
    with TestClient(create_app(make_rt()), base_url="http://localhost:5173", client=("127.0.0.1", 50000)) as client:
        path = "/api/cameras/desk/pan-tilt"
        assert client.get(path).json()["pan"] == 0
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

    def respond(req):
        assert req.url.host == "192.168.1.10" and req.url.port == 2020
        assert b"PasswordDigest" in req.content and b"example" not in req.content
        root = ET.fromstring(req.content)
        if root.find(".//ptz:GetStatus", NS) is not None:
            content = f'<Status xmlns:tt="{NS["tt"]}"><tt:Position><tt:PanTilt x=".99" y="-.3"/></tt:Position></Status>'
        else:
            axes = root.find(".//ptz:AbsoluteMove/ptz:Position/tt:PanTilt", NS)
            targets.append((float(axes.attrib["x"]), float(axes.attrib["y"])))
            content = "<Acknowledged/>"
        return httpx.Response(200, text=content)

    monkeypatch.setattr(ctl, "_client", lambda: httpx.AsyncClient(base_url="http://192.168.1.10:2020",
                                                                  transport=httpx.MockTransport(respond)))
    assert await ctl.move("right") == CameraPosition(pan=1, tilt=-0.3)
    assert targets == [(1, -0.3)]
    with pytest.raises(PanTiltBusy):
        await ctl.move("left")
