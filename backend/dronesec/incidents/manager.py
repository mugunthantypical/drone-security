"""Turns a risk assessment into an Incident with evidence, then fans out notifications."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..bus import EventBus
from ..models import (STAFF_ROLES, CameraDecisionTrace, CaptureSource, Incident, RiskAssessment, SavedCamera, Severity,
                      StaffDelivery, StaffRole, StaffRouting)
from ..notify.base import AlarmNotifier, ConsoleNotifier, Notifier
from ..risk.engine import RiskEngine
from ..storage.db import Store

if TYPE_CHECKING:
    from ..notify.telegram import TelegramNotifier


log = logging.getLogger("dronesec.incidents")


class CameraIncidentNotSaved(RuntimeError):
    """The camera report could not be persisted or published."""


class IncidentManager:
    def __init__(self, store: Store, evidence_dir: Path, notifiers: list[Notifier],
                 min_notify: Severity = Severity.WARNING, summarizer: Any | None = None, *,
                 camera_notifiers: list[TelegramNotifier] | None = None, camera_telegram_enabled: bool = False,
                 patrol_capture_source: CaptureSource | None = None) -> None:
        self.store = store
        self.evidence_dir = evidence_dir
        self.notifiers = notifiers
        self.camera_notifiers = camera_notifiers or []
        self.camera_telegram_enabled = camera_telegram_enabled
        self.patrol_capture_source = patrol_capture_source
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

    @staticmethod
    def _discard_camera_evidence(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("could not clean up unreferenced camera evidence %s", path.name)

    def _save_camera_evidence(self, incident_id: str, jpeg: bytes) -> Path | None:
        path = self.evidence_dir / f"{incident_id}.jpg"
        try:
            path.write_bytes(jpeg)
        except OSError:
            log.warning("could not save camera evidence for %s", incident_id)
            self._discard_camera_evidence(path)
            return None
        return path

    def camera_staff_settings(self) -> dict[StaffRole, StaffRouting]:
        if not self.camera_telegram_enabled:
            return dict.fromkeys(STAFF_ROLES, "disabled")
        destinations = {role for notifier in self.camera_notifiers for role in notifier.camera_roles}
        return {role: "ready" if role in destinations else "unconfigured" for role in STAFF_ROLES}

    async def report_camera_incident(
        self, camera: SavedCamera, jpeg: bytes, people: int, bus: EventBus, *,
        decision_trace: CameraDecisionTrace | None = None,
    ) -> Incident:
        if people < 1:
            raise ValueError("A camera incident requires at least one person in the frame.")
        subject = "one person" if people == 1 else f"{people} people"
        created_at = time.time()
        deliveries = {
            role: StaffDelivery(status="pending" if state == "ready" else state, updated_at=created_at)
            for role, state in self.camera_staff_settings().items()
        }
        inc = Incident(
            id=f"CAM-{uuid.uuid4().hex}",
            mission_id=camera.id,
            created_at=created_at,
            camera_id=camera.id,
            capture_source="fixed_camera",
            checkpoint_id=camera.name,
            zone="Fixed camera",
            type="possible_firearm",
            severity=Severity.INCIDENT,
            score=0.0,
            track_ids=[],
            explanation=f"Local detection found {subject} and a gun-shaped object in the same camera frame.",
            recommended_action="Review the camera and verify the situation.",
            staff_deliveries=deliveries,
            decision_trace=decision_trace,
        )
        evidence = self._save_camera_evidence(inc.id, jpeg)
        if evidence is not None:
            inc.evidence_path = evidence.name
        try:
            self.store.save_incident(inc)
        except Exception as exc:
            if evidence is not None:
                self._discard_camera_evidence(evidence)
            raise CameraIncidentNotSaved("Could not save the camera incident.") from exc
        await bus.publish("incident", inc.model_dump(mode="json"))

        destinations: list[tuple[Notifier, tuple[StaffRole, ...]]] = [
            (notifier, ()) for notifier in self.notifiers if isinstance(notifier, (ConsoleNotifier, AlarmNotifier))
        ]
        if self.camera_telegram_enabled:
            destinations.extend((notifier, notifier.camera_roles) for notifier in self.camera_notifiers)
        notified: list[str] = []
        updated = False
        try:
            for notifier, roles in destinations:
                try:
                    accepted = await notifier.send(inc, None)
                except Exception as exc:
                    log.warning("camera notifier %s failed (%s)", notifier.name, type(exc).__name__)
                    accepted = False
                if accepted:
                    notified.append(notifier.name)
                completed_at = time.time()
                for role in roles:
                    deliveries[role] = StaffDelivery(status="accepted" if accepted else "failed", updated_at=completed_at)
                if accepted or roles:
                    self.store.set_incident_notifications(inc.id, notified, deliveries)
                    updated = True
        except asyncio.CancelledError:
            interrupted_at = time.time()
            for role, delivery in deliveries.items():
                if delivery.status == "pending":
                    deliveries[role] = StaffDelivery(status="failed", updated_at=interrupted_at)
            self.store.set_incident_notifications(inc.id, notified, deliveries)
            raise
        inc = self.store.incident(inc.id) or inc
        if updated:
            await bus.publish("incident_updated", inc.model_dump(mode="json"))
        return inc

    async def raise_incident(self, mission_id: str, a: RiskAssessment, frame: Any | None) -> Incident:
        inc = Incident(id=f"INC-{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:4]}", mission_id=mission_id,
                       created_at=time.time(), checkpoint_id=a.checkpoint_id, zone=a.zone,
                       capture_source=self.patrol_capture_source,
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
