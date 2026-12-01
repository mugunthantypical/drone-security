"""The autonomous security agent: runs one patrol mission end to end.

Control layering (top can never bypass bottom):
    operator (start / ack / feedback / E-STOP)
    SecurityAgent        - decides what to do next from mission + risk assessments
    SafetyGuard          - validates every command, watchdog can land / kill at any time
    DroneAdapter         - sim / Tello / ESP32
Perception and risk only produce *assessments*. Motor commands only come from the
mission file, the return path (inverse of executed moves) and land/emergency.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

from ..bus import EventBus
from ..clock import Clock
from ..config import Mission
from ..drone.base import Command, DroneAdapter, DroneError
from ..incidents.manager import IncidentManager
from ..mission.planner import MissionPlanner, PlannedCheckpoint
from ..models import AgentState as S
from ..models import Incident, RiskAssessment, Severity, Telemetry
from ..risk.engine import RiskEngine
from ..safety.guard import SafetyAction, SafetyGuard, SafetyViolation
from ..storage.db import Store
from ..vision.perception import Perception
from .state_machine import StateMachine

log = logging.getLogger("dronesec.agent")


class ReturnRequested(Exception):
    pass


class SecurityAgent:
    def __init__(self, *, drone: DroneAdapter, perception: Perception, guard: SafetyGuard,
                 risk: RiskEngine, incidents: IncidentManager, planner: MissionPlanner,
                 store: Store, bus: EventBus, clock: Clock, settings: dict[str, Any], mode: str) -> None:
        self.drone, self.perception, self.guard, self.risk = drone, perception, guard, risk
        self.incidents, self.planner, self.store, self.bus, self.clock = incidents, planner, store, bus, clock
        self.settings, self.mode = settings, mode
        self.tick_s = settings["clock"]["tick_s"]
        self.sm = StateMachine()
        self.telemetry: Telemetry | None = None
        self.mission_id: str | None = None
        self.current_cp: str | None = None
        self.executed: list[Command] = []
        self._return_reason: str | None = None
        self._acked: set[str] = set()
        self._task: asyncio.Task | None = None
        self.summary: dict[str, Any] = {}

    # ------------------------------------------------------------------ public API
    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, mission: Mission) -> asyncio.Task:
        if self.busy:
            raise RuntimeError("a mission is already running")
        self._task = asyncio.create_task(self.run_mission(mission))
        return self._task

    async def emergency_stop(self, reason: str = "operator E-STOP") -> None:
        """Bypasses everything: latch, cut motors, cancel the mission."""
        self.guard.trigger_estop()
        try:
            await self.drone.emergency()
        finally:
            if self._task and not self._task.done():
                self._task.cancel()
            await self._state(S.EMERGENCY, reason)

    def request_return(self, reason: str = "operator requested return") -> None:
        self._return_reason = reason

    def acknowledge(self, incident_id: str) -> None:
        self._acked.add(incident_id)

    # ------------------------------------------------------------------ helpers
    async def _state(self, new: S, reason: str = "") -> None:
        old, _ = self.sm.to(new, reason)
        if old is not new:
            log.info("%s -> %s %s", old.value, new.value, f"({reason})" if reason else "")
            await self.bus.publish("state", {"from": old.value, "to": new.value, "reason": reason,
                                             "mission_id": self.mission_id, "checkpoint": self.current_cp})

    async def _poll_telemetry(self) -> Telemetry | None:
        try:
            self.telemetry = await self.drone.telemetry()
            self.guard.telemetry_ok()
            await self.bus.publish("telemetry", self.telemetry.model_dump())
        except DroneError as e:
            log.warning("telemetry failed: %s", e)
        return self.telemetry

    async def _safety_check(self) -> None:
        """Called every tick and between commands. Raises to unwind the mission."""
        t = await self._poll_telemetry()
        v = self.guard.watchdog(t, flying=bool(t and t.flying))
        if v.action is SafetyAction.EMERGENCY:
            if self.sm.state is not S.EMERGENCY:
                await self.drone.emergency()
                await self._state(S.EMERGENCY, v.reason)
            raise asyncio.CancelledError(v.reason)
        if v.action is SafetyAction.LAND_NOW:
            raise SafetyViolation(v.reason)
        if v.action is SafetyAction.RETURN and not self._return_reason:
            self._return_reason = v.reason
        if self._return_reason and self.sm.state not in (S.RETURN_TO_BASE, S.LANDING):
            raise ReturnRequested(self._return_reason)

    async def _fly(self, text: str, returning: bool = False) -> None:
        cmd = Command.parse(text)
        if not returning:
            await self._safety_check()
        self.guard.check_command(cmd, self.telemetry or Telemetry(), returning=returning)
        await self.bus.publish("log", {"msg": f"command: {cmd}"})
        await self.drone.execute(cmd)
        self.guard.record(cmd)
        if not returning:
            self.executed.append(cmd)

    # ------------------------------------------------------------------ mission
    async def run_mission(self, mission: Mission) -> dict[str, Any]:
        self.mission_id = time.strftime("M-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        if self.sm.state is not S.IDLE:
            self.sm.to(S.IDLE, "new mission")
        self.executed, self._return_reason, self._acked = [], None, set()
        self.guard.reset()
        plan = self.planner.plan(mission)
        self.summary = {"mission_id": self.mission_id, "mission": mission.name, "mode": self.mode,
                        "plan": [{"checkpoint": p.cp.id, "scan_s": p.scan_s, "priority": p.priority,
                                  "threshold_offset": p.threshold_offset, "why": p.why} for p in plan],
                        "incidents": [], "observations": 0, "outcome": "running"}
        self.store.mission_started(self.mission_id, mission.name, self.mode)
        await self.bus.publish("mission", {"event": "started", **self.summary})
        try:
            await self._state(S.PRE_FLIGHT_CHECK)
            await self.drone.connect()
            t = await self._poll_telemetry() or Telemetry()
            problems = self.guard.preflight(t)
            if problems:
                await self._state(S.ABORTED, "; ".join(problems))
                return await self._finish("aborted: " + "; ".join(problems))
            self.guard.mission_started = time.monotonic()

            await self._state(S.TAKEOFF)
            await self.drone.takeoff()
            try:
                for p in plan:
                    await self._visit(p)
            except ReturnRequested as r:
                log.warning("returning early: %s", r)
            await self._state(S.RETURN_TO_BASE, self._return_reason or "patrol complete")
            self.current_cp = "BASE"
            for cmd in reversed(self.executed):
                await self._fly(str(cmd.inverse()), returning=True)
            await self._state(S.LANDING)
            await self.drone.land()
            await self._poll_telemetry()
            await self._state(S.COMPLETED)
            return await self._finish("completed")
        except SafetyViolation as e:
            log.error("safety: %s -> landing in place", e)
            await self.bus.publish("log", {"msg": f"SAFETY: {e}; landing in place", "level": "error"})
            if self.sm.state is not S.LANDING:
                await self._state(S.LANDING, str(e))
            await self.drone.land()
            await self._state(S.ABORTED, str(e))
            return await self._finish(f"aborted: {e}")
        except asyncio.CancelledError:
            return await self._finish("emergency")
        except DroneError as e:
            log.error("drone error: %s", e)
            if self.telemetry and self.telemetry.flying:
                # Prefer a controlled landing; cut motors only if even that fails.
                try:
                    if self.sm.can(S.LANDING):
                        await self._state(S.LANDING, f"drone error: {e}")
                    await self.drone.land()
                except DroneError:
                    self.guard.trigger_estop()
                    await self.drone.emergency()
                    await self._state(S.EMERGENCY, f"land failed after: {e}")
                    return await self._finish(f"emergency: {e}")
            if self.sm.can(S.ABORTED):
                await self._state(S.ABORTED, str(e))
            return await self._finish(f"aborted: {e}")

    async def _finish(self, outcome: str) -> dict[str, Any]:
        self.summary["outcome"] = outcome
        self.store.mission_ended(self.mission_id or "?", outcome, self.summary)
        await self.bus.publish("mission", {"event": "ended", **self.summary})
        return self.summary

    async def _visit(self, p: PlannedCheckpoint) -> None:
        cp = p.cp
        await self._state(S.PATROL, f"to {cp.id}")
        self.current_cp = cp.id
        for text in cp.approach:
            await self._fly(text)
        await self._state(S.SCAN, f"{cp.id}: {p.why}")
        self.perception.begin_checkpoint(cp)
        raised: dict[int, Incident] = {}
        observed: set[int] = set()
        deadline = self.clock.now() + p.scan_s
        extended = False
        while self.clock.now() < deadline:
            await self._safety_check()
            for obs in await self.perception.observe():
                a = self.risk.evaluate(obs, cp, p.threshold_offset)
                await self.bus.publish("assessment", a.model_dump(mode="json"))
                if a.severity is Severity.OBSERVATION and obs.track_id not in observed:
                    observed.add(obs.track_id)
                    self.summary["observations"] += 1
                if a.severity.rank < Severity.WARNING.rank:
                    continue
                prev = raised.get(obs.track_id)
                if prev is not None and a.severity.rank <= prev.severity.rank:
                    continue  # already handled at this level
                inc = await self._respond(a, prev)
                raised[obs.track_id] = inc
                if a.severity is Severity.WARNING and not extended:
                    deadline += p.scan_s * 0.5  # autonomous decision: look longer
                    extended = True
                    await self.bus.publish("log", {"msg": f"warning at {cp.id}: extending scan by {p.scan_s * 0.5:.1f}s"})
                if a.severity is Severity.INCIDENT:
                    await self._wait_for_operator(inc)
                    if self.sm.state is not S.SCAN:
                        await self._state(S.SCAN, "resume scan")
            await self.clock.sleep(self.tick_s)

    async def _respond(self, a: RiskAssessment, prev: Incident | None) -> Incident:
        await self._state(S.INCIDENT_ASSESSMENT, f"track {a.track_id} score {a.score:.0f}")
        if a.severity is Severity.INCIDENT:
            await self._state(S.INCIDENT_RESPONSE, a.explanation)
        inc = await self.incidents.raise_incident(self.mission_id or "?", a, self.perception.snapshot())
        if prev is not None:
            self.summary["incidents"] = [i for i in self.summary["incidents"] if i != prev.id]
            prev.status = "escalated"
            self.store.save_incident(prev)
        self.summary["incidents"].append(inc.id)
        await self.bus.publish("incident", inc.model_dump(mode="json"))
        if a.severity is Severity.WARNING:
            await self._state(S.SCAN, "warning logged, keep observing")
        return inc

    async def _wait_for_operator(self, inc: Incident) -> None:
        await self._state(S.WAIT_FOR_OPERATOR, f"{inc.id} awaiting acknowledgement (hovering)")
        until = self.clock.now() + self.settings["safety"]["operator_ack_timeout_s"]
        while self.clock.now() < until and inc.id not in self._acked:
            await self._safety_check()
            await self.clock.sleep(self.tick_s)
        msg = "acknowledged" if inc.id in self._acked else "ack timeout, continuing patrol (incident stays open)"
        await self.bus.publish("log", {"msg": f"{inc.id}: {msg}"})
