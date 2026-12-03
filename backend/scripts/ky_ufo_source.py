"""Windows camera source for the KY UFO RTSP variant."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import threading
import time


SSID = "FLOW-UFO-303570"
HOST = "192.168.1.1"
RTSP_URL = f"rtsp://{HOST}:7070/webcam"
HEARTBEAT = b"\x01\x01"
VIDEO_PEER = (HOST, 7099)
# Positive IDs reported for the KY UFO app, excluding aliases specific to RC UFO.
# https://github.com/marshallrichards/turbodrone/blob/master/docs/research/cooingdv.md#variant-detection
KY_GL_IDS = frozenset(range(90, 102)) | {103}
KY_TC_IDS = frozenset({5, 9, 12, 19, 20, 21, 23, 24, 31, 45, 51, 63, 64, 65, 66, 67, 72})


def _windows_output(*command: str) -> str:
    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace", timeout=5,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise ValueError(f"Windows could not report the camera network with {command[0]}.")
    return result.stdout


def camera_local_address() -> str:
    """Require the exact drone SSID and the actual OS route on that adapter."""
    if os.name != "nt":
        raise ValueError("This viewer checks the drone connection through Windows Wi-Fi.")
    interfaces = _windows_output("netsh", "wlan", "show", "interfaces")
    adapter = ""
    for line in interfaces.splitlines():
        field, _, value = line.strip().partition(":")
        if field.strip() == "Name":
            adapter = value.strip()
        elif field.strip() == "SSID" and value.strip() == SSID and adapter:
            break
    else:
        raise ValueError(f"Waiting for Windows Wi-Fi to connect to {SSID}.")

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as routing:
        routing.connect((HOST, 7070))  # Select a local route without sending a datagram.
        address = routing.getsockname()[0]
    if not address.startswith("192.168.1."):
        raise ValueError(f"{SSID} is connected, but the route to {HOST} uses {address}.")

    # A second adapter can have an overlapping subnet. Check that Windows
    # actually selected an address assigned to the adapter displaying this SSID.
    selected = False
    for line in _windows_output("ipconfig").splitlines():
        if line and not line[0].isspace():
            selected = line.rstrip().endswith(f" {adapter}:")
        elif selected and "IPv4" in line and re.search(rf"\b{re.escape(address)}\b", line):
            return address
    raise ValueError(f"Windows routes {HOST} through {address} on a different adapter.")


class KyUfoCameraSource:
    """Sequential capture API for a dedicated process with its own FFmpeg options."""

    def __init__(self):
        self.message = f"Waiting for Windows Wi-Fi to connect to {SSID}."
        self._capture = None
        self._socket = None
        self._thread = None
        self._stop = threading.Event()
        self._heartbeat_failed = threading.Event()
        self._next_transport = "tcp"
        self._route = ""
        self._profile_lock = threading.Lock()
        self._id_counts: dict[int, int] = {}
        self._last_unknown_id: int | None = None

    def _observe_status(self, data: bytes, sender: tuple[str, int]) -> None:
        if not data or sender != VIDEO_PEER:
            return
        identifier = data[0]
        with self._profile_lock:
            if identifier in KY_GL_IDS or identifier in KY_TC_IDS:
                self._id_counts[identifier] = min(self._id_counts.get(identifier, 0) + 1, 2)
            else:
                self._last_unknown_id = identifier

    def controller_profile(self) -> dict:
        """Evidence from this viewer process. This result never authorizes flight."""
        with self._profile_lock:
            ids = sorted(self._id_counts)
            family = None
            state = "unknown"
            if len(ids) > 1:
                state = "ambiguous"
            elif ids:
                state = "candidate"
                if self._id_counts[ids[0]] >= 2:
                    state = "identified"
                    family = "GL" if ids[0] in KY_GL_IDS else "TC"
            return {"state": state, "family": family, "observed_ids": ids,
                    "last_unknown_id": self._last_unknown_id}

    def _keep_video_alive(self):
        while not self._stop.is_set():
            deadline = time.monotonic() + 1
            while not self._stop.is_set() and time.monotonic() < deadline:
                try:
                    data, sender = self._socket.recvfrom(1024)
                except OSError:
                    # A missing reply or a receive-side ICMP error does not invalidate video.
                    break
                self._observe_status(data, sender)
            if self._stop.wait(max(0, deadline - time.monotonic())):
                break
            try:
                self._socket.sendto(HEARTBEAT, VIDEO_PEER)
            except OSError:
                self._heartbeat_failed.set()
                return

    def open(self) -> bool:
        self.close()
        try:
            address = camera_local_address()
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            self.message = str(exc)
            return False
        try:
            import cv2
        except ImportError:
            self.message = "OpenCV is missing. Run the viewer with the backend camera environment."
            return False

        transport = self._next_transport
        self._next_transport = "udp" if transport == "tcp" else "tcp"
        self._route = f"{address} to {HOST}:7070 over {transport.upper()}"
        self.message = f"Opening camera video ({self._route})."
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._socket.bind((address, 0))
            self._socket.settimeout(0.1)
            self._socket.sendto(HEARTBEAT, VIDEO_PEER)
            self._stop.clear()
            self._heartbeat_failed.clear()
            self._thread = threading.Thread(target=self._keep_video_alive, name="ky-ufo-video-heartbeat")
            self._thread.start()
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{transport}|localaddr;{address}"
            self._capture = cv2.VideoCapture(RTSP_URL, cv2.CAP_FFMPEG, [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 4000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, 2000,
            ])
            if self._capture.isOpened():
                self.message = f"Waiting for the first camera frame ({self._route})."
                return True
            self.message = f"Camera RTSP did not open ({self._route})."
        except (cv2.error, OSError) as exc:
            self.message = f"Could not open camera video ({self._route}): {exc}"
        self.close()
        return False

    def read_jpeg(self) -> bytes | None:
        if self._capture is None:
            return None
        import cv2

        try:
            if not self._heartbeat_failed.is_set():
                ok, frame = self._capture.read()
                if ok and frame is not None:
                    ok, jpeg = cv2.imencode(".jpg", frame)
                    if ok:
                        self.message = f"Receiving camera frames ({self._route})."
                        return jpeg.tobytes()
            self.message = f"No camera frame received ({self._route})."
        except (cv2.error, OSError) as exc:
            self.message = f"Camera read failed ({self._route}): {exc}"
        self.close()
        return None

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        if self._capture is not None:
            self._capture.release()
            self._capture = None
