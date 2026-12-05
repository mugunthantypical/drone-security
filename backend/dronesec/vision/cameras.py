"""Saved camera settings and independent live feeds."""
from __future__ import annotations

import asyncio
from typing import Annotated
from uuid import uuid4

from pydantic import Field, SecretStr, StringConstraints

from ..models import SavedCamera
from ..notify.camera_voice import CameraSpeaker
from ..storage import camera_secrets
from ..storage.db import Store
from .camera import CameraFeed
from .tapo import TapoCameraAccount, TapoCameraLogin, TapoCameraSource
from .tapo_ptz import TapoPanTilt


class CameraSettings(TapoCameraLogin):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)]
    password: SecretStr | None = Field(default=None, min_length=1, max_length=32)


class CameraManager:
    def __init__(self, store: Store, timeout_s: float = 5, decoder_threads: int = 1,
                 retry_s: float = 3, max_retry_s: float = 30, discovery_s: float = 2,
                 pan_tilt: dict | None = None, voice_window_s: float = 60,
                 speaker_timeout_s: float = 20, position_poll_interval_ms: int = 1000) -> None:
        if not isinstance(position_poll_interval_ms, int) or not 250 <= position_poll_interval_ms <= 2_147_483_647:
            raise ValueError("Camera position poll interval must be a whole number from 250 to 2147483647 ms.")
        self.store = store
        self.discovery_s = discovery_s
        self.position_poll_interval_ms = position_poll_interval_ms
        self._source_options = {"timeout_s": timeout_s, "decoder_threads": decoder_threads}
        self._feed_options = {"retry_s": retry_s, "max_retry_s": max_retry_s}
        self._saved: dict[str, SavedCamera] = {}
        self.feeds: dict[str, CameraFeed] = {}
        self.controls: dict[str, TapoPanTilt] = {}
        self.speakers: dict[str, CameraSpeaker] = {}
        self.voice_window_s = voice_window_s
        self.speaker_timeout_s = speaker_timeout_s
        self._ptz_options = pan_tilt or {}
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        for camera in self.store.cameras():
            self._saved[camera.id] = camera
            await self._start_feed(camera)

    async def close(self) -> None:
        await asyncio.gather(*(speaker.close() for speaker in self.speakers.values()))
        await asyncio.gather(*(feed.disconnect() for feed in self.feeds.values()))

    def list(self) -> list[dict]:
        return [self.status(camera.id) for camera in self._saved.values()]

    def saved_feeds(self) -> list[tuple[SavedCamera, CameraFeed]]:
        return [(camera, feed) for camera in self._saved.values()
                if (feed := self.feeds.get(camera.id)) is not None]

    def status(self, camera_id: str) -> dict:
        return {**self._saved[camera_id].model_dump(), **self.feeds[camera_id].status(),
                "position_poll_interval_ms": self.position_poll_interval_ms}

    async def save(self, settings: CameraSettings, camera_id: str | None = None) -> dict:
        async with self._lock:
            previous = self._saved[camera_id] if camera_id else None
            if any(camera.ip == str(settings.ip) and camera.id != camera_id for camera in self._saved.values()):
                raise ValueError("A camera with that IP is already saved.")
            camera = SavedCamera(id=camera_id or uuid4().hex, name=settings.name, ip=str(settings.ip),
                                 username=settings.username)
            previous_password = await asyncio.to_thread(camera_secrets.get_password, camera.id) if previous else None
            if settings.password is None:
                if previous is None or not previous_password or settings.username != previous.username:
                    raise ValueError("Enter the Camera Account password for this username.")
                password = previous_password
            else:
                password = settings.password.get_secret_value()
                await asyncio.to_thread(camera_secrets.set_password, camera.id, password)
            try:
                self.store.save_camera(camera)
            except Exception:
                if settings.password is not None:
                    await self._restore_password(camera.id, previous_password)
                raise
            self._saved[camera.id] = camera
            await self._start_feed(camera, password)
            return self.status(camera.id)

    async def remove(self, camera_id: str) -> None:
        async with self._lock:
            camera = self._saved[camera_id]
            speaker = self.speakers[camera_id]
            await speaker.close()
            try:
                speaker_password = await asyncio.to_thread(camera_secrets.get_password, speaker.vault_key)
                self.store.remove_camera(camera_id)
                try:
                    if speaker_password:
                        await asyncio.to_thread(camera_secrets.remove_password, speaker.vault_key)
                    await asyncio.to_thread(camera_secrets.remove_password, camera_id)
                except camera_secrets.CameraSecretsUnavailable:
                    self.store.save_camera(camera)
                    if speaker_password:
                        await asyncio.to_thread(camera_secrets.set_password, speaker.vault_key, speaker_password)
                    raise
            except Exception:
                self.speakers[camera_id] = self._new_speaker(camera)
                raise
            await self.feeds[camera_id].disconnect()
            del self._saved[camera_id], self.feeds[camera_id], self.speakers[camera_id]
            self.controls.pop(camera_id, None)

    async def reconnect(self, camera_id: str) -> dict:
        async with self._lock:
            await self._start_feed(self._saved[camera_id])
            return self.status(camera_id)

    def _new_speaker(self, camera: SavedCamera) -> CameraSpeaker:
        login = TapoCameraLogin(ip=camera.ip, username=camera.username)
        return CameraSpeaker(camera.id, login, self.speaker_timeout_s)

    async def _start_feed(self, camera: SavedCamera, password: str | None = None) -> None:
        old = self.speakers.get(camera.id)
        if old is None or old.ip != camera.ip:
            if old is not None:
                await old.close()
            self.speakers[camera.id] = self._new_speaker(camera)
        self.controls.pop(camera.id, None)
        feed = self.feeds.get(camera.id)
        if feed is None:
            feed = self.feeds[camera.id] = CameraFeed(**self._feed_options)
        try:
            if password is None:
                password = await asyncio.to_thread(camera_secrets.get_password, camera.id)
            if not password:
                raise camera_secrets.CameraSecretsUnavailable("Edit this camera to save its Camera Account password.")
        except camera_secrets.CameraSecretsUnavailable as exc:
            await feed.disconnect()
            feed.state, feed.message = "error", str(exc)
            return
        account = TapoCameraAccount(ip=camera.ip, username=camera.username, password=password)
        self.controls[camera.id] = TapoPanTilt(account, **self._ptz_options)
        await feed.connect(TapoCameraSource(account, **self._source_options))

    @staticmethod
    async def _restore_password(camera_id: str, password: str | None) -> None:
        if password is None:
            await asyncio.to_thread(camera_secrets.remove_password, camera_id)
        else:
            await asyncio.to_thread(camera_secrets.set_password, camera_id, password)
