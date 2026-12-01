import asyncio

from dronesec.models import AgentState as S
from dronesec.models import Feedback, FeedbackVerdict


def run(rt):
    return asyncio.run(rt.agent.run_mission(rt.mission()))


def test_quiet_patrol_completes_and_returns_home(make_rt):
    rt = make_rt("quiet")
    summary = run(rt)
    assert summary["outcome"] == "completed"
    assert summary["incidents"] == []
    t = rt.agent.drone.t
    assert abs(t.x_cm) < 1 and abs(t.y_cm) < 1 and t.yaw_deg == 0  # back at base
    assert rt.agent.drone.log[-1] == "land"


def test_intrusion_raises_one_open_incident(make_rt):
    rt = make_rt("intrusion")
    summary = run(rt)
    assert summary["outcome"] == "completed"
    assert len(summary["incidents"]) == 1
    inc = rt.store.incident(summary["incidents"][0])
    assert inc.severity.value == "incident" and inc.checkpoint_id == "CP-B"
    assert S.WAIT_FOR_OPERATOR in [new for _, new, _ in rt.agent.sm.history]


def test_authorized_staff_raise_nothing(make_rt):
    assert run(make_rt("authorized"))["incidents"] == []


def test_low_battery_aborts_preflight(make_rt):
    rt = make_rt("quiet")
    rt.agent.drone._battery = 30
    assert run(rt)["outcome"].startswith("aborted")
    assert "takeoff" not in rt.agent.drone.log


def test_battery_drain_triggers_early_return(make_rt):
    rt = make_rt("quiet")
    rt.agent.drone.drain_per_s = 3.0  # empties fast
    summary = run(rt)
    states = [new for _, new, _ in rt.agent.sm.history]
    assert S.RETURN_TO_BASE in states or summary["outcome"].startswith("aborted")
    assert rt.agent.drone.t.flying is False


def test_feedback_adapts_next_mission(make_rt):
    rt = make_rt("intrusion")
    inc_id = run(rt)["incidents"][0]
    before = {p.cp.id: p.scan_s for p in rt.agent.planner.plan(rt.mission())}
    changes = rt.adapter.apply(Feedback(incident_id=inc_id, verdict=FeedbackVerdict.CONFIRMED))
    after = {p.cp.id: p.scan_s for p in rt.agent.planner.plan(rt.mission())}
    assert changes and after["CP-B"] > before["CP-B"]
    assert after["CP-A"] == before["CP-A"]
    assert rt.adapter.apply(Feedback(incident_id=inc_id, verdict=FeedbackVerdict.CONFIRMED)) == []  # no double count


def test_adaptation_is_bounded(make_rt):
    rt = make_rt("intrusion")
    for _ in range(12):
        for inc_id in run(rt)["incidents"]:
            rt.adapter.apply(Feedback(incident_id=inc_id, verdict=FeedbackVerdict.DISMISSED))
    pol = rt.store.policy("CP-B")
    assert pol["priority"] >= 0.5 and pol["threshold_offset"] <= 15


def _severities(rt, summary):
    return {(i.checkpoint_id, i.type, i.severity.value) for i in map(rt.store.incident, summary["incidents"])}


def test_unverified_person_in_lobby_is_only_observed(make_rt):
    rt = make_rt("unverified")
    summary = run(rt)
    assert summary["incidents"] == [] and summary["observations"] == 1


def test_loitering_becomes_warning(make_rt):
    rt = make_rt("loitering")
    assert _severities(rt, run(rt)) == {("CP-C", "loitering", "warning")}


def test_unregistered_badge_is_incident(make_rt):
    rt = make_rt("unregistered")
    assert _severities(rt, run(rt)) == {("CP-B", "unregistered_badge", "incident")}
