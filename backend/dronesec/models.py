"""Shared data contracts. Every module talks in these types.

Keep these stable: the dashboard and the REST API serialize them as-is.
"""
from __future__ import annotations

import time
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SavedCamera(BaseModel):
    id: str
    name: str
    ip: str
    username: str


CameraDirection = Literal["left", "right", "up", "down"]
VoiceCue = Literal["entry", "bubble_gun"]


class CameraVoiceStatus(BaseModel):
    linked: bool
    window_s: float


class CameraMove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: CameraDirection


class CameraPosition(BaseModel):
    pan: float = Field(ge=-1, le=1)
    tilt: float = Field(ge=-1, le=1)


class PersonDetection(BaseModel):
    box: tuple[float, float, float, float]
    confidence: float


class AuthStatus(str, Enum):
    AUTHORIZED = "authorized"      # registered badge, allowed in this zone
    UNREGISTERED = "unregistered"  # badge seen, but unknown or not allowed here
    UNVERIFIED = "unverified"      # no badge seen (NOT the same as unauthorized)


class DrillBadge(BaseModel):
    person_index: int
    status: AuthStatus
    reason: Literal["allowed", "wrong_zone", "unknown", "missing", "ambiguous"]
    marker_id: int | None


class CameraDrillResult(BaseModel):
    zone: str
    prop_visible: bool
    badges: list[DrillBadge]


class CameraArrival(BaseModel):
    count: int
    already_in_view: bool


class CameraDetections(BaseModel):
    stream_id: str
    width: int
    height: int
    people: list[PersonDetection]
    drill: CameraDrillResult | None = None
    arrival: CameraArrival | None = None


class CameraIncidentMonitorStatus(BaseModel):
    state: Literal["disabled", "waiting", "monitoring", "unavailable"]
    age_s: float | None = None


class CameraAppearance(BaseModel):
    stream_id: str
    possible_weapon: bool
    bubble_gun: bool = False


class CameraSceneReview(BaseModel):
    stream_id: str
    state: Literal["watching", "reviewing", "reviewed", "unavailable"]
    labels: list[str] = Field(default_factory=list)
    captured_at: float | None = None
    detail: str | None = None
    needs_key: bool = False
    queued: bool = False


class AgentState(str, Enum):
    IDLE = "IDLE"
    PRE_FLIGHT_CHECK = "PRE_FLIGHT_CHECK"
    TAKEOFF = "TAKEOFF"
    PATROL = "PATROL"
    SCAN = "SCAN"
    INCIDENT_ASSESSMENT = "INCIDENT_ASSESSMENT"
    INCIDENT_RESPONSE = "INCIDENT_RESPONSE"
    WAIT_FOR_OPERATOR = "WAIT_FOR_OPERATOR"
    RETURN_TO_BASE = "RETURN_TO_BASE"
    LANDING = "LANDING"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"
    EMERGENCY = "EMERGENCY"


class Severity(str, Enum):
    NONE = "none"
    OBSERVATION = "observation"
    WARNING = "warning"
    INCIDENT = "incident"

    @property
    def rank(self) -> int:
        return ["none", "observation", "warning", "incident"].index(self.value)


class Telemetry(BaseModel):
    connected: bool = False
    flying: bool = False
    battery: int = 100
    height_cm: int = 0
    yaw_deg: int = 0
    x_cm: float = 0.0  # dead-reckoned in sim; unknown (0) on real hardware
    y_cm: float = 0.0
    temperature_c: float | None = None
    ts: float = Field(default_factory=time.time)


class TrackObservation(BaseModel):
    """One tracked person as seen by perception, aggregated over frames."""
    track_id: int
    cls: str = "person"
    confidence: float
    bbox: tuple[float, float, float, float] = (0, 0, 0, 0)  # x1, y1, x2, y2 (pixels)
    marker_id: int | None = None  # badge seen inside / near the bbox
    first_seen: float
    last_seen: float
    frames_seen: int = 1

    @property
    def dwell_s(self) -> float:
        return max(0.0, self.last_seen - self.first_seen)


class RiskFactor(BaseModel):
    name: str
    points: float
    detail: str


class RiskAssessment(BaseModel):
    track_id: int
    checkpoint_id: str
    zone: str
    auth: AuthStatus
    score: float
    severity: Severity
    factors: list[RiskFactor]
    explanation: str
    recommended_action: str
    threshold_incident: float


StaffRole = Literal["supervisor", "security", "manager"]
STAFF_ROLES: tuple[StaffRole, ...] = ("supervisor", "security", "manager")
StaffRouting = Literal["disabled", "unconfigured", "ready"]
PoliceContactReason = Literal["reported_gunfire", "immediate_danger"]


class StaffDelivery(BaseModel):
    status: Literal["disabled", "unconfigured", "pending", "accepted", "failed"]
    updated_at: float


class ResponseSettings(BaseModel):
    police_phone: str | None
    staff: dict[StaffRole, StaffRouting]


class CameraDecisionTrace(BaseModel):
    matched_duration_s: float = Field(ge=0)
    required_duration_s: float = Field(gt=0)
    people_in_trigger_frame: int = Field(ge=1)
    object_threshold: float


CaptureSource = Literal["fixed_camera", "drone_camera", "scripted_sim", "video_input"]


class Incident(BaseModel):
    id: str
    mission_id: str
    created_at: float
    checkpoint_id: str
    zone: str
    type: str                      # restricted_zone_intrusion | unregistered_badge | loitering | ...
    severity: Severity
    score: float
    track_ids: list[int]
    explanation: str
    recommended_action: str
    evidence_path: str | None = None
    summary: str | None = None     # optional LLM-written narrative
    status: str = "open"           # open | acknowledged | confirmed | dismissed
    camera_id: str | None = None
    capture_source: CaptureSource | None = None
    notified: list[str] = Field(default_factory=list)
    staff_deliveries: dict[StaffRole, StaffDelivery] | None = None
    decision_trace: CameraDecisionTrace | None = None
    acknowledged_at: float | None = None
    reviewed_at: float | None = None
    gunfire_reported_at: float | None = None  # Operator attestation, independent of camera analysis.
    police_contacted_at: float | None = None
    police_contact_reason: PoliceContactReason | None = None


class FeedbackVerdict(str, Enum):
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"  # false positive


class Feedback(BaseModel):
    incident_id: str
    verdict: FeedbackVerdict
    note: str = ""
    operator: str = "operator"


class Adaptation(BaseModel):
    """A single bounded, explainable policy change caused by feedback."""
    checkpoint_id: str
    field: str
    old: float
    new: float
    reason: str
    incident_id: str | None = None
    ts: float = Field(default_factory=time.time)


class Event(BaseModel):
    """Envelope pushed to the dashboard over WebSocket."""
    type: str  # state | telemetry | assessment | incident | incident_updated | adaptation | log | mission
    data: dict[str, Any]
    ts: float = Field(default_factory=time.time)
