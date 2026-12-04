import type { Adaptation, BusEvent, CameraAppearance, CameraDetections, CameraDirection, CameraPosition, CameraSceneReview, CameraSettings, CameraStatus, CameraVoiceStatus, Incident, NearbyCamera, PlanItem, PoliceContactReason, ResponseSettings, Status, VoiceCue } from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) {
    const text = await r.text();
    let detail: unknown;
    try { detail = JSON.parse(text).detail; } catch { detail = undefined; }
    throw new Error(typeof detail === "string" ? detail : `Request failed (${r.status}).`);
  }
  if (r.status === 204) return undefined as T;
  return r.json();
}

export const api = {
  cameras: () => req<CameraStatus[]>("/api/cameras"),
  cameraDetections: (id: string, signal: AbortSignal, drill = false) =>
    req<CameraDetections | null>(`/api/cameras/${id}/detections?activity=true${drill ? "&drill=true" : ""}`, { cache: "no-store", signal }),
  cameraAppearance: (id: string, signal: AbortSignal) =>
    req<CameraAppearance | null>(`/api/cameras/${id}/appearance`, { cache: "no-store", signal }),
  cameraSceneReview: (id: string, signal: AbortSignal, trigger: "auto" | "manual" | "object", pulse: boolean, session: string) => {
    const query = new URLSearchParams({ session });
    if (pulse) query.set("pulse", "true");
    if (trigger === "manual") query.set("now", "true");
    if (trigger === "object") query.set("object_event", "true");
    return req<CameraSceneReview | null>(`/api/cameras/${id}/scene-review?${query}`, { method: "POST", cache: "no-store", signal });
  },
  cameraPosition: (id: string, signal: AbortSignal) =>
    req<CameraPosition>(`/api/cameras/${id}/pan-tilt`, { cache: "no-store", signal }),
  moveCamera: (id: string, direction: CameraDirection) =>
    req<CameraPosition>(`/api/cameras/${id}/pan-tilt`, { method: "POST", body: JSON.stringify({ direction }) }),
  cameraSpeaker: (id: string, signal: AbortSignal) =>
    req<CameraVoiceStatus>(`/api/cameras/${id}/speaker`, { cache: "no-store", signal }),
  linkSpeaker: (id: string, password: string) =>
    req<void>(`/api/cameras/${id}/speaker/link`, { method: "POST", body: JSON.stringify({ password }) }),
  playVoice: (id: string, cue: VoiceCue, session: string, signal: AbortSignal) =>
    req<void>(`/api/cameras/${id}/speaker/play/${cue}?session=${session}`, { method: "POST", signal }),
  stopVoice: (id: string, session: string) =>
    req<void>(`/api/cameras/${id}/speaker/stop?session=${session}`, { method: "POST" }),
  saveSceneReviewKey: (apiKey: string) =>
    req<void>("/api/cameras/scene-review/key", { method: "POST", body: JSON.stringify({ api_key: apiKey }) }),
  nearbyCameras: () => req<NearbyCamera[]>("/api/cameras/nearby"),
  saveCamera: (settings: CameraSettings, id?: string) =>
    req<CameraStatus>(id ? `/api/cameras/${id}` : "/api/cameras", {
      method: id ? "PUT" : "POST", body: JSON.stringify(settings),
    }),
  removeCamera: (id: string) => req<void>(`/api/cameras/${id}`, { method: "DELETE" }),
  reconnectCamera: (id: string) => req<CameraStatus>(`/api/cameras/${id}/reconnect`, { method: "POST" }),
  status: () => req<Status>("/api/status"),
  plan: () => req<PlanItem[]>("/api/plan"),
  async liveIncidents() {
    const reports = await req<Incident[]>("/api/incidents?live_only=true", { cache: "no-store" });
    // Older backends ignore the query parameter. Only accept a verified camera origin.
    return reports.filter(report => report.capture_source === "drone_camera" ||
      (Boolean(report.camera_id?.trim()) &&
       (report.capture_source == null || report.capture_source === "fixed_camera")));
  },
  responseSettings: (signal?: AbortSignal) => req<ResponseSettings>("/api/response/settings", { cache: "no-store", signal }),
  reportGunfire: (id: string) => req<Incident>(`/api/incidents/${encodeURIComponent(id)}/report-gunfire`, {
    method: "POST", body: JSON.stringify({ confirmed: true }),
  }),
  recordPoliceContact: (id: string, reason?: PoliceContactReason) =>
    req<Incident>(`/api/incidents/${encodeURIComponent(id)}/police-contact`, {
      method: "POST", body: JSON.stringify({ contacted: true, reason }),
    }),
  adaptations: () => req<Adaptation[]>("/api/adaptations"),
  start: () => req("/api/missions/start", { method: "POST", body: "{}" }),
  returnHome: () => req("/api/missions/return", { method: "POST" }),
  estop: () => req("/api/estop", { method: "POST" }),
  estopReset: () => req("/api/estop/reset", { method: "POST" }),
  ack: (id: string) => req(`/api/incidents/${id}/ack`, { method: "POST" }),
  feedback: (id: string, verdict: "confirmed" | "dismissed") =>
    req(`/api/incidents/${id}/feedback`, { method: "POST", body: JSON.stringify({ verdict }) }),
};

/** Live event stream with auto-reconnect. */
export function subscribe(onEvent: (e: BusEvent) => void): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  const connect = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onmessage = (m) => onEvent(JSON.parse(m.data));
    ws.onclose = () => !closed && setTimeout(connect, 1000);
  };
  connect();
  return () => {
    closed = true;
    ws?.close();
  };
}
