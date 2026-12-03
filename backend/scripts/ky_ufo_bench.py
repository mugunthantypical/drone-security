"""One operator-initiated, propeller-free KY UFO motor check on Windows."""
from __future__ import annotations

import socket
import sys
import time
from pathlib import Path

from scripts.ky_ufo_source import HEARTBEAT, VIDEO_PEER, camera_local_address


def bench_packets():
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

    encoder = Encoder()
    model = CooingdvRcModel()
    model.takeoff()
    start = encoder.build_control_packet(model)
    model.emergency_stop()
    cutoff = encoder.build_control_packet(model)
    if start == cutoff:
        raise RuntimeError("Control encoder did not provide a distinct cutoff.")
    return start, cutoff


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


def pulse(link, start, cutoff, wait=time.sleep):
    # Never retry the toggle. A return from UDP send is not an acknowledgement.
    sent_cutoff = 0
    try:
        link.send(start)
        wait(0.25)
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


def main():
    if not sys.stdin.isatty():
        raise RuntimeError("Open the bench check in an interactive terminal.")
    print("KY UFO | propeller-free motor check")
    print("Remove all four propellers, rest the drone on the table, then power it on.")
    print("Connect Windows to FLOW-UFO-303570 and close KY UFO on the phone.")
    print("If a shaft keeps spinning after the pulse, switch off the drone.")
    if input("Type PULSE and press Enter to request one short motor check: ").strip() != "PULSE":
        print("Cancelled.")
        return
    start, cutoff = bench_packets()
    address = camera_local_address()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link:
        link.settimeout(0.5)
        link.bind((address, 0))
        link.connect(VIDEO_PEER)
        verify_peer(link)
        pulse(link, start, cutoff)
    print("Start and cutoff sent. Check the shafts. If any still spin, switch off now.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, KeyboardInterrupt, EOFError) as exc:
        sys.exit(f"Motor check ended: {exc}")
