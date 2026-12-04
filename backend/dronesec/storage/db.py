"""SQLite persistence via SQLAlchemy 2.0. Records are stored as typed rows + JSON payloads."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Float, Integer, String, and_, create_engine, func, or_, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from ..models import Adaptation, Feedback, Incident, PoliceContactReason, SavedCamera, StaffDelivery, StaffRole


class Base(DeclarativeBase):
    pass


class CameraRow(Base):
    __tablename__ = "cameras"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    ip: Mapped[str] = mapped_column(String, unique=True)
    username: Mapped[str] = mapped_column(String)


class MissionRow(Base):
    __tablename__ = "missions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    mode: Mapped[str] = mapped_column(String)
    started_at: Mapped[float] = mapped_column(Float)
    ended_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome: Mapped[str] = mapped_column(String, default="running")
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class IncidentRow(Base):
    __tablename__ = "incidents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    mission_id: Mapped[str] = mapped_column(String, index=True)
    checkpoint_id: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str] = mapped_column(String, default="open")
    created_at: Mapped[float] = mapped_column(Float)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class FeedbackRow(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(String, index=True)
    verdict: Mapped[str] = mapped_column(String)
    note: Mapped[str] = mapped_column(String, default="")
    operator: Mapped[str] = mapped_column(String, default="operator")
    ts: Mapped[float] = mapped_column(Float, default=time.time)


class PolicyRow(Base):
    """Learned, bounded per-checkpoint policy. Survives restarts: this is the 'memory'."""
    __tablename__ = "checkpoint_policies"
    checkpoint_id: Mapped[str] = mapped_column(String, primary_key=True)
    priority: Mapped[float] = mapped_column(Float, default=1.0)
    threshold_offset: Mapped[float] = mapped_column(Float, default=0.0)
    confirmed: Mapped[int] = mapped_column(Integer, default=0)
    dismissed: Mapped[int] = mapped_column(Integer, default=0)


class AdaptationRow(Base):
    __tablename__ = "adaptations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    checkpoint_id: Mapped[str] = mapped_column(String, index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    ts: Mapped[float] = mapped_column(Float)


class Store:
    def __init__(self, url: str) -> None:
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////") and url != "sqlite:///:memory:":
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, future=True)
        Base.metadata.create_all(self.engine)

    def cameras(self) -> list[SavedCamera]:
        with Session(self.engine) as s:
            return [SavedCamera.model_validate(row, from_attributes=True)
                    for row in s.scalars(select(CameraRow).order_by(CameraRow.name, CameraRow.id))]

    def save_camera(self, camera: SavedCamera) -> None:
        with Session(self.engine) as s, s.begin():
            s.merge(CameraRow(**camera.model_dump()))

    def remove_camera(self, camera_id: str) -> None:
        with Session(self.engine) as s, s.begin():
            camera = s.get(CameraRow, camera_id)
            if camera is not None:
                s.delete(camera)

    # missions
    def mission_started(self, mission_id: str, name: str, mode: str) -> None:
        with Session(self.engine) as s, s.begin():
            s.add(MissionRow(id=mission_id, name=name, mode=mode, started_at=time.time()))

    def mission_ended(self, mission_id: str, outcome: str, summary: dict[str, Any]) -> None:
        with Session(self.engine) as s, s.begin():
            row = s.get(MissionRow, mission_id)
            if row:
                row.ended_at, row.outcome, row.summary = time.time(), outcome, summary

    def missions(self, limit: int = 20) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            rows = s.scalars(select(MissionRow).order_by(MissionRow.started_at.desc()).limit(limit))
            return [{"id": r.id, "name": r.name, "mode": r.mode, "started_at": r.started_at,
                     "ended_at": r.ended_at, "outcome": r.outcome, "summary": r.summary} for r in rows]

    # incidents
    def save_incident(self, inc: Incident) -> None:
        with Session(self.engine) as s, s.begin():
            s.merge(IncidentRow(id=inc.id, mission_id=inc.mission_id, checkpoint_id=inc.checkpoint_id,
                                status=inc.status, created_at=inc.created_at,
                                data=json.loads(inc.model_dump_json())))

    def incident(self, incident_id: str) -> Incident | None:
        with Session(self.engine) as s:
            row = s.get(IncidentRow, incident_id)
            return Incident(**row.data) if row else None

    def incidents(self, limit: int = 50, *, live_only: bool = False) -> list[Incident]:
        statement = select(IncidentRow)
        if live_only:
            camera_id = func.json_extract(IncidentRow.data, "$.camera_id")
            capture_source = func.json_extract(IncidentRow.data, "$.capture_source")
            fixed_camera = and_(func.trim(camera_id) != "",
                                or_(capture_source.is_(None), capture_source == "fixed_camera"))
            statement = statement.where(or_(fixed_camera, capture_source == "drone_camera"))
        with Session(self.engine) as s:
            rows = s.scalars(statement.order_by(IncidentRow.created_at.desc()).limit(limit))
            return [Incident(**r.data) for r in rows]

    def acknowledge_incident(self, incident_id: str) -> None:
        with Session(self.engine) as s, s.begin():
            s.execute(update(IncidentRow).where(IncidentRow.id == incident_id, IncidentRow.status == "open")
                      .values(status="acknowledged", data=func.json_set(IncidentRow.data, "$.status", "acknowledged",
                                                                       "$.acknowledged_at", time.time())))

    def set_incident_notifications(self, incident_id: str, notified: list[str],
                                   deliveries: dict[StaffRole, StaffDelivery]) -> None:
        staff_json = json.dumps({role: delivery.model_dump() for role, delivery in deliveries.items()})
        with Session(self.engine) as s, s.begin():
            s.execute(update(IncidentRow).where(IncidentRow.id == incident_id)
                      .values(data=func.json_set(IncidentRow.data, "$.notified", func.json(json.dumps(notified)),
                                                 "$.staff_deliveries", func.json(staff_json))))

    def record_gunfire(self, incident_id: str) -> bool:
        with Session(self.engine) as s, s.begin():
            result = s.execute(update(IncidentRow).where(
                IncidentRow.id == incident_id,
                func.json_extract(IncidentRow.data, "$.camera_id").is_not(None),
                func.json_extract(IncidentRow.data, "$.type") == "possible_firearm",
                func.json_extract(IncidentRow.data, "$.gunfire_reported_at").is_(None),
            ).values(data=func.json_set(IncidentRow.data, "$.gunfire_reported_at", time.time())))
            return result.rowcount == 1

    def record_police_contact(self, incident_id: str, reason: PoliceContactReason | None) -> bool:
        with Session(self.engine) as s, s.begin():
            result = s.execute(update(IncidentRow).where(
                IncidentRow.id == incident_id,
                func.json_extract(IncidentRow.data, "$.camera_id").is_not(None),
                func.json_extract(IncidentRow.data, "$.type") == "possible_firearm",
                or_(IncidentRow.status == "confirmed",
                    func.json_extract(IncidentRow.data, "$.gunfire_reported_at").is_not(None)),
                func.json_extract(IncidentRow.data, "$.police_contacted_at").is_(None),
            ).values(data=func.json_set(IncidentRow.data, "$.police_contacted_at", time.time(),
                                       "$.police_contact_reason", reason)))
            return result.rowcount == 1

    # feedback + adaptation
    def record_feedback(self, fb: Feedback) -> Incident | None:
        reviewed_at = time.time()
        with Session(self.engine) as s, s.begin():
            result = s.execute(update(IncidentRow).where(IncidentRow.id == fb.incident_id,
                                                         IncidentRow.status.not_in(("confirmed", "dismissed")))
                               .values(status=fb.verdict.value,
                                       data=func.json_set(IncidentRow.data, "$.status", fb.verdict.value,
                                                          "$.reviewed_at", reviewed_at)))
            row = s.get(IncidentRow, fb.incident_id)
            if row is None:
                raise KeyError(fb.incident_id)
            if result.rowcount == 0:
                return None
            s.add(FeedbackRow(incident_id=fb.incident_id, verdict=fb.verdict.value, note=fb.note,
                              operator=fb.operator, ts=reviewed_at))
            return Incident.model_validate(row.data)

    def policy(self, checkpoint_id: str) -> dict[str, float]:
        with Session(self.engine) as s:
            row = s.get(PolicyRow, checkpoint_id)
            if row is None:
                return {"priority": 1.0, "threshold_offset": 0.0, "confirmed": 0, "dismissed": 0}
            return {"priority": row.priority, "threshold_offset": row.threshold_offset,
                    "confirmed": row.confirmed, "dismissed": row.dismissed}

    def policies(self) -> dict[str, dict[str, float]]:
        with Session(self.engine) as s:
            return {r.checkpoint_id: {"priority": r.priority, "threshold_offset": r.threshold_offset,
                                      "confirmed": r.confirmed, "dismissed": r.dismissed}
                    for r in s.scalars(select(PolicyRow))}

    def save_policy(self, checkpoint_id: str, **values: float) -> None:
        with Session(self.engine) as s, s.begin():
            row = s.get(PolicyRow, checkpoint_id) or PolicyRow(checkpoint_id=checkpoint_id, priority=1.0,
                                                                threshold_offset=0.0, confirmed=0, dismissed=0)
            for k, v in values.items():
                setattr(row, k, v)
            s.merge(row)

    def save_adaptation(self, a: Adaptation) -> None:
        with Session(self.engine) as s, s.begin():
            s.add(AdaptationRow(checkpoint_id=a.checkpoint_id, data=json.loads(a.model_dump_json()), ts=a.ts))

    def adaptations(self, limit: int = 50) -> list[Adaptation]:
        with Session(self.engine) as s:
            rows = s.scalars(select(AdaptationRow).order_by(AdaptationRow.id.desc()).limit(limit))
            return [Adaptation(**r.data) for r in rows]
