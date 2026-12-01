"""Perception interface + scripted (sim) implementation.

The agent calls `begin_checkpoint(cp)` when a scan starts and `observe()` each tick.
It receives a list of TrackObservation regardless of where they came from
(scripted scenario, recorded video, or live drone video).
"""
from __future__ import annotations

import abc
from typing import Any

from ..clock import Clock
from ..config import Checkpoint
from ..models import TrackObservation


class Perception(abc.ABC):
    @abc.abstractmethod
    def begin_checkpoint(self, cp: Checkpoint) -> None: ...

    @abc.abstractmethod
    async def observe(self) -> list[TrackObservation]: ...

    def snapshot(self) -> Any | None:
        """Latest annotated frame (numpy BGR) for evidence, if there is one."""
        return None


class ScriptedPerception(Perception):
    """Emits people from config/scenarios.yaml. No camera, no model, fully deterministic."""

    def __init__(self, scenario: dict[str, list[dict[str, Any]]], clock: Clock) -> None:
        self.scenario = scenario or {}
        self.clock = clock
        self.cp: Checkpoint | None = None
        self.t0 = 0.0
        self.tracks: dict[int, TrackObservation] = {}

    def begin_checkpoint(self, cp: Checkpoint) -> None:
        self.cp, self.t0, self.tracks = cp, self.clock.now(), {}

    async def observe(self) -> list[TrackObservation]:
        if self.cp is None:
            return []
        t = self.clock.now() - self.t0
        now = self.clock.now()
        visible = []
        for p in self.scenario.get(self.cp.id, []):
            if not p["appear"] <= t < p["leave"]:
                continue
            tid = p["track"]
            obs = self.tracks.get(tid)
            if obs is None:
                obs = TrackObservation(track_id=tid, confidence=p.get("confidence", 0.8),
                                       bbox=(220, 120, 420, 470), marker_id=p.get("marker"),
                                       first_seen=now, last_seen=now)
                self.tracks[tid] = obs
            else:
                obs.last_seen, obs.frames_seen = now, obs.frames_seen + 1
            visible.append(obs.model_copy())
        return visible
