"""Authenticated Tapo RTSP substreams opened with low-buffering defaults."""
from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field, SecretStr, field_validator


LAN_NETWORKS = tuple(IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


class TapoCameraLogin(BaseModel):
    ip: IPv4Address
    username: str = Field(min_length=1, max_length=32)

    @field_validator("ip")
    @classmethod
    def local_ip(cls, address: IPv4Address) -> IPv4Address:
        if not any(address in network for network in LAN_NETWORKS):
            raise ValueError("Enter the camera's private IPv4 address.")
        return address


class TapoCameraAccount(TapoCameraLogin):
    password: SecretStr = Field(min_length=1, max_length=32)

    def stream_url(self, stream: Literal["stream1", "stream2"] = "stream2") -> str:
        user = quote(self.username, safe="")
        password = quote(self.password.get_secret_value(), safe="")
        return f"rtsp://{user}:{password}@{self.ip}:554/{stream}"


class TapoCameraSource:
    """Read JPEG frames from any Tapo with the local RTSP substream enabled."""

    def __init__(self, account: TapoCameraAccount, timeout_s: float = 5, decoder_threads: int = 1,
                 prefer_high_resolution: bool = False) -> None:
        self._account = account
        self._timeout_ms = int(timeout_s * 1000)
        self._decoder_threads = decoder_threads
        self._capture: Any = None
        self._prefer_high_resolution = prefer_high_resolution

    def open(self) -> bool:
        import cv2

        streams = ("stream1", "stream2") if self._prefer_high_resolution else ("stream2",)
        for stream in streams:
            self._capture = cv2.VideoCapture(self._account.stream_url(stream), cv2.CAP_FFMPEG, [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, self._timeout_ms,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, self._timeout_ms,
                cv2.CAP_PROP_N_THREADS, self._decoder_threads,
            ])
            if self._capture.isOpened():
                return True
            self.close()
        return False

    def read_jpeg(self) -> bytes | None:
        import cv2

        ok, frame = self._capture.read()
        if not ok:
            return None
        ok, jpeg = cv2.imencode(".jpg", frame)
        return jpeg.tobytes() if ok else None

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
