// Mirrors backend/dronesec/models.py. Keep in sync when the contract changes.
export type Severity = "none" | "observation" | "warning" | "incident";

export interface Telemetry {
  connected: boolean;
  flying: boolean;
  battery: number;
  height_cm: number;
  yaw_deg: number;
  x_cm: number;
  y_cm: number;
  temperature_c?: number | null;
  ts?: number;
}

export type StaffRole = "supervisor" | "security" | "manager";
export type StaffRouteStatus = "ready" | "disabled" | "unconfigured";
export type PoliceContactReason = "reported_gunfire" | "immediate_danger";

export interface StaffDelivery {
  status: "pending" | "accepted" | "failed" | "disabled" | "unconfigured";
  updated_at: number;
}

export interface ResponseSettings {
  police_phone: string | null;
  staff: Record<StaffRole, StaffRouteStatus>;
}

export interface CameraDecisionTrace {
  matched_duration_s: number;
  required_duration_s: number;
  people_in_trigger_frame: number;
  object_threshold: number;
}

export interface Incident {
  id: string;
  mission_id: string;
  camera_id?: string | null;
  capture_source?: "fixed_camera" | "drone_camera" | "scripted_sim" | "video_input" | null;
  created_at: number;
  checkpoint_id: string;
  zone: string;
  type: string;
  severity: Severity;
  score: number;
  explanation: string;
  recommended_action: string;
  evidence_path: string | null;
  summary: string | null;
  status: "open" | "acknowledged" | "confirmed" | "dismissed" | "escalated";
  notified: string[];
  decision_trace?: CameraDecisionTrace | null;
  staff_deliveries?: Partial<Record<StaffRole, StaffDelivery>> | null;
  acknowledged_at?: number | null;
  reviewed_at?: number | null;
  gunfire_reported_at?: number | null;
  police_contacted_at?: number | null;
  police_contact_reason?: PoliceContactReason | null;
}

export interface PlanItem {
  checkpoint: string;
  name: string;
  zone: string;
  restricted: boolean;
  scan_s: number;
  priority: number;
  threshold_offset: number;
  why: string;
}

export interface Adaptation {
  checkpoint_id: string;
  field: string;
  old: number;
  new: number;
  reason: string;
  ts: number;
}

export interface Status {
  mode: string;
  state: string;
  busy: boolean;
  mission_id: string | null;
  checkpoint: string | null;
  telemetry: Telemetry | null;
  estop_latched: boolean;
  summary?: { mission?: string; outcome?: string };
}

export interface BusEvent {
  type: "state" | "telemetry" | "assessment" | "incident" | "incident_updated" | "adaptation" | "log" | "mission";
  data: Record<string, any>;
  ts: number;
}

export interface NearbyCamera {
  ip: string;
  name: string;
}

export interface CameraSettings extends NearbyCamera {
  username: string;
  password?: string;
}

export type CameraIncidentMonitorState = "disabled" | "waiting" | "monitoring" | "unavailable";

export interface CameraStatus extends Omit<CameraSettings, "password"> {
  position_poll_interval_ms?: number;
  id: string;
  state: "disconnected" | "connecting" | "live" | "offline" | "error";
  message: string;
  stream_id: string | null;
  incident_monitor?: { state: CameraIncidentMonitorState; age_s: number | null };
}

export interface CameraDetections {
  stream_id: string;
  width: number;
  height: number;
  people: { box: [number, number, number, number]; confidence: number }[];
  arrival?: { count: number; already_in_view: boolean } | null;
  drill?: {
    zone: string;
    prop_visible: boolean;
    badges: DrillBadge[];
  } | null;
}

export type CameraDirection = "left" | "right" | "up" | "down";
export type VoiceCue = "entry" | "bubble_gun";
export interface CameraVoiceStatus {
  linked: boolean;
  window_s: number;
}
export interface CameraPosition {
  pan: number;
  tilt: number;
}

export interface CameraAppearance {
  stream_id: string;
  possible_weapon: boolean;
  bubble_gun?: boolean;
}

export type SceneLabel = "squid_game_mask" | "badge" | "toy_gun" | "bubble_gun" | "gun_shaped_object";
export type CameraReviewMode = "off" | "standard" | "pulse";

export interface CameraSceneReview {
  stream_id: string;
  state: "watching" | "reviewing" | "reviewed" | "unavailable";
  labels: SceneLabel[];
  captured_at?: number | null;
  detail?: string | null;
  needs_key?: boolean;
  queued?: boolean;
}

export interface DrillBadge {
  person_index: number;
  status: "authorized" | "unverified" | "unregistered";
  marker_id: number | null;
  reason: "allowed" | "wrong_zone" | "unknown" | "missing" | "ambiguous";
}
