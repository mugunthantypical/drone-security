from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import ky_ufo_manual as manual


class Socket:
    def __init__(self):
        self.replies = []
        self.sent = []
        self.reply_to_heartbeat = True
        self.closed = False

    def send(self, packet):
        self.sent.append(packet)
        if packet == manual.HEARTBEAT and self.reply_to_heartbeat:
            self.replies.append(bytes([101]))
        return len(packet)

    def recv(self, _):
        if self.replies:
            return self.replies.pop(0)
        raise BlockingIOError

    def settimeout(self, timeout):
        assert timeout == 0.5

    def bind(self, endpoint):
        assert endpoint == ("192.168.1.100", 0)

    def connect(self, peer):
        assert peer == manual.VIDEO_PEER

    def setblocking(self, blocking):
        assert blocking is False

    def close(self):
        self.closed = True


class Model:
    center_value = roll = pitch = throttle = yaw = 128
    max_control_value = 200
    min_control_value = 50
    stopped = False

    def emergency_stop(self):
        self.stopped = True


class Encoder:
    def build_control_packet(self, model):
        prefix = [3, 102, 20, model.roll, model.pitch, model.throttle, model.yaw, 2 * model.stopped, 2]
        model.stopped = False
        return bytes(prefix + [0] * 11 + [153])


@pytest.fixture
def bench(monkeypatch):
    sock, now = Socket(), [0.0]
    monkeypatch.setattr(manual, "camera_local_address", lambda: "192.168.1.100")
    monkeypatch.setattr(manual.socket, "socket", lambda *args: sock)
    monkeypatch.setattr(manual, "gl_encoder_model", lambda: (Encoder(), Model()))
    monkeypatch.setattr(manual.time, "monotonic", lambda: now[0])
    session = manual.ManualLink()
    session.open()
    return session, sock, now


def test_long_hold_is_renewed_by_live_input_and_peer_heartbeats(bench):
    session, sock, now = bench
    assert sock.sent == [manual.HEARTBEAT] * 2
    session.step([])
    assert sock.sent[-1] == session.neutral
    for tick in range(1, 802):
        now[0] = tick * 0.05
        status = session.step(["ArrowUp"])
    assert status["frames"] == 801 and status["reply_age_s"] < 3
    assert status["axes"] == {"roll": 128, "pitch": 128, "throttle": 146, "yaw": 128}
    assert sock.sent[-1][3:9] == bytes([128, 128, 146, 128, 0, 2])
    assert sock.sent.count(manual.HEARTBEAT) >= 40
    assert session.step([])["frames"] == 801
    assert sock.sent[-1] == session.cutoff
    session.close()
    assert sock.closed
    assert sock.sent.count(session.cutoff) == manual.CUTOFF_REPEATS
    session.close()
    assert sock.sent.count(session.cutoff) == manual.CUTOFF_REPEATS


def test_release_conflicting_inputs_and_subsequent_strokes(bench):
    session, sock, _ = bench
    session.step(["ArrowDown", "KeyS", "KeyA", "ArrowLeft"], 100)
    assert sock.sent[-1][3:9] == bytes([50, 50, 50, 50, 0, 2])
    both = session.step(["KeyW", "KeyS", "ArrowUp", "ArrowDown"])
    assert set(both["axes"].values()) == {128}
    assert sock.sent[-1] == session.cutoff
    session.step(["KeyW", "KeyD", "ArrowUp", "ArrowRight"], 50)
    assert sock.sent[-1][3:9] == bytes([164, 164, 164, 164, 0, 2])
    session.step(["KeyW", "KeyS", "KeyD"], 25)
    assert sock.sent[-1][3:9] == bytes([146, 128, 128, 128, 0, 2])
    for _ in range(12):
        session.step([])
    assert sock.sent.count(session.cutoff) == 1 + manual.CUTOFF_REPEATS
    assert session.frames == 3


@pytest.mark.parametrize("keys,travel", [(["KeyX"], 25), (["ArrowUp"], 75), ("KeyW", 25), ([5], 50)])
def test_bad_input_stops_active_link(bench, keys, travel):
    session, sock, _ = bench
    session.step(["ArrowUp"])
    with pytest.raises(ValueError):
        session.step(keys, travel)
    assert sock.closed and sock.sent[-1] == session.cutoff
    with pytest.raises(RuntimeError, match="disconnected"):
        session.step(["ArrowUp"])


def test_stale_link_cannot_be_revived_by_queued_packets_after_suspend(bench):
    session, sock, now = bench
    session.step(["ArrowUp"])
    now[0] = 4.0
    sock.replies.append(bytes([101]))
    with pytest.raises(RuntimeError, match="heartbeat"):
        session.step(["ArrowUp"])
    assert session.frames == 1 and sock.closed and sock.sent[-1] == session.cutoff


def test_unrelated_telemetry_cannot_keep_a_hold_alive(bench):
    session, sock, now = bench
    sock.reply_to_heartbeat = False
    for tick in range(60):
        now[0] = tick / 20
        sock.replies.append(bytes([255]))
        session.step(["ArrowUp"])
    now[0] = 3.0
    with pytest.raises(RuntimeError, match="heartbeat"):
        session.step(["ArrowUp"])
    assert session.frames == 60 and sock.closed and sock.sent[-1] == session.cutoff


@pytest.mark.parametrize("identifier", [12, 100])
def test_conflicting_controller_id_ends_session(bench, identifier):
    session, sock, _ = bench
    session.step(["ArrowUp"])
    sock.replies.append(bytes([identifier]))
    with pytest.raises(RuntimeError, match="identifier"):
        session.step(["ArrowUp"])
    assert sock.closed and sock.sent[-1] == session.cutoff


def test_socket_error_fails_closed_even_if_cutoff_also_fails(bench, monkeypatch):
    session, sock, _ = bench
    session.step(["ArrowUp"])
    monkeypatch.setattr(sock, "send", Mock(side_effect=OSError("network gone")))
    with pytest.raises(OSError, match="network gone"):
        session.step(["KeyA"])
    assert sock.closed and session.link is None
    assert sock.send.call_count == 1 + manual.CUTOFF_REPEATS


def test_open_initialization_error_leaves_no_open_link(bench, monkeypatch):
    session, sock, _ = bench
    session.close()
    assert sock.sent == [manual.HEARTBEAT] * 2
    sock.closed = False
    monkeypatch.setattr(manual, "verify_peer", Mock(side_effect=RuntimeError("No fresh ID")))
    with pytest.raises(RuntimeError, match="fresh ID"):
        session.open()
    assert session.link is None and sock.closed
    assert sock.sent == [manual.HEARTBEAT] * 2


def test_pinned_encoder_axis_bytes_and_release(monkeypatch):
    upstream = Path(manual.__file__).resolve().parents[3] / "turbodrone/backend"
    if not (upstream / "protocols/cooingdv_rc_protocol_adapter.py").exists():
        pytest.skip("Optional TurboDrone checkout is absent")
    sock = Socket()
    monkeypatch.setattr(manual, "camera_local_address", lambda: "192.168.1.100")
    monkeypatch.setattr(manual.socket, "socket", lambda *args: sock)
    session = manual.ManualLink()
    session.open()
    session.step(["ArrowUp", "KeyA"], 50)
    movement = sock.sent[-1]
    assert movement[3:9] == bytes([89, 128, 164, 128, 0, 2])
    assert movement[19] == 89 ^ 128 ^ 164 ^ 128 ^ 2
    session.step([])
    assert sock.sent[-1][3:9] == bytes([128, 128, 128, 128, 2, 2])
    assert sock.sent[-1][19] == 0
    session.close()
