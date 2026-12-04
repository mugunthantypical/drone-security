"""One operator-initiated, propeller-free KY UFO motor check on Windows."""
from __future__ import annotations

from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import socket
import sys
import time
from pathlib import Path

from scripts.ky_ufo_keys import ConsoleUpKey
from scripts.ky_ufo_source import HEARTBEAT, VIDEO_PEER, camera_local_address


GL_FIXED_HEIGHT = 0x02  # KY UFO sets this bit in the second GL flag byte.


def gl_encoder_model():
    # The upstream adapter constructor starts networking. Use its encoder alone
    # so only the socket bound to the verified Wi-Fi interface can transmit.
    upstream = Path(__file__).resolve().parents[3] / "turbodrone" / "backend"
    if not (upstream / "protocols/cooingdv_rc_protocol_adapter.py").is_file():
        raise RuntimeError("Install the pinned TurboDrone checkout beside drone-security first.")
    sys.path.insert(0, str(upstream))
    from models.cooingdv_rc import CooingdvRcModel
    from protocols.cooingdv_rc_protocol_adapter import CooingdvRcProtocolAdapter

    class Encoder(CooingdvRcProtocolAdapter):
        def __init__(self):
            self._variant_override = self.DEVICE_GL

        def _build_gl_flags(self, model):
            flags1, flags2 = super()._build_gl_flags(model)
            return flags1, flags2 | GL_FIXED_HEIGHT

    return Encoder(), CooingdvRcModel()


def bench_packets():
    encoder, model = gl_encoder_model()
    neutral = encoder.build_control_packet(model)
    # A quarter of this model's above-center stick travel. Motor power and the
    # physical start threshold cannot be inferred from a stick value.
    model.throttle = model.center_value + (model.max_control_value - model.center_value) // 4
    up = encoder.build_control_packet(model)
    model.throttle = model.center_value
    model.emergency_stop()
    cutoff = encoder.build_control_packet(model)
    if not (len(neutral) == len(up) == len(cutoff) == 21
            and up[5] > neutral[5]
            and up[:5] == neutral[:5] and up[6:19] == neutral[6:19]
            and up[7:9] == bytes([0, GL_FIXED_HEIGHT]) and cutoff[3:7] == neutral[3:7]
            and cutoff[7:9] == bytes([2, GL_FIXED_HEIGHT])):
        raise RuntimeError("Unexpected GL throttle or cutoff encoding. Check cancelled.")
    return up, cutoff


def verify_peer(link):
    # Connected UDP filters replies to the exact peer. Require fresh evidence
    # on this socket, independent of the remembered profile in the viewer.
    matches = 0
    for _ in range(6):
        link.send(HEARTBEAT)
        try:
            reply = link.recv(1024)
        except socket.timeout:
            matches = 0
            continue
        if reply[:1] == bytes([101]):
            matches += 1
            if matches == 2:
                return
        else:
            matches = 0
    raise RuntimeError("No fresh GL ID 101 confirmation. Motor check cancelled.")


def hold_throttle(link, up, cutoff, key, wait=time.sleep, clock=time.monotonic):
    frames = 0
    sent_cutoff = 0
    deadline = clock() + 0.5
    try:
        while frames < 10 and clock() < deadline and key.is_held():
            link.send(up)
            frames += 1
            wait(0.05)
    finally:
        for _ in range(8):
            try:
                link.send(cutoff)
                sent_cutoff += 1
            except OSError:
                pass
            try:
                wait(0.05)
            except KeyboardInterrupt:
                continue
        if not sent_cutoff:
            raise RuntimeError("Cutoff transmission failed. Switch the drone off now.")
    return frames


def viewer_request(action, token=None):
    connection = HTTPConnection("127.0.0.1", 5174, timeout=12)
    try:
        headers = {"X-KY-Bench": "1"}
        if token:
            headers["X-KY-Lease"] = token
        connection.request("POST", f"/bench/{action}", headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Camera viewer returned {response.status} during {action}.")
        return json.loads(response.read())
    finally:
        connection.close()


@contextmanager
def control_only():
    try:
        lease = viewer_request("pause")
    except ConnectionRefusedError:
        # Standalone bench operation when no viewer is running.
        yield
        return
    token = lease.get("token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Could not confirm that the camera viewer released its connection.")
    try:
        yield
    finally:
        try:
            viewer_request("resume", token)
        except (OSError, ValueError, RuntimeError, HTTPException):
            print("Camera resume was not confirmed. The viewer will retry after its pause expires.")


def main():
    if not sys.stdin.isatty():
        raise RuntimeError("Open the bench check in an interactive terminal.")
    print("KY UFO | Up-arrow bench check")
    print("For continuous keyboard control, open http://127.0.0.1:5174/ and expand Keyboard controls.")
    print("This terminal runs the short half-second check.")
    print("With power off, remove all four propellers. Set the drone on the table and power it on.")
    print("Keep the handheld radio controller off. Close KY UFO on the phone and connect Windows to FLOW-UFO-303570.")
    print("If a shaft keeps spinning after release, switch the drone off.")
    if input("Type READY and press Enter when the propellers are off: ").strip() != "READY":
        print("Cancelled.")
        return
    key = ConsoleUpKey()
    up, cutoff = bench_packets()
    address = camera_local_address()
    with control_only(), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link:
        link.settimeout(0.5)
        link.bind((address, 0))
        link.connect(VIDEO_PEER)
        verify_peer(link)
        print("GL 101 replied. Briefly hold the Up arrow now. Release to stop. Escape cancels.", flush=True)
        key.wait_for_press()
        frames = hold_throttle(link, up, cutoff, key)
    print(f"Sent {frames} upward-stick frames and transmitted cutoff. Motor response needs a visual check.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, HTTPException, KeyboardInterrupt, EOFError) as exc:
        sys.exit(f"Motor check ended: {exc}")
