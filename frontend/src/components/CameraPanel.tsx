import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../lib/api";
import type { CameraIncidentMonitorState, CameraSettings, CameraStatus, NearbyCamera } from "../lib/types";
import { CameraPreview } from "./CameraPreview";
import { ReviewStrip, useCameraReview } from "./CameraReview";
import { CameraSwitch } from "./CameraSwitch";
import { CameraVoice } from "./CameraVoice";

const inputStyle = "w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100";
const buttonStyle = "rounded px-3 py-1.5 text-sm font-medium disabled:opacity-50";
const roomCamerasKey = "dronesec.room-access-cameras";
const INCIDENT_MONITOR_STATUS: Record<CameraIncidentMonitorState, string> = {
  disabled: "Off. Enable in the backend settings.",
  waiting: "Waiting for camera frames",
  monitoring: "Active",
  unavailable: "Unavailable. Check the local detection setup and backend logs.",
};

function loadRoomCameras(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(roomCamerasKey) ?? "[]");
    return Array.isArray(value) ? value.filter((id) => typeof id === "string") : [];
  } catch { return []; }
}

function CameraIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round">
      <rect x="2.5" y="6" width="13" height="12" rx="2" />
      <path d="m15.5 10 5.5-3v10l-5.5-3" />
    </svg>
  );
}

function connectionLabel(camera: CameraStatus) {
  if (camera.state === "live") return "Live";
  if (camera.state === "connecting") return "Connecting";
  return "Offline";
}

function CameraEditor({ camera, savedIps, busy, onSave, onCancel }: {
  camera?: CameraStatus;
  savedIps: string[];
  busy: boolean;
  onSave: (settings: CameraSettings) => void;
  onCancel: () => void;
}) {
  const [ip, setIp] = useState(camera?.ip ?? "");
  const [name, setName] = useState(camera?.name ?? "");
  const [username, setUsername] = useState(camera?.username ?? "");
  const [nearby, setNearby] = useState<NearbyCamera[] | null>(null);

  useEffect(() => {
    let active = true;
    void api.nearbyCameras().then((results) => {
      if (active) setNearby(results);
    }).catch(() => {
      if (active) setNearby([]);
    });
    return () => { active = false; };
  }, []);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    onSave({ name: name.trim() || `Tapo ${ip.trim()}`, ip: ip.trim(), username, password: password || undefined });
  }

  const choices = nearby?.filter((device) => device.ip === camera?.ip || !savedIps.includes(device.ip));
  return (
    <form className="space-y-3 border-t border-slate-800 p-4" onSubmit={submit}>
      <h3 className="text-sm font-semibold">{camera ? "Edit camera" : "Add camera"}</h3>
      {nearby === null && <p className="text-sm text-slate-400" role="status">Looking for cameras on this network…</p>}
      {!!choices?.length && (
        <label className="block space-y-1 text-sm">Nearby cameras
          <select className={inputStyle} value={choices.some((device) => device.ip === ip) ? ip : ""} onChange={(event) => {
            const device = choices.find((item) => item.ip === event.target.value);
            if (device) {
              setIp(device.ip);
              if (!name) setName(device.name);
            }
          }}>
            <option value="">Choose a detected camera</option>
            {choices.map((device) => <option key={device.ip} value={device.ip}>{device.name} · {device.ip}</option>)}
          </select>
        </label>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">Camera name
          <input className={inputStyle} value={name} onChange={(event) => setName(event.target.value)} placeholder="Front entrance" maxLength={48} />
        </label>
        <label className="space-y-1 text-sm">Camera IP
          <input className={inputStyle} value={ip} onChange={(event) => setIp(event.target.value)} placeholder="From Tapo → Device Info" autoComplete="off" required />
        </label>
        <label className="space-y-1 text-sm">Camera Account username
          <input className={inputStyle} value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="off" maxLength={32} required />
        </label>
        <label className="space-y-1 text-sm">Camera Account password
          <input className={inputStyle} name="password" type="password" autoComplete="new-password" maxLength={32}
                 placeholder={camera && username === camera.username ? "Keep saved password" : undefined}
                 required={!camera || username !== camera.username} />
        </label>
      </div>
      <p className="text-sm text-slate-400">Use the existing Tapo Camera Account. The backend remembers it for this session, or across restarts when encrypted storage is configured.</p>
      <div className="flex flex-wrap gap-2">
        <button type="submit" className={`${buttonStyle} bg-sky-600`} disabled={busy}>{camera ? "Save changes" : "Save & connect"}</button>
        <button type="button" className={`${buttonStyle} text-slate-300 hover:bg-slate-800`} onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}

export function useCameraInventory() {
  const [cameras, setCameras] = useState<CameraStatus[]>([]);
  const [reachable, setReachable] = useState<boolean | null>(null);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const current = await api.cameras();
        if (active) { setCameras(current); setReachable(true); }
      } catch {
        if (active) setReachable(false);
      } finally {
        if (active) timer = setTimeout(refresh, 1000);
      }
    };
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  return { cameras, setCameras, reachable };
}

function OfflineCamera({ title, detail, onEdit }: { title: string; detail: string; onEdit?: () => void }) {
  return <div className="offline-camera">
    <div className="offline-camera-copy">
      <div className="offline-camera-signal"><span /> No live feed</div>
      <h3>{title}</h3>
      <p>{detail}</p>
      {onEdit && <button type="button" className="offline-camera-edit" onClick={onEdit}>Edit camera login</button>}
    </div>
    <span className="equipment-caption">Camera illustration</span>
  </div>;
}

export function CameraPanel({ inventory }: { inventory: ReturnType<typeof useCameraInventory> }) {
  const { cameras, setCameras, reachable } = inventory;
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editor, setEditor] = useState<"new" | CameraStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [detectPeople, setDetectPeople] = useState(true);
  const [checkWeapon, setCheckWeapon] = useState(true);
  const [reviewCameraId, setReviewCameraId] = useState<string | null>(null);
  const [pulseCameraId, setPulseCameraId] = useState<string | null>(null);
  const [roomCameras, setRoomCameras] = useState<string[]>(loadRoomCameras);

  useEffect(() => {
    try { localStorage.setItem(roomCamerasKey, JSON.stringify(roomCameras)); }
    catch { /* Room selection still works for this tab when storage is unavailable. */ }
  }, [roomCameras]);

  const selected = cameras.find((camera) => camera.id === selectedId) ?? cameras[0];
  const monitorState = reachable ? selected?.incident_monitor?.state : undefined;
  const drill = !!selected && roomCameras.includes(selected.id) && detectPeople;
  const pulse = !!selected && selected.id === pulseCameraId;
  const reviewMode = pulse ? "pulse" : selected && selected.id === reviewCameraId ? "standard" : "off";
  const cloudReview = reviewMode !== "off";
  const review = useCameraReview(reachable && selected?.state === "live" ? selected : undefined, reviewMode);

  function stopSnapshots() {
    setReviewCameraId(null);
    setPulseCameraId(null);
  }

  async function update(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Camera request failed.");
    } finally {
      setBusy(false);
    }
  }

  function remember(camera: CameraStatus) {
    setCameras((items) => items.some((item) => item.id === camera.id)
      ? items.map((item) => item.id === camera.id ? camera : item)
      : [...items, camera]);
  }

  return (
    <section className="camera-console overflow-hidden">
      <header className="flex items-center justify-between gap-3 px-4 py-3">
        <h2 className="camera-console-title"><CameraIcon /> Camera feeds</h2>
        <button className={`${buttonStyle} bg-sky-600`} disabled={busy || !reachable} onClick={() => { setEditor("new"); setError(""); }}>
          + Add camera
        </button>
      </header>
      {cameras.length > 0 && (
        <div className="flex flex-wrap gap-2 border-t border-slate-800 px-4 py-3" aria-label="Saved cameras">
          {cameras.map((camera) => {
            const label = reachable ? connectionLabel(camera) : "Unavailable";
            const dot = label === "Live" ? "bg-emerald-400" : label === "Connecting" ? "bg-amber-400" : "bg-slate-500";
            return (
              <button key={camera.id} title={label} aria-label={`${camera.name}, ${label}`} aria-pressed={camera.id === selected?.id}
                      className={`${buttonStyle} flex max-w-full items-center gap-2 border ${camera.id === selected?.id ? "border-sky-500 bg-sky-950" : "border-slate-700 bg-slate-950 hover:border-slate-500"}`}
                      onClick={() => { if (camera.id !== selected?.id) stopSnapshots(); setSelectedId(camera.id); }}>
                <CameraIcon />
                <span className="truncate">{camera.name}</span>
                <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${dot}`} />
              </button>
            );
          })}
        </div>
      )}
      {!selected && !editor && <OfflineCamera
        title={reachable === null ? "Connecting…" : reachable ? "No cameras connected" : "Camera service offline"}
        detail={reachable === null ? "Checking for saved cameras." : reachable ? "Add a camera to view the stream and its monitoring status." : "Waiting for the local backend."} />}
      {selected && (
        <>
          {reachable && selected.state === "live" ? (
            <CameraPreview key={selected.stream_id} camera={selected} detectPeople={detectPeople} drill={drill}
                           checkWeapon={checkWeapon} review={review.review} onObject={review.onObject} />
          ) : (
            <OfflineCamera title={selected.name}
              onEdit={reachable && selected.state === "error" && !editor && !busy
                ? () => { setEditor(selected); setError(""); } : undefined}
              detail={(!reachable && "Camera service unavailable.") ||
              selected.message || (selected.state === "connecting" ? "Connecting to the camera…" : "Waiting for the camera to reconnect.")} />
          )}
          {monitorState && (
            <p role="status" className="border-t border-slate-800 px-4 py-2 text-xs text-slate-300">
              <span className="font-medium">Incident monitoring</span> · {INCIDENT_MONITOR_STATUS[monitorState]}
            </p>
          )}
          <details className="border-t border-slate-800">
            <summary className="cursor-pointer px-4 py-2 text-xs font-medium text-slate-400 hover:text-slate-100">
              Camera settings
            </summary>
            <div className="flex flex-wrap items-center gap-2 px-4 pb-3">
            {reachable && selected.state === "live" && (
              <>
                <button className={`${buttonStyle} ${detectPeople ? "bg-emerald-950 text-emerald-300" : "bg-slate-800"}`}
                        aria-pressed={detectPeople} onClick={() => setDetectPeople((value) => !value)}>
                  YOLO {detectPeople ? "on" : "off"}
                </button>
                <button className={`${buttonStyle} ${checkWeapon ? "bg-emerald-950 text-emerald-300" : "bg-slate-800"}`}
                        title="Review gun-shaped objects in the camera view, including toy replicas"
                        aria-pressed={checkWeapon} onClick={() => setCheckWeapon((value) => !value)}>
                  Weapon check {checkWeapon ? "on" : "off"}
                </button>
                <button className={`${buttonStyle} ${cloudReview ? "bg-sky-950 text-sky-300" : "bg-slate-800"}`}
                        title="Send camera snapshots to OpenAI when someone enters or the scene changes"
                        aria-pressed={cloudReview} onClick={() => cloudReview ? stopSnapshots() : setReviewCameraId(selected.id)}>
                  {cloudReview ? "Stop OpenAI snapshots" : "Send snapshots to OpenAI"}
                </button>
                <CameraSwitch label="Pulse" checked={pulse} onChange={() => setPulseCameraId(pulse ? null : selected.id)}
                              description="Send changed scenes to OpenAI sooner with higher-cost priority processing."/>
                {detectPeople && (
                  <button className={`${buttonStyle} ${drill ? "bg-sky-950 text-sky-300" : "bg-slate-800"}`}
                          aria-pressed={drill} onClick={() => setRoomCameras((ids) => ids.includes(selected.id)
                            ? ids.filter((id) => id !== selected.id) : [...ids, selected.id])}>
                    Room access
                  </button>
                )}
                {drill && (
                  <a className={`${buttonStyle} text-sky-300 underline`} href="/camera-markers.html" target="_blank" rel="noreferrer">
                    Print badges and tag
                  </a>
                )}
              </>
            )}
            <button className={`${buttonStyle} bg-slate-800`} disabled={busy || !reachable}
                    onClick={() => { setEditor(selected); setError(""); }}>Edit camera</button>
            {selected.state !== "live" && (
              <button className={`${buttonStyle} bg-slate-800`} disabled={busy || !reachable || selected.state === "connecting"}
                      onClick={() => void update(async () => remember(await api.reconnectCamera(selected.id)))}>Retry now</button>
            )}
            <button className={`${buttonStyle} ml-auto text-slate-400 hover:text-rose-300`} disabled={busy || !reachable}
                    onClick={() => {
                      if (window.confirm(`Remove ${selected.name} and its saved login?`)) {
                        void update(async () => {
                          await api.removeCamera(selected.id);
                          setRoomCameras((ids) => ids.filter((id) => id !== selected.id));
                          setCameras((items) => items.filter((item) => item.id !== selected.id));
                          setEditor(null);
                        });
                      }
                    }}>Remove</button>
            </div>
            {reachable && selected.state === "live" && cloudReview && <ReviewStrip {...review}/>}
            {reachable && <CameraVoice key={selected.id + (selected.stream_id ?? "offline")} id={selected.id}
                                      stream={selected.state === "live" ? selected.stream_id : null}/>}
          </details>
        </>
      )}
      {editor && (
        <CameraEditor key={editor === "new" ? "new" : editor.id} camera={editor === "new" ? undefined : editor}
                      savedIps={cameras.map((camera) => camera.ip)} busy={busy}
                      onCancel={() => { setEditor(null); setError(""); }} onSave={(settings) => void update(async () => {
                        const saved = await api.saveCamera(settings, editor === "new" ? undefined : editor.id);
                        remember(saved);
                        if (saved.id !== selected?.id) stopSnapshots();
                        setSelectedId(saved.id);
                        setEditor(null);
                      })} />
      )}
      {(error || (selected?.state === "live" && selected.message)) && (
        <p className="px-4 pb-3 text-sm text-amber-300" role="alert">{error || selected?.message || "Camera service unavailable."}</p>
      )}
    </section>
  );
}
