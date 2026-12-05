import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { CameraAppearance, CameraDetections, CameraSceneReview, CameraStatus } from "../lib/types";
import { CameraPanTilt } from "./CameraPanTilt";
import { CameraObstruction, useCameraObstruction } from "./CameraObstruction";
import { sceneNames } from "./CameraReview";
import { CameraSwitch } from "./CameraSwitch";

const personLabels = {
  authorized: { text: "Authorized person", color: "#34d399" },
  unauthorized: { text: "Unauthorized person", color: "#f87171" },
  unknown: { text: "Unknown person", color: "#cbd5e1" },
};

function PersonBoxes({ detections }: { detections: CameraDetections }) {
  const { width, height, people } = detections;
  const fontSize = Math.max(14, width / 40);
  const labelHeight = fontSize * 1.45;
  const { text, color } = personLabels[people.length === 1 ? detections.badge_verdict ?? "unknown" : "unknown"];
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full" viewBox={`0 0 ${width} ${height}`}>
      {people.map(({ box: [left, top, right, bottom] }, index) => {
        const labelWidth = Math.min(width, fontSize * (0.65 * text.length + 0.65));
        const labelX = Math.min(left, width - labelWidth);
        const labelY = Math.max(0, top - labelHeight);
        return (
          <g key={index}>
            <rect x={left} y={top} width={right - left} height={bottom - top} fill="none"
                  stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" />
            <rect x={labelX} y={labelY} width={labelWidth} height={labelHeight} rx="3" fill={color} />
            <text x={labelX + fontSize * 0.32} y={labelY + fontSize * 1.05} fill="#0f172a" fontSize={fontSize} fontWeight="700">
              {text}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function usePeople(camera: CameraStatus, enabled: boolean, drill: boolean) {
  const [result, setResult] = useState<CameraDetections | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setResult(null);
    setError("");
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let expiry: ReturnType<typeof setTimeout>;
    async function refresh() {
      const started = performance.now();
      let delay = 250;
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
        const data = await api.cameraDetections(camera.id, signal, drill);
        if (controller.signal.aborted) return;
        setResult(data?.stream_id === camera.stream_id ? data : null);
        setError("");
        clearTimeout(expiry);
        expiry = setTimeout(() => setResult(null), 1000);
      } catch (err) {
        if (controller.signal.aborted) return;
        setResult(null);
        setError(err instanceof Error ? err.message : "Person detection unavailable.");
        delay = 2000;
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, Math.max(0, delay - (performance.now() - started)));
      }
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); clearTimeout(expiry); };
  }, [camera.id, camera.stream_id, enabled, drill]);
  return { result: enabled ? result : null, error: enabled ? error : "" };
}

function useAppearance(camera: CameraStatus, enabled: boolean, onObject: () => void) {
  const [hit, setHit] = useState<CameraAppearance | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setHit(null);
    setError("");
    if (!enabled) return;
    const source = new EventSource(`/api/cameras/${camera.id}/appearance/events`);
    let expiry: ReturnType<typeof setTimeout>;
    let visible = false;
    source.onmessage = (event) => {
      const reading: CameraAppearance = JSON.parse(event.data);
      if (reading.stream_id !== camera.stream_id) return;
      setError("");
      if (reading.possible_weapon || reading.bubble_gun) {
        setHit(reading);
        if (!visible) onObject();
        visible = true;
        clearTimeout(expiry);
        expiry = setTimeout(() => { visible = false; setHit(null); }, 550);
      }
    };
    function unavailable() {
      visible = false;
      clearTimeout(expiry);
      setHit(null);
      setError("Local weapon check unavailable.");
    }
    source.onerror = unavailable;
    source.addEventListener("unavailable", unavailable);
    return () => { source.close(); clearTimeout(expiry); };
  }, [camera.id, camera.stream_id, enabled, onObject]);
  return { hit: enabled ? hit : null, error: enabled ? error : "" };
}

const cueIcons = {
  arrival: <><circle cx="8" cy="6.3" r="2.5"/><path d="M3.8 15v-1a4.2 4.2 0 0 1 8.4 0v1M14 3h2v13h-2"/></>,
  toy: <><circle cx="7" cy="11.5" r="4.4"/><circle cx="13.6" cy="5.2" r="2.7"/><path d="M5.2 10.6a2 2 0 0 1 1.7-1.4"/></>,
  object: <><path d="m9 2 7 7-7 7-7-7z"/><path d="M9 5.8v3.9m0 2v.45"/></>,
  access: <><rect x="2" y="4" width="14" height="11" rx="2.1"/><circle cx="6.6" cy="8.3" r="1.4"/><path d="M4.4 12a2.5 2.5 0 0 1 4.4 0m1.7-4h3m-3 3h2"/></>,
};

function CameraCue({ kind, title, detail }: { kind: keyof typeof cueIcons; title?: string; detail?: string }) {
  const [last, setLast] = useState({ kind, title, detail });
  useEffect(() => {
    if (title) setLast({ kind, title, detail });
  }, [kind, title, detail]);
  const label = title ? { kind, title, detail } : last;
  if (!label.title) return null;
  return <span className={`camera-cue camera-cue--${label.kind}`} data-visible={!!title} aria-hidden={!title}>
    <svg aria-hidden="true" viewBox="0 0 18 18" fill="none" stroke="currentColor"
         strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">
      {cueIcons[label.kind]}
    </svg>
    <strong>{label.title}</strong>{label.detail && <small>{label.detail}</small>}
  </span>;
}

function arrivalLabel(result: CameraDetections | null) {
  const entry = result?.arrival;
  if (!entry) return undefined;
  if (entry.already_in_view) return entry.count === 1 ? "Person in view" : `${entry.count} people in view`;
  if (entry.count > 1) return `${entry.count} people entered`;
  return result.people.length > 1 ? "Another person entered" : "Person entered";
}

export function CameraPreview({ camera, detectPeople, drill, checkWeapon, review, onObject }: {
  camera: CameraStatus; detectPeople: boolean; drill: boolean; checkWeapon: boolean;
  review: CameraSceneReview | null; onObject: () => void;
}) {
  const [development, setDevelopment] = useState(false);
  const [aesthetic, setAesthetic] = useState(() => {
    try { return localStorage.getItem("dronesec.aesthetic-overlay") !== "off"; } catch { return true; }
  });
  function toggleAesthetic() {
    setAesthetic(!aesthetic);
    try { localStorage.setItem("dronesec.aesthetic-overlay", aesthetic ? "off" : "on"); } catch { /* Tab-only preference. */ }
  }
  const people = usePeople(camera, detectPeople, drill);
  const obstruction = useCameraObstruction(camera.id, people.result);
  const appearance = useAppearance(camera, checkWeapon, onObject);
  const badges = drill ? people.result?.drill?.badges ?? [] : [];
  const wrongZone = badges.some((b) => b.reason === "wrong_zone");
  const unknown = badges.some((b) => b.reason === "unknown");
  const count = people.result?.people.length;
  const snapshotObject = review?.state === "reviewed" && review.captured_at
    && Math.abs(Date.now() / 1000 - review.captured_at) <= 10
    ? review.labels.find((label) => ["toy_gun", "bubble_gun", "gun_shaped_object"].includes(label)) : null;
  const toy = appearance.hit?.bubble_gun;
  const possible = appearance.hit?.possible_weapon;
  const objectLabel = toy ? "Bubble gun" : possible ? "Possible weapon" : snapshotObject ? sceneNames[snapshotObject] : undefined;
  return <>
    <div className="relative aspect-video w-full overflow-hidden bg-black" aria-label="Camera preview">
      <img className="size-full object-contain" src={`/api/cameras/${camera.id}/video.mjpg?v=${camera.stream_id}`}
           alt={`Live view from ${camera.name}`} />
      {development && people.result && <>
        <PersonBoxes detections={people.result} />
        <div className="pointer-events-none absolute left-3 top-3 rounded bg-slate-950/90 px-2 py-1 text-xs text-slate-100">
          YOLO · {count} {count === 1 ? "person" : "people"}{people.result.drill?.prop_visible && " · Prop tag visible"}
        </div>
      </>}
      <CameraObstruction obstruction={obstruction} width={people.result?.width ?? 1280}
                         height={people.result?.height ?? 720} />
      {aesthetic && <div aria-live="polite" aria-atomic="true" className="camera-cues">
        <CameraCue kind={toy || (!possible && snapshotObject === "bubble_gun") ? "toy" : "object"}
                   title={objectLabel} detail={toy ? "Photo match" : possible ? "Review" : "Recent snapshot"} />
        <CameraCue kind="access" title={wrongZone ? "No room clearance" : undefined} detail="Wrong zone" />
        <CameraCue kind="access" title={unknown ? "Unregistered badge" : undefined} detail="Check access" />
        <CameraCue kind="arrival" title={objectLabel || wrongZone || unknown ? undefined : arrivalLabel(people.result)} />
      </div>}
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 px-4 py-2.5">
      <CameraPanTilt id={camera.id} onMoved={obstruction.clear} />
      <div role="group" aria-label="Preview overlays" className="flex flex-wrap items-center gap-x-3">
        <CameraSwitch label="Aesthetic overlay" description="Show brief arrivals and live object or badge cues."
                      checked={aesthetic} onChange={toggleAesthetic}/>
        <CameraSwitch label="Development overlay" description="Show person boxes and badge verification status."
                      checked={development} onChange={() => setDevelopment((v) => !v)}/>
        <button type="button" className="rounded border border-slate-700 px-2 py-1 text-xs text-slate-200"
                aria-pressed={obstruction.editing} onClick={obstruction.toggleEditing}>
          {obstruction.editing ? "Cancel area setup" : obstruction.zone ? "Edit obstructed area" : "Set obstructed area"}
        </button>
        {obstruction.zone && !obstruction.editing &&
          <button type="button" className="px-2 py-1 text-xs text-slate-400" onClick={obstruction.clear}>Clear area</button>}
      </div>
    </div>
    {(people.error || appearance.error) && <p role="status" className="px-4 pb-2 text-xs text-amber-300">
      {[people.error, appearance.error].filter(Boolean).join(" ")}
    </p>}
  </>;
}
