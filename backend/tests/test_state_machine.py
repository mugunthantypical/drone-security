import pytest

from dronesec.agent.state_machine import IllegalTransition, StateMachine
from dronesec.models import AgentState as S


def test_happy_path():
    sm = StateMachine()
    for s in [S.PRE_FLIGHT_CHECK, S.TAKEOFF, S.PATROL, S.SCAN, S.INCIDENT_ASSESSMENT,
              S.INCIDENT_RESPONSE, S.WAIT_FOR_OPERATOR, S.SCAN, S.RETURN_TO_BASE, S.LANDING, S.COMPLETED]:
        sm.to(s)
    assert sm.state is S.COMPLETED


def test_cannot_skip_preflight():
    with pytest.raises(IllegalTransition):
        StateMachine().to(S.TAKEOFF)


def test_emergency_always_allowed():
    sm = StateMachine()
    sm.to(S.PRE_FLIGHT_CHECK)
    sm.to(S.EMERGENCY)
    assert sm.state is S.EMERGENCY
