import pytest

from dronesec.config import load_settings
from dronesec.drone.base import Command
from dronesec.models import Telemetry
from dronesec.safety.guard import SafetyAction, SafetyGuard, SafetyViolation

CFG = load_settings()["safety"]


def test_rejects_oversized_moves_and_rotations():
    g = SafetyGuard(CFG)
    with pytest.raises(SafetyViolation):
        g.check_command(Command.parse("forward 300"), Telemetry())
    with pytest.raises(SafetyViolation):
        g.check_command(Command.parse("cw 270"), Telemetry())


def test_altitude_ceiling():
    with pytest.raises(SafetyViolation):
        SafetyGuard(CFG).check_command(Command.parse("up 100"), Telemetry(height_cm=150))


def test_path_budget_never_blocks_return():
    g = SafetyGuard(CFG)
    g.path_cm = CFG["max_path_cm"]
    with pytest.raises(SafetyViolation):
        g.check_command(Command.parse("forward 50"), Telemetry())
    g.check_command(Command.parse("back 50"), Telemetry(), returning=True)


def test_battery_watchdog():
    g = SafetyGuard(CFG)
    assert g.watchdog(Telemetry(battery=20, flying=True), True).action is SafetyAction.RETURN
    assert g.watchdog(Telemetry(battery=10, flying=True), True).action is SafetyAction.LAND_NOW


def test_preflight_blocks_low_battery():
    assert SafetyGuard(CFG).preflight(Telemetry(connected=True, battery=30))
