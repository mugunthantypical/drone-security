from contextlib import nullcontext
from queue import SimpleQueue
from threading import Event
from types import SimpleNamespace

import pytest

from scripts import ky_ufo_controller as controller
from scripts.ky_ufo_gl import CENTERED, GYRO_CORRECTION, ONE_KEY_ACTION, control_packet, stick_axes


@pytest.mark.parametrize(("key", "expected"), [
    ("w", (128, 128, 146, 128)), ("s", (128, 128, 109, 128)),
    ("a", (128, 128, 128, 109)), ("d", (128, 128, 128, 146)),
    ("up", (128, 146, 128, 128)), ("down", (128, 109, 128, 128)),
    ("left", (109, 128, 128, 128)), ("right", (146, 128, 128, 128)),
])
def test_requested_keyboard_layout(key, expected):
    assert stick_axes(controller.KEYS_BY_AXIS, {key}, 25) == expected


def test_takeoff_requires_completed_calibration():
    state = controller.BenchCommands()
    assert state.frame(set(), {"t"})[1] == 0
    assert state.frame({"w"}, {"g"})[1] == 0
    assert state.frame(set(), {"g"})[:2] == (CENTERED, GYRO_CORRECTION)
    for _ in range(20):
        assert state.frame({"w"}, {"t"})[:2] == (CENTERED, GYRO_CORRECTION)
        state.sent()
    assert state.frame(set(), set())[:2] == (CENTERED, 0)
    assert state.frame(set(), {"t"})[:2] == (CENTERED, ONE_KEY_ACTION)
    for _ in range(20):
        state.sent()
    assert state.frame(set(), set())[:2] == (CENTERED, 0)
    assert state.frame(set(), {"l"})[:2] == (CENTERED, 0)
    assert control_packet(command=GYRO_CORRECTION) == bytes.fromhex(
        "03 66 14 80 80 80 80 04 02 00 00 00 00 00 00 00 00 00 00 06 99"
    )
    assert control_packet(command=ONE_KEY_ACTION) == bytes.fromhex(
        "03 66 14 80 80 80 80 01 02 00 00 00 00 00 00 00 00 00 00 03 99"
    )


def test_action_fires_on_press_and_stale_input_is_rejected(monkeypatch):
    monkeypatch.setattr(controller, "time", SimpleNamespace(monotonic=lambda: 0.0))
    operator = controller.OperatorInput()
    operator.key("g", True)
    operator.key("g", True)
    assert operator.read(0.0) == (set(), {"g"})
    operator.key("g", True)
    assert operator.read(0.05) == (set(), set())
    operator.key("g", False)
    operator.key("g", True)
    assert operator.read(0.1) == (set(), {"g"})
    with pytest.raises(RuntimeError, match="updates stopped"):
        operator.read(0.31)


def test_stick_input_ramps_and_releases_without_carrying_over_old_input():
    state = controller.BenchCommands()
    axes = [state.frame({"w", "d", "up", "right"}, set())[0] for _ in range(10)]
    assert axes[0] == (132, 132, 132, 132)
    assert axes[4] == (148, 148, 148, 148)
    assert axes[-1] == (156, 156, 164, 164)
    assert state.frame({"s", "a"}, set())[0] == CENTERED
    assert state.frame({"s", "a"}, set())[0] == (128, 128, 124, 124)
    assert state.frame(set(), set())[0] == CENTERED


def test_vertical_descent_centers_all_other_axes_and_ends_on_release():
    state = controller.BenchCommands()
    assert state.frame({"up", "right", "d"}, set())[0] == (132, 132, 128, 132)
    axes = [state.frame({"v", "w", "right", "a"}, set())[0] for _ in range(10)]
    assert axes == [(128, 128, throttle, 128) for throttle in (124, 120, 116, 112, 108, 104, 100, 96, 92, 89)]
    assert state.frame(set(), set())[0] == CENTERED


def test_v_and_s_alone_transmit_identical_descent_frames():
    s_state = controller.BenchCommands()
    v_state = controller.BenchCommands()
    for _ in range(10):
        s_axes, s_flag, _ = s_state.frame({"s"}, set())
        v_axes, v_flag, _ = v_state.frame({"v"}, set())
        assert control_packet(s_axes, s_flag) == control_packet(v_axes, v_flag)


def test_l_never_sends_one_key_action_even_with_v_held():
    state = controller.BenchCommands()
    assert state.frame({"v"}, {"l"})[1] == 0
    state.calibration_sent = True
    assert state.frame(set(), {"t"})[:2] == (CENTERED, ONE_KEY_ACTION)
    for _ in range(20):
        state.sent()
    assert state.frame(set(), set())[:2] == (CENTERED, 0)
    assert state.frame({"v"}, set())[0][2] < 128
    axes, flag, message = state.frame({"v"}, {"l"})
    assert axes == (128, 128, 120, 128)
    assert flag == 0
    assert "L is disabled" in message
    assert state.frame(set(), {"l", "t"})[:2] == (CENTERED, 0)
    assert state.frame(set(), {"t"})[:2] == (CENTERED, 0)


def test_arrow_keys_reach_wider_range_with_throttle_and_yaw_centered():
    for key, target in (("up", (128, 156, 128, 128)), ("down", (128, 97, 128, 128)),
                        ("left", (97, 128, 128, 128)), ("right", (156, 128, 128, 128))):
        state = controller.BenchCommands()
        for _ in range(8):
            axes, flag, _ = state.frame({key}, set())
        assert axes == target and flag == 0


def test_left_stick_reaches_wider_range_with_other_axes_centered():
    for key, target in (("w", (128, 128, 164, 128)), ("s", (128, 128, 89, 128)),
                        ("a", (128, 128, 128, 89)), ("d", (128, 128, 128, 164))):
        state = controller.BenchCommands()
        for _ in range(10):
            axes, flag, _ = state.frame({key}, set())
        assert axes == target and flag == 0


def test_native_gateway_is_detected_without_using_classic_control(monkeypatch):
    monkeypatch.setattr(controller, "drone_network", lambda: ("Wi-Fi 2", "192.168.169.100", "192.168.169.1"))
    with pytest.raises(ValueError, match=r"192\.168\.169\.1:8800"):
        controller.verified_route()


@pytest.mark.parametrize("held_descent", [False, True])
def test_live_worker_continues_neutral_and_cuts_off_when_operator_ends_session(monkeypatch, held_descent):
    sent = []
    stop = Event()
    cutoff_requested = Event()
    updates = SimpleQueue()
    now = 0.0

    def wait(duration):
        nonlocal now
        now += duration
        if now >= 1.1:
            if held_descent:
                cutoff_requested.set()
            stop.set()

    def read(_):
        if held_descent:
            return ({"v"} if now >= 0.2 else set()), set()
        return ({"w"} if 0.2 <= now < 0.35 else set()), set()

    def open_link(*, address):
        assert address == "192.168.1.100"

    cutoff = control_packet(command=2)
    link = SimpleNamespace(open=open_link, transmit=lambda packet: sent.append((now, packet)),
                           cutoff=cutoff, stop_motors=lambda: sent.append((now, cutoff)), close=lambda: None)
    monkeypatch.setattr(controller, "ManualLink", lambda: link)
    monkeypatch.setattr(controller, "verified_route", lambda: ("Wi-Fi", "192.168.1.100"))
    monkeypatch.setattr(controller, "pause_viewer", lambda stop, updates: nullcontext())
    monkeypatch.setattr(controller, "time", SimpleNamespace(monotonic=lambda: now, sleep=wait))
    monkeypatch.setattr(stop, "wait", wait)
    monkeypatch.setattr(controller.OperatorInput, "read", lambda _, tick: read(tick))
    controller.send_loop(controller.OperatorInput(), stop, cutoff_requested, updates, live=True)

    sticks, stops = sent[:-4], sent[-4:]
    assert len(sticks) == 22
    assert all(b[0] - a[0] == pytest.approx(0.05) for a, b in zip(sticks, sticks[1:]))
    assert sticks[0][1] == control_packet()
    if held_descent:
        # Stop while V is down, without publishing another ordinary stick frame.
        assert sticks[-1][1] == control_packet((128, 128, 89, 128))
        assert all(packet[5] <= 128 for _, packet in sticks)
    else:
        assert sticks[-1][1] == control_packet()
        assert 128 < max(packet[5] for _, packet in sticks) < 146
    assert all(packet == cutoff for _, packet in stops)
    events = []
    while not updates.empty():
        events.append(updates.get())
    logs = [message for kind, message in events if kind == "packet"]
    assert len(logs) == 2
    assert ("V descent  03 66 14 80 80 59 80" if held_descent else "80 80 8c 80") in logs[1]
