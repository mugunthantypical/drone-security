"""Two fixed, prerecorded announcements for an operator-started camera exercise."""
from __future__ import annotations

import asyncio
from contextlib import suppress
from pathlib import Path
from uuid import UUID

from ..models import VoiceCue
from ..storage import camera_secrets
from ..vision.tapo import TapoCameraLogin


CLIP_DIR = Path(__file__).with_name("voice_clips")


class SpeakerUnavailable(RuntimeError):
    pass


class SpeakerBusy(RuntimeError):
    pass


def _open_talk(ip: str, password: str):
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        from pytapo import Tapo
        from pytapo.media_stream.talk import Talk
    except ImportError:
        raise SpeakerUnavailable("Install requirements-speaker.txt on the backend to use the camera speaker.") from None
    ffmpeg = get_ffmpeg_exe()
    device = Tapo(ip, "admin", password, cloudPassword=password, retryStok=False, printWarnInformation=False)
    return device, Talk(device), ffmpeg


async def _talk(ip: str, password: str, clip: Path | None) -> None:
    try:
        opening = asyncio.create_task(asyncio.to_thread(_open_talk, ip, password))
        try:
            device, channel, ffmpeg = await asyncio.shield(opening)
        except asyncio.CancelledError:
            # The blocking vendor login can finish after Stop. Release it without sending audio.
            with suppress(Exception):
                device, _, _ = await opening
                await asyncio.to_thread(device.close)
            raise
        try:
            async with channel as talk:
                if clip is not None:
                    await talk.play(str(clip), ffmpeg=ffmpeg)
        finally:
            await asyncio.to_thread(device.close)
    except SpeakerUnavailable:
        raise
    except Exception:
        # Vendor exceptions may include account or device data.
        raise SpeakerUnavailable("The camera could not open or play the talk channel. Check the TP-Link ID password, "
                                 "third-party compatibility in Tapo, and whether Talk is in use.") from None


class CameraSpeaker:
    def __init__(self, camera_id: str, login: TapoCameraLogin, timeout_s: float):
        self.vault_key = f"speaker:{camera_id}"
        self.ip = str(login.ip)
        self.timeout_s = timeout_s
        self._lock = asyncio.Lock()
        self._playback: asyncio.Task | None = None
        self._session: UUID | None = None
        self._closed = False

    async def linked(self) -> bool:
        return bool(await asyncio.to_thread(camera_secrets.get_password, self.vault_key))

    async def _send(self, password: str, clip: Path | None) -> None:
        try:
            await asyncio.wait_for(_talk(self.ip, password, clip), self.timeout_s)
        except asyncio.TimeoutError:
            raise SpeakerUnavailable("The camera speaker timed out.") from None

    def _available(self) -> None:
        if self._closed:
            raise SpeakerUnavailable("The camera connection changed. Reopen its voice test.")
        if self._lock.locked():
            raise SpeakerBusy("The camera speaker is busy.")

    async def link(self, password: str) -> None:
        self._available()
        async with self._lock:
            await self._send(password, None)
            await asyncio.to_thread(camera_secrets.set_password, self.vault_key, password)

    async def play(self, cue: VoiceCue, session: UUID) -> None:
        self._available()
        async with self._lock:
            self._session = session

            async def play_saved():
                password = await asyncio.to_thread(camera_secrets.get_password, self.vault_key)
                if not password:
                    raise SpeakerUnavailable("Connect the camera speaker with your TP-Link ID password first.")
                await self._send(password, CLIP_DIR / f"{cue}.mp3")

            self._playback = asyncio.create_task(play_saved())
            try:
                await self._playback
            except asyncio.CancelledError:
                raise SpeakerBusy("Speaker playback was stopped.") from None
            finally:
                self._playback = self._session = None

    async def stop(self, session: UUID) -> None:
        if self._session == session and self._playback is not None:
            self._playback.cancel()
            await asyncio.gather(self._playback, return_exceptions=True)

    async def close(self) -> None:
        self._closed = True
        if self._session is not None:
            await self.stop(self._session)
        async with self._lock:
            pass  # Finish any in-flight credential save before editing or removing this camera.
