from contextlib import nullcontext
from queue import SimpleQueue
from threading import Event
from types import SimpleNamespace

import pytest

from scripts import ky_ufo_controller as controller
from scripts.ky_ufo_gl import CENTERED, GYRO_CORRECTION, ONE_KEY_ACTION, control_packet, stick_axes


def test_camera_rotation_updates_live_and_yolo_frames_together(monkeypatch):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    raw = np.repeat(np.arange(6, dtype=np.uint8).reshape(2, 3, 1), 3, axis=2)
    stop = Event()
    displayed, sampled, resets = [], [], []
    people = SimpleNamespace(submit=sampled.append, reset=lambda: resets.append(len(sampled)))
    preview = controller.CameraPreview(people, rotation_degrees=90)

    def read_frame():
        if preview.frame is not None:
            displayed.append(cv2.imdecode(np.frombuffer(preview.frame, dtype=np.uint8), cv2.IMREAD_COLOR))
        if len(displayed) == 4:
            stop.set()
            return None
        preview.rotation_degrees = (90 + 90 * len(displayed)) % 360
        return raw

    source = SimpleNamespace(open=lambda: True, read_frame=read_frame, close=lambda: None, message="")
    monkeypatch.setattr(controller, "KyUfoCameraSource", lambda **_: source)
    preview.run(stop, SimpleQueue())

    assert len(sampled) == len(displayed) == 4
    for turns_clockwise, (live, sample) in enumerate(zip(displayed, sampled), start=1):
        expected = np.rot90(raw, -turns_clockwise)
        assert np.array_equal(sample, expected)
        assert np.array_equal(live, expected)
    assert resets[:3] == [1, 2, 3]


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
    axes = [state.frame({"w", "d", "up", "right"}, set())[0] for _ in range(13)]
    assert axes[0] == (132, 132, 132, 132)
    assert axes[4] == (148, 148, 148, 148)
    assert axes[-1] == (156, 176, 164, 174)
    assert state.frame({"s", "a"}, set())[0] == CENTERED
    assert state.frame({"s", "a"}, set())[0] == (128, 128, 124, 124)
    assert state.frame(set(), set())[0] == CENTERED


def test_vertical_descent_centers_all_other_axes_and_ends_on_release():
    state = controller.BenchCommands()
    assert state.frame({"up", "right", "d"}, set())[0] == (132, 132, 128, 132)
    axes = [state.frame({"v", "w", "right", "a"}, set())[0] for _ in range(12)]
    assert axes == [(128, 128, throttle, 128) for throttle in (124, 120, 116, 112, 108, 104, 100, 96, 92, 88, 84, 82)]
    assert state.frame(set(), set())[0] == CENTERED


def test_v_descends_faster_than_s_without_changing_s():
    s_state = controller.BenchCommands()
    v_state = controller.BenchCommands()
    for _ in range(12):
        s_axes, s_flag, _ = s_state.frame({"s"}, set())
        v_axes, v_flag, _ = v_state.frame({"v"}, set())
    assert s_axes == (128, 128, 89, 128)
    assert v_axes == (128, 128, 82, 128)
    assert s_flag == v_flag == 0


def test_y_keeps_same_descent_as_v_and_overrides_other_motion_until_session_ends():
    latched = controller.BenchCommands()
    manual = controller.BenchCommands()
    for tick in range(14):
        actions = {"y"} if tick in (0, 6) else {"q", "t"} if tick == 9 else set()
        axes, flag, _ = latched.frame({"up", "w", "d"}, actions)
        assert (axes, flag) == manual.frame({"v"}, set())[:2]
    assert latched.descent_latched
    assert controller.BenchCommands().frame(set(), set())[:2] == (CENTERED, 0)


def test_y_cancels_a_timed_turn_and_a_takeoff_sequence():
    state = controller.BenchCommands({"e": 1.5})
    state.calibration_sent = True
    assert state.frame(set(), {"t"})[1] == ONE_KEY_ACTION
    assert state.frame(set(), {"y"})[:2] == ((128, 128, 124, 128), 0)
    assert state.remaining == 0 and state.flag == 0
    state = controller.BenchCommands({"e": 1.5})
    state.takeoff_requested = True
    assert state.frame(set(), {"e"}, now=0.0)[0] == (128, 128, 128, 132)
    assert state.frame(set(), {"y"}, now=0.05)[:2] == ((128, 128, 124, 128), 0)
    assert state.turn_key is None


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
    for key, target in (("up", (128, 176, 128, 128)), ("down", (128, 97, 128, 128)),
                        ("left", (97, 128, 128, 128)), ("right", (156, 128, 128, 128))):
        state = controller.BenchCommands()
        for _ in range(12):
            axes, flag, _ = state.frame({key}, set())
        assert axes == target and flag == 0
        assert state.frame({"up", "down"}, set())[:2] == (CENTERED, 0)


def test_left_stick_reaches_wider_range_with_other_axes_centered():
    for key, target in (("w", (128, 128, 164, 128)), ("s", (128, 128, 89, 128)),
                        ("a", (128, 128, 128, 78)), ("d", (128, 128, 128, 174))):
        state = controller.BenchCommands()
        for _ in range(13):
            axes, flag, _ = state.frame({key}, set())
        assert axes == target and flag == 0


@pytest.mark.parametrize(("shortcut", "manual"), [("q", "a"), ("e", "d")])
def test_timed_turn_matches_manual_ramp_and_stops_at_deadline(shortcut, manual):
    replay = controller.BenchCommands({shortcut: 0.75})
    direct = controller.BenchCommands()
    assert replay.frame(set(), {shortcut}, now=0)[0] == CENTERED
    replay.takeoff_requested = True
    for tick in range(15):
        actions = {shortcut} if tick in (0, 3) else set()
        assert replay.frame(set(), actions, now=tick * 0.05)[:2] == direct.frame({manual}, set())[:2]
    assert replay.frame(set(), {shortcut}, now=1.2)[:2] == (CENTERED, 0)
    assert replay.frame(set(), set(), now=1.25)[:2] == (CENTERED, 0)


def test_unmeasured_turn_stays_neutral_and_manual_input_cancels_active_turn():
    state = controller.BenchCommands({"q": 1.2})
    state.takeoff_requested = True
    assert state.frame(set(), {"e"}, now=0)[:2] == (CENTERED, 0)
    assert state.frame(set(), {"q"}, now=0.1)[0] == (128, 128, 128, 124)
    assert state.frame({"v"}, set(), now=0.2)[:2] == ((128, 128, 124, 128), 0)
    assert state.frame(set(), set(), now=0.3)[:2] == (CENTERED, 0)


def test_native_gateway_is_detected_without_using_classic_control(monkeypatch):
    monkeypatch.setattr(controller, "drone_network", lambda: ("Wi-Fi 2", "192.168.169.100", "192.168.169.1"))
    with pytest.raises(ValueError, match=r"192\.168\.169\.1:8800"):
        controller.verified_route()


@pytest.mark.parametrize("descent", [None, "v", "y"])
def test_live_worker_continues_neutral_and_cuts_off_when_operator_ends_session(monkeypatch, descent):
    sent = []
    stop = Event()
    cutoff_requested = Event()
    updates = SimpleQueue()
    now = 0.0
    tapped_y = False

    def wait(duration):
        nonlocal now
        now += duration
        if now >= 1.1:
            if descent:
                cutoff_requested.set()
            stop.set()

    def read(_):
        nonlocal tapped_y
        if descent == "y":
            if now >= 0.2 and not tapped_y:
                tapped_y = True
                return set(), {"y"}
            return set(), set()
        if descent == "v":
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
    if descent:
        # Stop while V is down, without publishing another ordinary stick frame.
        assert sticks[-1][1] == control_packet((128, 128, 82, 128))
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
    expect = f"{descent.upper()} descent  03 66 14 80 80 52 80" if descent else "80 80 8c 80"
    assert expect in logs[1]


def test_forward_pitch_stays_at_target_for_sustained_hold_until_release():
    state = controller.BenchCommands()
    samples = [state.frame({"up"}, set(), now=tick * 0.05) for tick in range(201)]
    assert samples[0][:2] == ((128, 132, 128, 128), 0)
    assert samples[10][:2] == ((128, 172, 128, 128), 0)
    assert all(axes == (128, 176, 128, 128) and flag == 0 for axes, flag, _ in samples[11:])
    assert state.frame(set(), set(), now=10.05)[:2] == (CENTERED, 0)


def test_forward_timer_keeps_first_slowdown_mark_and_resets_for_next_hold():
    timer = controller.ForwardTiming()
    assert timer.observe(1.0, forward=False, marked=True) is None
    assert timer.observe(2.0, forward=True, marked=False) == "Forward hold 0.0 s"
    assert "marked at 1.25 s" in timer.observe(3.25, forward=True, marked=True)
    assert "marked at 1.25 s" in timer.observe(3.75, forward=True, marked=True)
    assert timer.observe(4.0, forward=False, marked=False) == "Last forward hold 2.00 s   Slowdown marked at 1.25 s"
    assert timer.observe(5.0, forward=True, marked=False) == "Forward hold 0.0 s"


def test_slowdown_marker_does_not_change_control_frames():
    marked = controller.BenchCommands()
    plain = controller.BenchCommands()
    for _ in range(20):
        assert marked.frame({"up"}, {"m"}) == plain.frame({"up"}, set())
    assert marked.frame(set(), {"m"}) == plain.frame(set(), set())
