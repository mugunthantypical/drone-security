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
}

export interface Incident {
  camera_id?: string | null;
  delivery?: Record<string, string>;
  scan_before_s?: number | null;
  scan_after_s?: number | null;
  id: string;
  mission_id: string;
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

export interface DoorwayStatus {
  badge_message?: string | null;
  armed: boolean;
  state: string;
  reason: string | null;
  remaining_s: number | null;
  prompt: string | null;
  prompt_output: "laptop" | "camera";
  notice: string | null;
  incident_id: string | null;
  message: string;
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
}

export interface BusEvent {
  type: "state" | "telemetry" | "assessment" | "incident" | "adaptation" | "log" | "mission";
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

export interface CameraStatus extends Omit<CameraSettings, "password"> {
  id: string;
  state: "disconnected" | "connecting" | "live" | "offline" | "error";
  message: string;
  stream_id: string | null;
}

export interface CameraDetections {
  badge_verdict?: "authorized" | "unauthorized" | "unknown" | null;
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
