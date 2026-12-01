"""Mission planner: applies learned policy to the predefined route.

The physical route is fixed (safety). Adaptation changes how long and how carefully
each checkpoint is scanned (scan time from priority, incident threshold offset).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import Checkpoint, Mission
from ..storage.db import Store


@dataclass
class PlannedCheckpoint:
    cp: Checkpoint
    scan_s: float
    priority: float
    threshold_offset: float
    why: str


class MissionPlanner:
    def __init__(self, adapt_cfg: dict[str, Any], store: Store) -> None:
        self.cfg, self.store = adapt_cfg, store

    def plan(self, mission: Mission) -> list[PlannedCheckpoint]:
        out = []
        for cp in mission.checkpoints:
            pol = self.store.policy(cp.id)
            prio = cp.priority * pol["priority"]
            base = cp.scan_s if cp.scan_s is not None else self.cfg["base_scan_s"]
            scan = round(base * prio, 1)
            why = (f"priority {prio:.2f} (config {cp.priority} x learned {pol['priority']:.2f}; "
                   f"{pol['confirmed']} confirmed, {pol['dismissed']} dismissed) -> scan {scan}s")
            if pol["threshold_offset"]:
                why += f", incident threshold +{pol['threshold_offset']:.0f}"
            out.append(PlannedCheckpoint(cp, scan, prio, pol["threshold_offset"], why))
        return out
