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
NATIVE_HOST = "192.168.169.1"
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


def configured_wifi_ssids() -> tuple[str, ...]:
    from dronesec.config import load_yaml

    camera = load_yaml("settings.yaml").get("ky_ufo_camera", {})
    return tuple(camera.get("wifi_ssids", (SSID,)))


def drone_network() -> tuple[str, str, str]:
    """Return the Wi-Fi adapter, its selected IPv4 address and the drone gateway."""
    if os.name != "nt":
        raise ValueError("This viewer checks the drone connection through Windows Wi-Fi.")
    interfaces = _windows_output("netsh", "wlan", "show", "interfaces")
    ssids = configured_wifi_ssids()
    adapter = ""
    matches = []
    for line in interfaces.splitlines():
        field, _, value = line.strip().partition(":")
        if field.strip() == "Name":
            adapter = value.strip()
        elif field.strip() == "SSID" and value.strip() in ssids and adapter:
            matches.append((adapter, value.strip()))
    if not matches:
        raise ValueError(f"Waiting for Windows Wi-Fi to connect to {' or '.join(ssids)}.")
    if len(matches) > 1:
        raise ValueError("More than one configured KY UFO network is connected. Disconnect the other drone.")
    adapter, ssid = matches[0]

    addresses = []
    gateways = []
    on_adapter = reading_gateway = False
    for line in _windows_output("ipconfig").splitlines():
        if line and not line[0].isspace():
            on_adapter = line.rstrip().endswith(f" {adapter}:")
            reading_gateway = False
        elif on_adapter:
            label, separator, _ = line.strip().partition(": ")
            found = re.findall(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", line)
            if "IPv4" in label and separator:
                addresses.extend(found)
            if "Default Gateway" in label:
                reading_gateway = True
                gateways.extend(found)
            elif reading_gateway and not separator:
                gateways.extend(found)
            else:
                reading_gateway = False

    # Some aircraft omit the gateway in DHCP. Their assigned /24 still
    # identifies a candidate, and the OS must select the same Wi-Fi adapter.
    advertised = set(gateways) - {"0.0.0.0"}
    candidates = [gateway for gateway in (HOST, NATIVE_HOST) if gateway in advertised or (
        not advertised and any(address.rsplit(".", 1)[0] == gateway.rsplit(".", 1)[0] for address in addresses)
    )]
    if len(candidates) != 1:
        raise ValueError(f"{ssid} is on {adapter}, but Windows has no unambiguous KY UFO IPv4 route.")
    gateway = candidates[0]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as routing:
        routing.connect((gateway, 7099 if gateway == HOST else 8800))
        address = routing.getsockname()[0]
    if (address not in addresses or address == gateway
            or address.rsplit(".", 1)[0] != gateway.rsplit(".", 1)[0]):
        raise ValueError(f"Windows routes {gateway} through {address} on a different adapter or subnet.")
    return adapter, address, gateway


def camera_local_address() -> str:
    _, address, gateway = drone_network()
    if gateway != HOST:
        raise ValueError(f"Gateway {gateway} uses the native camera protocol. This viewer uses RTSP at {HOST}.")
    return address


class KyUfoCameraSource:
    """Sequential capture API for a dedicated process with its own FFmpeg options."""

    def __init__(self, *, external_keepalive: bool = False):
        self.message = "Waiting for Windows Wi-Fi to connect to a configured KY UFO network."
        self._external_keepalive = external_keepalive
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
            if not self._external_keepalive:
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

    def read_frame(self):
        if self._capture is None:
            return None
        import cv2

        try:
            if not self._heartbeat_failed.is_set():
                ok, frame = self._capture.read()
                if ok and frame is not None:
                    self.message = f"Receiving camera frames ({self._route})."
                    return frame
            self.message = f"No camera frame received ({self._route})."
        except (cv2.error, OSError) as exc:
            self.message = f"Camera read failed ({self._route}): {exc}"
        self.close()
        return None

    def read_jpeg(self) -> bytes | None:
        frame = self.read_frame()
        if frame is None:
            return None
        import cv2

        try:
            ok, jpeg = cv2.imencode(".jpg", frame)
            if ok:
                return jpeg.tobytes()
        except cv2.error as exc:
            self.message = f"Camera encoding failed ({self._route}): {exc}"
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
