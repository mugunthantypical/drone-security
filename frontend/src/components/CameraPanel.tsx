import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { api } from "../lib/api";
import { cameraConnection, cameraReference } from "../lib/cameras";
import type { useCameraInventory } from "../lib/cameras";
import type { CameraIncidentMonitorState, CameraSettings, CameraStatus, Incident, NearbyCamera } from "../lib/types";
import { CameraPanTilt } from "./CameraPanTilt";
import { CameraPreview } from "./CameraPreview";
import { ReviewStrip, useCameraReview } from "./CameraReview";
import { CameraScreen } from "./CameraScreen";
import { CameraSwitch } from "./CameraSwitch";
import { CameraVoice } from "./CameraVoice";

export type CameraEditorState = "new" | CameraStatus | null;
const roomCamerasKey = "dronesec.room-access-cameras";
const aestheticOverlayKey = "dronesec.aesthetic-overlay";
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
  const editorHeading = useRef<HTMLHeadingElement>(null);
  const [nearby, setNearby] = useState<NearbyCamera[] | null>(null);

  useEffect(() => {
    const focusEditor = () => {
      if (!document.fullscreenElement) editorHeading.current?.focus();
    };
    focusEditor();
    const retryFocus = requestAnimationFrame(focusEditor);
    document.addEventListener("fullscreenchange", focusEditor);
    let active = true;
    void api.nearbyCameras().then((results) => {
      if (active) setNearby(results);
    }).catch(() => {
      if (active) setNearby([]);
    });
    return () => {
      active = false;
      cancelAnimationFrame(retryFocus);
      document.removeEventListener("fullscreenchange", focusEditor);
    };
  }, []);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    onSave({ name: name.trim() || `Tapo ${ip.trim()}`, ip: ip.trim(), username, password: password || undefined });
  }

  const choices = nearby?.filter((device) => device.ip === camera?.ip || !savedIps.includes(device.ip));
  return (
    <form className="watch-editor" onSubmit={submit}>
      <h3 ref={editorHeading} tabIndex={-1}>{camera ? "Edit camera" : "Add camera"}</h3>
      {nearby === null && <p className="watch-help" role="status">Looking for cameras on this network…</p>}
      {!!choices?.length && (
        <label className="watch-field">Nearby cameras
          <select className="watch-input" value={choices.some((device) => device.ip === ip) ? ip : ""} onChange={(event) => {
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
      <div className="watch-form-fields">
        <label className="watch-field">Camera name
          <input className="watch-input" value={name} onChange={(event) => setName(event.target.value)} placeholder="Front entrance" maxLength={48} />
        </label>
        <label className="watch-field">Camera IP
          <input className="watch-input" value={ip} onChange={(event) => setIp(event.target.value)} placeholder="From Tapo → Device Info" autoComplete="off" required />
        </label>
        <label className="watch-field">Camera Account username
          <input className="watch-input" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="off" maxLength={32} required />
        </label>
        <label className="watch-field">Camera Account password
          <input className="watch-input" name="password" type="password" autoComplete="new-password" maxLength={32}
                 placeholder={camera && username === camera.username ? "Keep saved password" : undefined}
                 required={!camera || username !== camera.username} />
        </label>
      </div>
      <p className="watch-help">Use the existing Tapo Camera Account. The backend remembers it for this session, or across restarts when encrypted storage is configured.</p>
      <div className="watch-action-row">
        <button type="submit" className="watch-control watch-primary" disabled={busy}>{camera ? "Save changes" : "Save & connect"}</button>
        <button type="button" className="watch-control" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}

function OfflineCamera({ camera, checkedAt, state, detail, onEdit, editDisabled }: {
  camera?: CameraStatus;
  checkedAt: Date | null;
  state: string;
  detail: string;
  onEdit?: (opener: HTMLElement) => void;
  editDisabled?: boolean;
}) {
  const timestamp = checkedAt && new Intl.DateTimeFormat("sv-SE", {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(checkedAt);
  return <div className="watch-no-signal">
    <div className="watch-feed-corners" aria-hidden="true"><i/><i/><i/><i/></div>
    <div className="watch-feed-top">
      {camera && <div className="watch-feed-identity"><span title={camera.id}>{cameraReference(camera)}</span><span>{camera.name}</span></div>}
      <span className="watch-link-state"><i aria-hidden="true" />{state}</span>
    </div>
    <div className="watch-feed-message">
      <h3>No signal</h3>
      <p>{detail}</p>
      {onEdit && <button type="button" className="watch-control watch-feed-action" disabled={editDisabled}
                         onClick={(event) => onEdit(event.currentTarget)}>Edit camera login</button>}
    </div>
    {checkedAt && <time className="watch-feed-time" dateTime={checkedAt.toISOString()} title="Last successful camera status check">
      Checked <span>{timestamp}</span>
    </time>}
  </div>;
}

export function CameraPanel({ inventory, incidents, incidentsAvailable, alert, editor, openEditor, closeEditor, busy, setBusy }: {
  inventory: ReturnType<typeof useCameraInventory>;
  incidents: Incident[];
  incidentsAvailable: boolean | null;
  alert?: ReactNode;
  editor: CameraEditorState;
  openEditor: (editor: Exclude<CameraEditorState, null>, opener: HTMLElement) => void;
  closeEditor: () => void;
  busy: boolean;
  setBusy: (value: boolean) => void;
}) {
  const { cameras, setCameras, reachable, checkedAt } = inventory;
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [error, setError] = useState("");
  const [detectPeople, setDetectPeople] = useState(true);
  const [checkWeapon, setCheckWeapon] = useState(true);
  const [developmentStream, setDevelopmentStream] = useState<string | null>(null);
  const [aesthetic, setAesthetic] = useState(() => {
    try { return localStorage.getItem(aestheticOverlayKey) !== "off"; } catch { return true; }
  });
  const [reviewCameraId, setReviewCameraId] = useState<string | null>(null);
  const [pulseCameraId, setPulseCameraId] = useState<string | null>(null);
  const [roomCameras, setRoomCameras] = useState<string[]>(loadRoomCameras);

  useEffect(() => {
    try { localStorage.setItem(roomCamerasKey, JSON.stringify(roomCameras)); }
    catch { /* Room selection still works for this tab when storage is unavailable. */ }
  }, [roomCameras]);

  useEffect(() => { if (editor) setError(""); }, [editor]);

  const selected = cameras.find((camera) => camera.id === selectedId) ?? cameras[0];
  const liveCamera = reachable && selected?.state === "live" ? selected : undefined;
  const cameraKey = selected ? `${selected.id}:${selected.stream_id ?? ""}` : "no-camera";
  const liveStream = liveCamera ? cameraKey : null;
  const development = liveStream !== null && developmentStream === liveStream;
  const monitorState = reachable ? selected?.incident_monitor?.state : undefined;
  const drill = !!selected && roomCameras.includes(selected.id) && detectPeople;
  const pulse = !!selected && selected.id === pulseCameraId;
  const reviewMode = pulse ? "pulse" : selected && selected.id === reviewCameraId ? "standard" : "off";
  const cloudReview = reviewMode !== "off";
  const review = useCameraReview(liveCamera, reviewMode);

  useEffect(() => { setDevelopmentStream(null); }, [liveStream]);

  function toggleAesthetic() {
    const enabled = !aesthetic;
    setAesthetic(enabled);
    try { localStorage.setItem(aestheticOverlayKey, enabled ? "on" : "off"); } catch { /* Tab-only preference. */ }
  }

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
    <section className="watch-panel watch-feeds" aria-labelledby="watch-feeds">
      <header className="watch-feed-header">
        <h2 id="watch-feeds">Camera feeds</h2>
        {cameras.length > 0 && (
          <>
            <div className="watch-saved-cameras" role="group" aria-label="Saved cameras">
              {cameras.map((camera) => {
                const state = reachable ? cameraConnection(camera) : "Unavailable";
                return <button key={camera.id} type="button" className="watch-camera-chip" title={camera.id}
                  aria-label={`${camera.name}, ${state}`} aria-pressed={camera.id === selected?.id}
                  onClick={() => { if (camera.id !== selected?.id) stopSnapshots(); setSelectedId(camera.id); }}>
                  <span className="watch-meta">{cameraReference(camera)}</span><strong>{camera.name}</strong>
                </button>;
              })}
            </div>
            <span className="watch-meta watch-feed-count">{cameras.findIndex((camera) => camera.id === selected?.id) + 1} of {cameras.length}</span>
          </>
        )}
      </header>
      {editor && (
        <CameraEditor key={editor === "new" ? "new" : editor.id} camera={editor === "new" ? undefined : editor}
          savedIps={cameras.map((camera) => camera.ip)} busy={busy} onCancel={closeEditor}
          onSave={(settings) => void update(async () => {
            const saved = await api.saveCamera(settings, editor === "new" ? undefined : editor.id);
            remember(saved);
            if (saved.id !== selected?.id) stopSnapshots();
            setSelectedId(saved.id);
            closeEditor();
          })} />
      )}
      {error && <p className="watch-notice" role="alert">{error}</p>}
      <CameraScreen inventory={inventory} incidents={incidents} incidentsAvailable={incidentsAvailable}
        alert={alert} editing={Boolean(editor)}
        controller={<CameraPanTilt key={liveStream ?? `offline:${cameraKey}`} id={liveCamera?.id}
          pollIntervalMs={liveCamera?.position_poll_interval_ms}/>}
        previewOptions={liveCamera && (
          <div className="watch-controller-options" role="group" aria-label="Preview overlays">
            <CameraSwitch label="Aesthetic overlay" description="Show brief arrivals and live object or badge cues."
              checked={aesthetic} onChange={toggleAesthetic} />
            <CameraSwitch label="Development overlay" description="Show person boxes, confidence and diagnostic labels."
              checked={development} onChange={() => setDevelopmentStream(development ? null : liveStream)} />
          </div>
        )}>
        {liveCamera ? (
          <CameraPreview key={cameraKey} camera={liveCamera} detectPeople={detectPeople} drill={drill}
            checkWeapon={checkWeapon} review={review.review} onObject={review.onObject}
            aesthetic={aesthetic} development={development} />
        ) : (
          <OfflineCamera camera={selected} checkedAt={checkedAt}
            state={reachable === null ? "Checking" : reachable === false ? "Unavailable" : selected ? cameraConnection(selected) : "No camera"}
            editDisabled={busy || Boolean(editor)}
            onEdit={selected && reachable && selected.state === "error"
              ? (opener) => openEditor(selected, opener) : undefined}
            detail={reachable === null ? "Checking for saved cameras." :
              reachable === false ? "Camera service unavailable." :
              selected?.message || (selected?.state === "connecting" ? "Connecting to the camera…" :
                selected ? "Waiting for the camera to reconnect." : "Add a camera to view its stream.")} />
        )}
      </CameraScreen>
      {selected && (
        <>
          <footer className="watch-feed-footer">
            {monitorState && <p role="status"><strong>Incident monitoring</strong> <span>· {INCIDENT_MONITOR_STATUS[monitorState]}</span></p>}
            <button type="button" className="watch-control watch-settings-toggle" aria-expanded={settingsOpen}
              aria-controls="watch-camera-settings" onClick={() => setSettingsOpen((value) => !value)}>
              Camera settings
            </button>
          </footer>
          <div id="watch-camera-settings" className="watch-settings" hidden={!settingsOpen}>
            <div className="watch-action-row watch-settings-actions">
              {reachable && selected.state === "live" && (
                <>
                  <button className="watch-control" aria-pressed={detectPeople} onClick={() => setDetectPeople((value) => !value)}>
                    YOLO {detectPeople ? "on" : "off"}
                  </button>
                  <button className="watch-control" title="Review gun-shaped objects in the camera view, including toy replicas"
                    aria-pressed={checkWeapon} onClick={() => setCheckWeapon((value) => !value)}>
                    Weapon check {checkWeapon ? "on" : "off"}
                  </button>
                  <button className="watch-control" aria-pressed={cloudReview}
                    title="Send camera snapshots to OpenAI when someone enters or the scene changes"
                    onClick={() => cloudReview ? stopSnapshots() : setReviewCameraId(selected.id)}>
                    {cloudReview ? "Stop OpenAI snapshots" : "Send snapshots to OpenAI"}
                  </button>
                  <CameraSwitch label="Pulse" checked={pulse} onChange={() => setPulseCameraId(pulse ? null : selected.id)}
                    description="Send changed scenes to OpenAI sooner with higher-cost priority processing."/>
                  {detectPeople && (
                    <button className="watch-control" aria-pressed={drill}
                      onClick={() => setRoomCameras((ids) => ids.includes(selected.id)
                        ? ids.filter((id) => id !== selected.id) : [...ids, selected.id])}>
                      Room access
                    </button>
                  )}
                  {drill && <a className="watch-control" href="/camera-markers.html" target="_blank" rel="noreferrer">Print badges and tag</a>}
                </>
              )}
              <button className="watch-control" disabled={busy || !reachable}
                onClick={(event) => openEditor(selected, event.currentTarget)}>Edit camera</button>
              {selected.state !== "live" && (
                <button className="watch-control" disabled={busy || !reachable || selected.state === "connecting"}
                  onClick={() => void update(async () => remember(await api.reconnectCamera(selected.id)))}>Retry now</button>
              )}
              <button className="watch-control watch-remove" disabled={busy || !reachable}
                onClick={() => {
                  if (window.confirm(`Remove ${selected.name} and its saved login?`)) {
                    void update(async () => {
                      await api.removeCamera(selected.id);
                      setRoomCameras((ids) => ids.filter((id) => id !== selected.id));
                      setCameras((items) => items.filter((item) => item.id !== selected.id));
                      closeEditor();
                    });
                  }
                }}>Remove</button>
            </div>
            {reachable && selected.state === "live" && cloudReview && <ReviewStrip {...review}/>}
            {reachable && <CameraVoice key={selected.id + (selected.stream_id ?? "offline")} id={selected.id}
              stream={selected.state === "live" ? selected.stream_id : null}/>}
          </div>
        </>
      )}
      {reachable && selected?.state === "live" && selected.message &&
        <p className="watch-notice" role="status">{selected.message}</p>}
    </section>
  );
}
