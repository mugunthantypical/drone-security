import type { Adaptation, BusEvent, CameraStatus, Incident, PlanItem, Status } from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export const api = {
  camera: () => req<CameraStatus>("/api/camera"),
  connectCamera: (account: { ip: string; username: string; password: string }) =>
    req<CameraStatus>("/api/camera", { method: "PUT", body: JSON.stringify(account) }),
  disconnectCamera: () => req<CameraStatus>("/api/camera", { method: "DELETE" }),
  status: () => req<Status>("/api/status"),
  plan: () => req<PlanItem[]>("/api/plan"),
  incidents: () => req<Incident[]>("/api/incidents"),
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
