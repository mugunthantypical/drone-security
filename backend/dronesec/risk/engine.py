"""Transparent, weighted risk scoring. Every point in the score has a named reason.

Design rules (from the project spec):
  * a person being present is not, by itself, suspicious
  * a missing badge is 'unverified', not 'unauthorized'
  * thresholds are per checkpoint and can be nudged (bounded) by operator feedback
"""
from __future__ import annotations

from typing import Any

from ..auth.registry import BadgeRegistry
from ..config import Checkpoint
from ..models import AuthStatus, RiskAssessment, RiskFactor, Severity, TrackObservation

ACTIONS = {
    Severity.NONE: "continue patrol",
    Severity.OBSERVATION: "log and continue patrol",
    Severity.WARNING: "keep observing, extend scan, notify operator",
    Severity.INCIDENT: "capture evidence, sound alarm, notify operator, await acknowledgement",
}


class RiskEngine:
    def __init__(self, cfg: dict[str, Any], registry: BadgeRegistry) -> None:
        self.w = cfg["weights"]
        self.t = cfg["thresholds"]
        self.registry = registry

    def evaluate(self, obs: TrackObservation, cp: Checkpoint, threshold_offset: float = 0.0) -> RiskAssessment:
        w = self.w
        auth, auth_detail = self.registry.check(obs.marker_id, cp.zone)
        f: list[RiskFactor] = [
            RiskFactor(name="person_present", points=w["person_present"], detail="person detected"),
            RiskFactor(name="confidence", points=round(w["confidence"] * obs.confidence, 1),
                       detail=f"detector confidence {obs.confidence:.2f}"),
        ]
        if cp.restricted:
            f.append(RiskFactor(name="restricted_zone", points=w["restricted_zone"],
                                detail=f"{cp.name} is a restricted zone"))
        if auth is AuthStatus.AUTHORIZED:
            f.append(RiskFactor(name="authorized", points=w["authorized"], detail=auth_detail))
        elif auth is AuthStatus.UNREGISTERED:
            f.append(RiskFactor(name="unregistered_marker", points=w["unregistered_marker"], detail=auth_detail))
        elif cp.restricted:  # unverified only matters where access is controlled
            f.append(RiskFactor(name="unverified", points=w["unverified"], detail=auth_detail))
        dwell_pts = min(w["dwell_cap"], obs.dwell_s * w["dwell_per_s"])
        if dwell_pts > 0 and auth is not AuthStatus.AUTHORIZED:
            f.append(RiskFactor(name="dwell", points=round(dwell_pts, 1),
                                detail=f"present for {obs.dwell_s:.0f}s"))

        score = max(0.0, min(100.0, sum(x.points for x in f)))
        incident_t = self.t["incident"] + threshold_offset
        if obs.frames_seen < w["persistence_min_frames"]:
            severity = Severity.NONE  # flicker filter: not enough evidence yet
        elif score >= incident_t:
            severity = Severity.INCIDENT
        elif score >= self.t["warning"]:
            severity = Severity.WARNING
        elif score >= self.t["observation"]:
            severity = Severity.OBSERVATION
        else:
            severity = Severity.NONE

        top = sorted((x for x in f if x.points), key=lambda x: -abs(x.points))[:3]
        explanation = (f"Score {score:.0f}/100 at {cp.name} ({severity.value}, incident threshold "
                       f"{incident_t:.0f}): " + "; ".join(f"{x.detail} ({x.points:+g})" for x in top))
        return RiskAssessment(track_id=obs.track_id, checkpoint_id=cp.id, zone=cp.zone, auth=auth,
                              score=round(score, 1), severity=severity, factors=f,
                              explanation=explanation, recommended_action=ACTIONS[severity],
                              threshold_incident=incident_t)

    @staticmethod
    def classify(a: RiskAssessment) -> str:
        names = {x.name for x in a.factors}
        if "unregistered_marker" in names:
            return "unregistered_badge"
        if "dwell" in names and any(x.name == "dwell" and x.points >= 10 for x in a.factors):
            return "loitering" if "restricted_zone" not in names else "restricted_zone_loitering"
        if "restricted_zone" in names:
            return "restricted_zone_intrusion"
        return "person_observed"
