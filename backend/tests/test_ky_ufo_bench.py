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


PREROLL = [b"neutral"] * 10
PULSE = PREROLL + [b"start"] + [b"neutral"] * 4
CUTOFF = [b"cutoff"] * 8


def test_bench_sequence_sends_one_frame_each_interval():
    link = Mock()
    bench.pulse(link, b"neutral", b"start", b"cutoff", wait=link.wait)
    expected = []
    for frame in PULSE + CUTOFF:
        expected.extend([call.send(frame), call.wait(0.05)])
    assert link.mock_calls == expected


def test_start_is_single_shot_even_if_send_reports_failure():
    link = Mock()
    link.send.side_effect = [1] * len(PREROLL) + [OSError("send failed")] + [1] * len(CUTOFF)
    with pytest.raises(OSError):
        bench.pulse(link, b"neutral", b"start", b"cutoff", wait=Mock())
    assert link.send.call_args_list == [call(frame) for frame in PREROLL + [b"start"] + CUTOFF]


@pytest.mark.parametrize("sent", [PREROLL[:3], PREROLL + [b"start"]])
def test_interrupted_pulse_sends_cutoff_before_returning(sent):
    link = Mock()
    wait = Mock(side_effect=[None] * (len(sent) - 1) + [KeyboardInterrupt] + [None] * len(CUTOFF))
    with pytest.raises(KeyboardInterrupt):
        bench.pulse(link, b"neutral", b"start", b"cutoff", wait=wait)
    assert link.send.call_args_list == [call(frame) for frame in sent + CUTOFF]


def test_interrupt_during_cleanup_does_not_skip_later_cutoffs():
    link = Mock()
    wait = Mock(side_effect=[None] * len(PULSE) + [KeyboardInterrupt] + [None] * (len(CUTOFF) - 1))
    bench.pulse(link, b"neutral", b"start", b"cutoff", wait=wait)
    assert link.send.call_args_list == [call(frame) for frame in PULSE + CUTOFF]


def test_cutoff_send_failure_reports_physical_power_off():
    link = Mock()
    link.send.side_effect = [1] * len(PULSE) + [OSError("disconnected")] * len(CUTOFF)
    with pytest.raises(RuntimeError, match="off"):
        bench.pulse(link, b"neutral", b"start", b"cutoff", wait=Mock())
    assert link.send.call_args_list == [call(frame) for frame in PULSE + CUTOFF]


def test_cutoff_retries_when_first_send_fails():
    link = Mock()
    link.send.side_effect = [1] * len(PULSE) + [OSError("temporary error")] + [1] * (len(CUTOFF) - 1)
    bench.pulse(link, b"neutral", b"start", b"cutoff", wait=Mock())
    assert link.send.call_args_list == [call(frame) for frame in PULSE + CUTOFF]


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
    prompt = Mock(return_value="cancel")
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
