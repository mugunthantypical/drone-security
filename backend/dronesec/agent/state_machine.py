"""Deterministic mission state machine. Illegal transitions raise, so bugs surface in tests."""
from __future__ import annotations

from ..models import AgentState as S

TRANSITIONS: dict[S, set[S]] = {
    S.IDLE: {S.PRE_FLIGHT_CHECK},
    S.PRE_FLIGHT_CHECK: {S.TAKEOFF, S.ABORTED},
    S.TAKEOFF: {S.PATROL, S.LANDING},
    S.PATROL: {S.SCAN, S.RETURN_TO_BASE, S.LANDING},
    S.SCAN: {S.INCIDENT_ASSESSMENT, S.PATROL, S.RETURN_TO_BASE, S.LANDING},
    S.INCIDENT_ASSESSMENT: {S.INCIDENT_RESPONSE, S.SCAN, S.RETURN_TO_BASE, S.LANDING},
    S.INCIDENT_RESPONSE: {S.WAIT_FOR_OPERATOR, S.SCAN, S.RETURN_TO_BASE, S.LANDING},
    S.WAIT_FOR_OPERATOR: {S.SCAN, S.RETURN_TO_BASE, S.LANDING},
    S.RETURN_TO_BASE: {S.LANDING},
    S.LANDING: {S.COMPLETED, S.ABORTED},
    S.COMPLETED: {S.IDLE},
    S.ABORTED: {S.IDLE},
    S.EMERGENCY: {S.IDLE},
}
TERMINAL = {S.COMPLETED, S.ABORTED, S.EMERGENCY}


class IllegalTransition(RuntimeError):
    pass


class StateMachine:
    def __init__(self) -> None:
        self.state = S.IDLE
        self.history: list[tuple[S, S, str]] = []

    def can(self, new: S) -> bool:
        return new is S.EMERGENCY or new in TRANSITIONS[self.state]

    def to(self, new: S, reason: str = "") -> tuple[S, S]:
        if new is self.state:
            return self.state, new
        if not self.can(new):
            raise IllegalTransition(f"{self.state.value} -> {new.value} ({reason})")
        old, self.state = self.state, new
        self.history.append((old, new, reason))
        return old, new
