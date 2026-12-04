from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from scripts import ky_ufo_bench as bench


@pytest.mark.parametrize("replies", [
    [TimeoutError] * 6,
    [b"\x64"] * 6,
    [b"\x65", b"\x64", b"\x65", TimeoutError, b"\x65", b""],
])
def test_verify_peer_rejects_missing_or_inconsistent_id(replies):
    link = Mock()
    link.recv.side_effect = replies
    with pytest.raises(RuntimeError, match="101"):
        bench.verify_peer(link)
    assert link.send.call_args_list == [call(bench.HEARTBEAT)] * len(replies)


def test_verify_peer_requires_two_fresh_matching_replies():
    link = Mock()
    link.recv.side_effect = [b"\x65", b"\x64", b"\x65", b"\x65"]
    bench.verify_peer(link)
    assert link.recv.call_count == 4
    assert link.send.call_args_list == [call(bench.HEARTBEAT)] * 4


UP = b"up"
CUTOFF = b"cutoff"
CUTOFF_CALLS = [call(CUTOFF)] * 8


@pytest.mark.parametrize("held_frames", [0, 3])
def test_release_ends_throttle_at_the_next_interval(held_frames):
    link, key = Mock(), Mock()
    key.is_held.side_effect = [True] * held_frames + [False]
    frames = bench.hold_throttle(link, UP, CUTOFF, key, wait=link.wait, clock=lambda: 0)
    expected = []
    for frame in [UP] * held_frames + [CUTOFF] * 8:
        expected.extend([call.send(frame), call.wait(0.05)])
    assert frames == held_frames
    assert link.mock_calls == expected


def test_held_key_stops_at_frame_limit_even_if_clock_stalls():
    link, key = Mock(), Mock()
    key.is_held.return_value = True
    frames = bench.hold_throttle(link, UP, CUTOFF, key, wait=Mock(), clock=lambda: 0)
    assert frames == 10
    assert link.send.call_args_list == [call(UP)] * 10 + CUTOFF_CALLS


def test_elapsed_wall_time_stops_throttle_after_a_slow_iteration():
    link, key = Mock(), Mock()
    key.is_held.return_value = True
    clock = Mock(side_effect=[1.0, 1.0, 1.6])
    assert bench.hold_throttle(link, UP, CUTOFF, key, wait=Mock(), clock=clock) == 1
    assert link.send.call_args_list == [call(UP)] + CUTOFF_CALLS


@pytest.mark.parametrize("interruption", [KeyboardInterrupt(), RuntimeError("Focus lost or Escape pressed")])
def test_interrupted_control_finishes_with_cutoff(interruption):
    link, key = Mock(), Mock()
    key.is_held.side_effect = [True, interruption]
    with pytest.raises(type(interruption)):
        bench.hold_throttle(link, UP, CUTOFF, key, wait=Mock(), clock=lambda: 0)
    assert link.send.call_args_list == [call(UP)] + CUTOFF_CALLS


def test_throttle_send_error_still_transmits_cutoffs():
    link, key = Mock(), Mock()
    key.is_held.return_value = True
    link.send.side_effect = [OSError("send failed")] + [1] * 8
    with pytest.raises(OSError, match="send failed"):
        bench.hold_throttle(link, UP, CUTOFF, key, wait=Mock(), clock=lambda: 0)
    assert link.send.call_args_list == [call(UP)] + CUTOFF_CALLS


def test_cutoff_retries_on_socket_failure_or_interrupted_wait():
    link, key = Mock(), Mock()
    key.is_held.side_effect = [True, False]
    link.send.side_effect = [1, OSError("temporary error")] + [1] * 7
    wait = Mock(side_effect=[None, KeyboardInterrupt()] + [None] * 7)
    assert bench.hold_throttle(link, UP, CUTOFF, key, wait=wait, clock=lambda: 0) == 1
    assert link.send.call_args_list == [call(UP)] + CUTOFF_CALLS


def test_cutoff_send_failure_reports_physical_power_off():
    link, key = Mock(), Mock()
    key.is_held.side_effect = [True, False]
    link.send.side_effect = [1] + [OSError("disconnected")] * 8
    with pytest.raises(RuntimeError, match="off"):
        bench.hold_throttle(link, UP, CUTOFF, key, wait=Mock(), clock=lambda: 0)
    assert link.send.call_args_list == [call(UP)] + CUTOFF_CALLS


def test_pinned_gl_encoder_sends_throttle_only_and_centers_for_cutoff(monkeypatch):
    upstream = Path(bench.__file__).resolve().parents[3] / "turbodrone/backend"
    if not (upstream / "protocols/cooingdv_rc_protocol_adapter.py").exists():
        pytest.skip("Optional TurboDrone checkout is absent")
    monkeypatch.setattr(bench.socket, "socket", Mock(side_effect=AssertionError("unexpected network access")))
    monkeypatch.setattr(bench.sys, "path", list(bench.sys.path))
    encoder, model = bench.gl_encoder_model()
    neutral = encoder.build_control_packet(model)
    up, cutoff = bench.bench_packets()
    # Expected wire bytes from the documented GL layout and fixed-height mode.
    assert neutral == bytes.fromhex("03 66 14 80 80 80 80 00 02 00 00 00 00 00 00 00 00 00 00 02 99")
    assert up == bytes.fromhex("03 66 14 80 80 92 80 00 02 00 00 00 00 00 00 00 00 00 00 10 99")
    assert cutoff == bytes.fromhex("03 66 14 80 80 80 80 02 02 00 00 00 00 00 00 00 00 00 00 00 99")


def test_control_only_resumes_its_viewer_lease_on_error(monkeypatch):
    request = Mock(side_effect=[{"token": "test-lease"}, {}])
    monkeypatch.setattr(bench, "viewer_request", request)
    with pytest.raises(KeyboardInterrupt), bench.control_only():
        request.assert_called_once_with("pause")
        raise KeyboardInterrupt
    assert request.call_args_list == [call("pause"), call("resume", "test-lease")]


def test_control_only_blocks_if_viewer_did_not_issue_a_lease(monkeypatch):
    request = Mock(return_value={})
    monkeypatch.setattr(bench, "viewer_request", request)
    with pytest.raises(RuntimeError, match="released"), bench.control_only():
        pytest.fail("Unexpected entry without a viewer lease")
    request.assert_called_once_with("pause")


def test_control_only_supports_absent_viewer(monkeypatch):
    request = Mock(side_effect=ConnectionRefusedError)
    monkeypatch.setattr(bench, "viewer_request", request)
    body = Mock()
    with bench.control_only():
        body()
    body.assert_called_once_with()
    request.assert_called_once_with("pause")


@pytest.mark.parametrize("interactive", [False, True])
def test_piped_or_cancelled_input_never_opens_a_socket(monkeypatch, interactive):
    monkeypatch.setattr(bench.sys.stdin, "isatty", lambda: interactive)
    prompt = Mock(return_value="PULSE")
    monkeypatch.setattr("builtins.input", prompt)
    encoder = Mock(side_effect=AssertionError("unexpected encoder construction"))
    socket_factory = Mock(side_effect=AssertionError("unexpected network access"))
    monkeypatch.setattr(bench, "bench_packets", encoder)
    monkeypatch.setattr(bench.socket, "socket", socket_factory)
    if interactive:
        bench.main()
        prompt.assert_called_once()
    else:
        with pytest.raises(RuntimeError, match="interactive"):
            bench.main()
        prompt.assert_not_called()
    encoder.assert_not_called()
    socket_factory.assert_not_called()


def test_ready_alone_does_not_send_throttle_when_user_cancels_before_arrow(monkeypatch):
    key, link = Mock(), Mock()
    key.wait_for_press.side_effect = RuntimeError("Escape")
    link.recv.side_effect = [b"\x65", b"\x65"]
    monkeypatch.setattr(bench.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "READY")
    monkeypatch.setattr(bench, "ConsoleUpKey", lambda: key)
    monkeypatch.setattr(bench, "bench_packets", lambda: (UP, CUTOFF))
    monkeypatch.setattr(bench, "camera_local_address", lambda: "192.168.1.100")
    monkeypatch.setattr(bench, "control_only", nullcontext)
    monkeypatch.setattr(bench.socket, "socket", lambda *_: nullcontext(link))
    with pytest.raises(RuntimeError, match="Escape"):
        bench.main()
    key.wait_for_press.assert_called_once_with()
    assert link.send.call_args_list == [call(bench.HEARTBEAT)] * 2
