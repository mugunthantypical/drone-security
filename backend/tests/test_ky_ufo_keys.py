from unittest.mock import Mock

import pytest

from scripts import ky_ufo_keys as keys


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]

    def advance(seconds):
        now[0] += seconds

    monkeypatch.setattr(keys.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(keys.time, "sleep", advance)
    return now


def test_initially_held_up_requires_release_and_a_new_press(clock):
    console = Mock()
    console.foreground.return_value = 42
    console.read_up_press.side_effect = [True, True, False, True, False, False]
    console.up_down.side_effect = [True, True, False, True, True, False]
    key = keys.ConsoleUpKey(console)
    assert not key.is_held()
    key.wait_for_press()
    assert clock[0] == pytest.approx(0.02)
    assert key.is_held()
    assert not key.is_held()
    assert not key.is_held()


def test_physical_key_without_event_in_this_terminal_times_out(clock):
    console = Mock()
    console.foreground.return_value = 42
    console.read_up_press.return_value = False
    console.up_down.side_effect = lambda: clock[0] > 1
    key = keys.ConsoleUpKey(console)
    with pytest.raises(RuntimeError, match="Timed out"):
        key.wait_for_press()
    assert 10 <= clock[0] < 10.02


@pytest.mark.parametrize("reason", ["focus", "escape"])
def test_losing_focus_or_escape_cancels_a_held_key(clock, reason):
    console = Mock()
    console.foreground.return_value = 42
    console.read_up_press.side_effect = [False, True]
    console.up_down.side_effect = [False, True]
    key = keys.ConsoleUpKey(console)
    key.wait_for_press()
    if reason == "focus":
        console.foreground.return_value = 99
    else:
        console.read_up_press.side_effect = RuntimeError("Escape pressed.")
    with pytest.raises(RuntimeError, match="focus|Escape"):
        key.is_held()
    assert not key.is_held()


def test_focus_loss_aborts_wait_before_reading_input(clock):
    console = Mock()
    console.foreground.side_effect = [42, 99]
    key = keys.ConsoleUpKey(console)
    with pytest.raises(RuntimeError, match="focus"):
        key.wait_for_press()
    console.read_up_press.assert_not_called()


@pytest.mark.parametrize(("characters", "result"), [
    (["H"], False), (["\xe0", "P"], False), (["\xe0", "H"], True),
    (["\x00", "H", "\x1b"], None),
])
def test_dos_key_pairs_and_escape(characters, result):
    stream = iter(characters)
    console = keys._WindowsConsole.__new__(keys._WindowsConsole)
    console.keyboard = Mock()
    console.keyboard.getwch.side_effect = lambda: next(stream)
    console.keyboard.kbhit.side_effect = lambda: console.keyboard.getwch.call_count < len(characters)
    if result is None:
        with pytest.raises(RuntimeError, match="Escape"):
            console.read_up_press()
    else:
        assert console.read_up_press() is result
