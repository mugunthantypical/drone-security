import asyncio
import sys
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from dronesec.api.app import create_app
from dronesec.models import SavedCamera
from dronesec.notify import camera_voice
from dronesec.storage import camera_secrets
from dronesec.vision import cameras
from dronesec.vision.tapo import TapoCameraLogin


def test_voice_clips_and_speaker_setup(make_rt, monkeypatch):
    rt = make_rt()
    cam = SavedCamera(id="entrance", name="Entrance", ip="192.168.1.70", username="cam")
    rt.store.save_camera(cam)
    vault = {cam.id: "rtsp-test-login"}
    monkeypatch.setattr(camera_secrets, "get_password", vault.get)
    monkeypatch.setattr(camera_secrets, "set_password", vault.__setitem__)
    monkeypatch.setattr(camera_secrets, "remove_password", lambda key: vault.pop(key, None))
    played = []

    async def connect(_feed, _source):
        pass

    async def talk(ip, password, clip):
        if password != "speaker-test-login":
            raise camera_voice.SpeakerUnavailable("Camera declined the login.")
        played.append((ip, clip.name if clip else None))

    monkeypatch.setattr(cameras.CameraFeed, "connect", connect)
    monkeypatch.setattr(camera_voice, "_talk", talk)
    base = "/api/cameras/entrance/speaker"
    session = {"session": str(uuid4())}
    with TestClient(create_app(rt), base_url="http://localhost", client=("127.0.0.1", 5000)) as client:
        for cue in ("entry", "bubble_gun"):
            clip = client.get(f"/api/cameras/voice/clips/{cue}")
            assert clip.status_code == 200 and clip.headers["content-type"] == "audio/mpeg"
            assert len(clip.content) > 1000
        assert client.get("/api/cameras/voice/clips/other").status_code == 422
        assert client.get(base).json() == {"linked": False, "window_s": 60}
        assert client.post(f"{base}/play/entry", params=session).status_code == 503
        assert client.post(f"{base}/link", json={"password": "private-test-value"}).status_code == 503
        assert client.post(f"{base}/link", content="invalid-json").status_code == 422
        assert vault == {cam.id: "rtsp-test-login"}
        assert client.post(f"{base}/link", json={"password": "speaker-test-login"}).status_code == 204
        assert client.get(base).json()["linked"] is True
        for cue in ("entry", "bubble_gun"):
            assert client.post(f"{base}/play/{cue}", params=session).status_code == 204
        assert played == [(cam.ip, None), (cam.ip, "entry.mp3"), (cam.ip, "bubble_gun.mp3")]
        assert client.post(f"{base}/play/entry", params=session, headers={"Origin": "https://example.com"}).status_code == 403

    with TestClient(create_app(rt), base_url="http://localhost", client=("127.0.0.1", 5000)) as client:
        assert client.get(base).json()["linked"]
        assert client.delete("/api/cameras/entrance").status_code == 204
        assert not vault and client.get(base).status_code == 404


def test_overlapping_camera_playback_and_scoped_stop(monkeypatch):
    async def run():
        started, finished = asyncio.Event(), asyncio.Event()

        async def talk(_ip, _password, _clip):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                finished.set()

        monkeypatch.setattr(camera_voice, "_talk", talk)
        monkeypatch.setattr(camera_secrets, "get_password", lambda _: "speaker-test-login")
        speaker = camera_voice.CameraSpeaker("entrance", TapoCameraLogin(ip="192.168.1.70", username="cam"), 5)
        owner = uuid4()
        task = asyncio.create_task(speaker.play("entry", owner))
        await asyncio.wait_for(started.wait(), 1)
        with pytest.raises(camera_voice.SpeakerBusy):
            await speaker.play("bubble_gun", uuid4())
        await speaker.stop(uuid4())
        assert not finished.is_set()
        await speaker.stop(owner)
        with pytest.raises(camera_voice.SpeakerBusy):
            await task
        assert finished.is_set()
        await speaker.close()
        with pytest.raises(camera_voice.SpeakerUnavailable):
            await speaker.play("entry", uuid4())

    asyncio.run(run())


def test_talk_uses_fixed_file_and_closes_vendor_session(monkeypatch):
    calls = []

    class Device:
        def __init__(self, ip, user, password, **kwargs):
            assert (ip, user, kwargs["cloudPassword"]) == ("192.168.1.70", "admin", password)

        def close(self):
            calls.append("device closed")

    class Talk:
        def __init__(self, device):
            assert isinstance(device, Device)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            calls.append("talk closed")

        async def play(self, source, *, ffmpeg):
            calls.append((source, ffmpeg))

    monkeypatch.setitem(sys.modules, "pytapo", SimpleNamespace(Tapo=Device))
    monkeypatch.setitem(sys.modules, "pytapo.media_stream.talk", SimpleNamespace(Talk=Talk))
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", SimpleNamespace(get_ffmpeg_exe=lambda: "ffmpeg"))
    clip = camera_voice.CLIP_DIR / "entry.mp3"
    asyncio.run(camera_voice._talk("192.168.1.70", "speaker-test-login", clip))
    assert calls == [(str(clip), "ffmpeg"), "talk closed", "device closed"]


def test_stop_during_vendor_login_closes_late_connection(monkeypatch):
    async def run():
        started, release, closed = threading.Event(), threading.Event(), threading.Event()

        def open_slowly(_ip, _password):
            started.set()
            assert release.wait(2)
            return SimpleNamespace(close=closed.set), None, "ffmpeg"

        monkeypatch.setattr(camera_voice, "_open_talk", open_slowly)
        task = asyncio.create_task(camera_voice._talk("192.168.1.70", "speaker-test-login", None))
        assert await asyncio.to_thread(started.wait, 2)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed.is_set()

    asyncio.run(run())
