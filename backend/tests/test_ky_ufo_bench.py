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


def test_start_is_single_shot_even_if_send_reports_failure():
    link = Mock()
    link.send.side_effect = [OSError("send failed")] + [1] * 8
    with pytest.raises(OSError):
        bench.pulse(link, b"start", b"cutoff", wait=Mock())
    assert link.send.call_args_list == [call(b"start")] + [call(b"cutoff")] * 8


def test_interrupted_pulse_sends_cutoff_before_returning():
    link = Mock()
    wait = Mock(side_effect=[KeyboardInterrupt] + [None] * 8)
    with pytest.raises(KeyboardInterrupt):
        bench.pulse(link, b"start", b"cutoff", wait=wait)
    assert link.send.call_args_list == [call(b"start")] + [call(b"cutoff")] * 8


def test_interrupt_during_cleanup_does_not_skip_later_cutoffs():
    link = Mock()
    wait = Mock(side_effect=[None, KeyboardInterrupt] + [None] * 8)
    try:
        bench.pulse(link, b"start", b"cutoff", wait=wait)
    except KeyboardInterrupt:
        pass
    assert link.send.call_args_list == [call(b"start")] + [call(b"cutoff")] * 8


def test_cutoff_send_failure_reports_physical_power_off():
    link = Mock()
    link.send.side_effect = [1] + [OSError("disconnected")] * 8
    with pytest.raises(RuntimeError, match="off"):
        bench.pulse(link, b"start", b"cutoff", wait=Mock())
    assert link.send.call_args_list == [call(b"start")] + [call(b"cutoff")] * 8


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
