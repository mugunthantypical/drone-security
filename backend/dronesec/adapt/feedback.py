"""Adaptive feedback: operator verdicts -> bounded, logged per-checkpoint policy changes.

No model retraining. Two knobs per checkpoint, each clamped to config bounds:
  * priority          -> longer scans (and first place in the revisit queue) where incidents were real
  * threshold_offset  -> fewer alerts where the operator keeps dismissing false positives
Every change becomes an Adaptation record with a human-readable reason.
"""
from __future__ import annotations

from typing import Any

from ..models import Adaptation, Feedback, FeedbackVerdict
from ..storage.db import Store


def _clamp(v: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, v)), 3)


class Adapter:
    def __init__(self, cfg: dict[str, Any], store: Store) -> None:
        self.cfg, self.store = cfg, store

    def apply(self, fb: Feedback) -> list[Adaptation]:
        c = self.cfg
        inc = self.store.incident(fb.incident_id)
        if inc is None:
            raise KeyError(fb.incident_id)
        if inc.status in ("confirmed", "dismissed"):
            return []  # one verdict per incident: no double counting
        self.store.save_feedback(fb)
        inc.status = fb.verdict.value
        self.store.save_incident(inc)

        cp = inc.checkpoint_id
        pol = self.store.policy(cp)
        changes: list[Adaptation] = []

        def change(field: str, new: float, reason: str) -> None:
            if new != pol[field]:
                changes.append(Adaptation(checkpoint_id=cp, field=field, old=pol[field], new=new,
                                          reason=reason, incident_id=inc.id))
                pol[field] = new

        if fb.verdict is FeedbackVerdict.CONFIRMED:
            pol["confirmed"] += 1
            change("priority", _clamp(pol["priority"] + c["confirm_priority_step"], c["priority_min"], c["priority_max"]),
                   f"operator confirmed {inc.type} at {cp}; scan this checkpoint longer")
        else:
            pol["dismissed"] += 1
            change("priority", _clamp(pol["priority"] + c["dismiss_priority_step"], c["priority_min"], c["priority_max"]),
                   f"operator dismissed {inc.type} at {cp} as a false positive")
            change("threshold_offset", _clamp(pol["threshold_offset"] + c["dismiss_threshold_step"], 0, c["threshold_offset_max"]),
                   f"raise incident threshold at {cp} to cut false alarms (bounded at +{c['threshold_offset_max']})")

        self.store.save_policy(cp, **pol)
        for a in changes:
            self.store.save_adaptation(a)
        return changes
