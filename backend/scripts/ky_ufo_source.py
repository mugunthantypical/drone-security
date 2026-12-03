"""Windows camera source for the KY UFO RTSP variant."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import threading


SSID = "FLOW-UFO-303570"
HOST = "192.168.1.1"
RTSP_URL = f"rtsp://{HOST}:7070/webcam"
HEARTBEAT = b"\x01\x01"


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

    def _keep_video_alive(self):
        while not self._stop.wait(1):
            try:
                self._socket.sendto(HEARTBEAT, (HOST, 7099))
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
            self._socket.settimeout(0.5)
            self._socket.sendto(HEARTBEAT, (HOST, 7099))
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
