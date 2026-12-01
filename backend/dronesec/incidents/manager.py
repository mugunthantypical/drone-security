"""Turns a risk assessment into an Incident with evidence, then fans out notifications."""
from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any

from ..models import Incident, RiskAssessment, Severity
from ..notify.base import Notifier
from ..risk.engine import RiskEngine
from ..storage.db import Store

log = logging.getLogger("dronesec.incidents")


class IncidentManager:
    def __init__(self, store: Store, evidence_dir: Path, notifiers: list[Notifier],
                 min_notify: Severity = Severity.WARNING, summarizer: Any | None = None) -> None:
        self.store = store
        self.evidence_dir = evidence_dir
        self.notifiers = notifiers
        self.min_notify = min_notify
        self.summarizer = summarizer
        evidence_dir.mkdir(parents=True, exist_ok=True)

    def _save_evidence(self, inc: Incident, a: RiskAssessment, frame: Any | None) -> str:
        base = self.evidence_dir / inc.id
        if frame is not None:
            try:
                import cv2
                cv2.imwrite(str(base.with_suffix(".jpg")), frame)
                return base.with_suffix(".jpg").name
            except Exception:
                log.exception("snapshot failed; falling back to JSON evidence")
        base.with_suffix(".json").write_text(json.dumps(
            {"incident": json.loads(inc.model_dump_json()), "assessment": json.loads(a.model_dump_json())}, indent=2))
        return base.with_suffix(".json").name

    async def raise_incident(self, mission_id: str, a: RiskAssessment, frame: Any | None) -> Incident:
        inc = Incident(id=f"INC-{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:4]}", mission_id=mission_id,
                       created_at=time.time(), checkpoint_id=a.checkpoint_id, zone=a.zone,
                       type=RiskEngine.classify(a), severity=a.severity, score=a.score,
                       track_ids=[a.track_id], explanation=a.explanation,
                       recommended_action=a.recommended_action)
        inc.evidence_path = self._save_evidence(inc, a, frame)
        if self.summarizer is not None:
            inc.summary = await self.summarizer.summarize(inc)
        if a.severity.rank >= self.min_notify.rank:
            for n in self.notifiers:
                try:
                    if await n.send(inc, self.evidence_dir / inc.evidence_path if inc.evidence_path else None):
                        inc.notified.append(n.name)
                except Exception:  # notification failure never touches flight
                    log.exception("notifier %s failed", n.name)
        self.store.save_incident(inc)
        return inc
