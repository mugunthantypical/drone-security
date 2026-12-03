import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../lib/api";
import type { CameraDetections, CameraStatus, DrillBadge, SceneLabel } from "../lib/types";

function badgeLabel(badge: DrillBadge) {
  const id = `Badge #${badge.marker_id}`;
  switch (badge.reason) {
    case "allowed": return { text: `${id} · cleared`, color: "#34d399" };
    case "wrong_zone": return { text: `${id} · no clearance`, color: "#fbbf24" };
    case "unknown": return { text: `${id} · unregistered`, color: "#fbbf24" };
    case "ambiguous": return { text: "Unverified · badge unclear", color: "#cbd5e1" };
    case "missing": return { text: "Unverified · no badge", color: "#cbd5e1" };
  }
}

function PersonBoxes({ detections }: { detections: CameraDetections }) {
  const { width, height, people } = detections;
  const fontSize = Math.max(14, width / 40);
  const labelHeight = fontSize * 1.45;
  const badges = new Map(detections.drill?.badges.map((badge) => [badge.person_index, badge]));
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full" viewBox={`0 0 ${width} ${height}`}>
      {people.map(({ box: [left, top, right, bottom], confidence }, index) => {
        const badge = badges.get(index);
        const { text, color } = badge ? badgeLabel(badge) : { text: `Person ${Math.round(confidence * 100)}%`, color: "#34d399" };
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

function DetectionOverlay({ camera, drill }: { camera: CameraStatus; drill: boolean }) {
  const [detections, setDetections] = useState<CameraDetections | null>(null);
  const [recentlySeen, setRecentlySeen] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const request = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let expiry: ReturnType<typeof setTimeout>;
    let recentExpiry: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const signal = AbortSignal.any([request.signal, AbortSignal.timeout(15000)]);
        const result = await api.cameraDetections(camera.id, signal, drill);
        if (request.signal.aborted) return;
        const current = result?.stream_id === camera.stream_id ? result : null;
        if (current?.people.length) {
          clearTimeout(recentExpiry);
          setRecentlySeen(true);
          recentExpiry = setTimeout(() => setRecentlySeen(false), 650);
        } else if (!current) {
          setRecentlySeen(false);
        }
        setDetections(current);
        setError("");
        clearTimeout(expiry);
        // Clear labels if the next prediction hangs while the video keeps moving.
        expiry = setTimeout(() => { setDetections(null); setRecentlySeen(false); }, 1000);
        timer = setTimeout(refresh, 150);
      } catch (err) {
        if (request.signal.aborted) return;
        setDetections(null);
        setRecentlySeen(false);
        setError(err instanceof Error ? err.message : "YOLO is unavailable.");
        timer = setTimeout(refresh, 1500);
      }
    };
    void refresh();
    return () => {
      request.abort();
      clearTimeout(timer);
      clearTimeout(expiry);
      clearTimeout(recentExpiry);
    };
  }, [camera.id, camera.stream_id, drill]);

  const count = detections?.people.length;
  const countLabel = count === undefined ? "Waiting for YOLO…" : count === 0 && recentlySeen
    ? "Person seen just now · rechecking" : `YOLO · ${count} ${count === 1 ? "person" : "people"}`;
  return (
    <>
      {detections && <PersonBoxes detections={detections} />}
      <div role="status" className="pointer-events-none absolute left-3 top-3 flex max-w-[calc(100%-1.5rem)] flex-wrap gap-1.5 text-xs font-medium">
        <span className="rounded bg-slate-950/90 px-2 py-1 text-slate-100">{error || countLabel}</span>
        {detections?.drill?.prop_visible && (
          <span className="rounded bg-slate-950/90 px-2 py-1 text-slate-100">Prop tag visible</span>
        )}
        <span className="sr-only">{detections?.drill?.badges.map((badge) => badgeLabel(badge).text).join(", ")}</span>
      </div>
    </>
  );
}

function useCameraReading<T extends { stream_id: string }>(
  camera: CameraStatus,
  fetchReading: (id: string, signal: AbortSignal, now: boolean) => Promise<T | null>,
  intervalMs: number,
  freshnessMs: number,
) {
  const [reading, setReading] = useState<{ value: T | null; error: string }>({ value: null, error: "" });
  const requestNow = useRef<(() => void) | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let expiry: ReturnType<typeof setTimeout>;
    let inFlight = false;
    let pendingManual = false;
    const poll = async (now = false) => {
      if (inFlight) {
        pendingManual ||= now;
        return;
      }
      inFlight = true;
      let delay = intervalMs;
      const started = performance.now();
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
        const result = await fetchReading(camera.id, signal, now);
        if (controller.signal.aborted || pendingManual) return;
        clearTimeout(expiry);
        const freshFor = freshnessMs - (performance.now() - started);
        if (result && result.stream_id === camera.stream_id && freshFor > 0) {
          setReading({ value: result, error: "" });
          expiry = setTimeout(() => setReading({ value: null, error: "" }), freshFor);
        } else {
          setReading({ value: null, error: "" });
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        clearTimeout(expiry);
        setReading({ value: null, error: err instanceof Error ? err.message : "The camera service is unavailable." });
        delay = 5000;
      } finally {
        inFlight = false;
        if (!controller.signal.aborted) {
          const manual = pendingManual;
          pendingManual = false;
          timer = setTimeout(() => void poll(manual), manual ? 0 : delay);
        }
      }
    };
    requestNow.current = () => {
      clearTimeout(timer);
      setReading({ value: null, error: "" });
      void poll(true);
    };
    void poll();
    return () => {
      requestNow.current = null;
      controller.abort();
      clearTimeout(timer);
      clearTimeout(expiry);
    };
  }, [camera.id, camera.stream_id, fetchReading, intervalMs, freshnessMs]);
  return { ...reading, checkNow: () => requestNow.current?.() };
}

function AppearanceOverlay({ camera }: { camera: CameraStatus }) {
  const { value, error } = useCameraReading(camera, api.cameraAppearance, 500, 3000);
  if (value && !value.possible_weapon && !value.bubble_gun) return null;
  return (
    <div role="status" className="flex flex-wrap gap-1.5">
      {value?.bubble_gun && <span className="rounded bg-sky-950/95 px-2 py-1 text-sky-100">Bubble gun · photo match</span>}
      {value?.possible_weapon && <span className="rounded bg-amber-300 px-2 py-1 text-slate-950">Possible weapon · review</span>}
      {!value && <span className="rounded bg-slate-950/90 px-2 py-1 text-slate-100">
        {error ? `Weapon check unavailable. ${error}` : "Waiting for weapon check…"}
      </span>}
    </div>
  );
}

const sceneNames: Record<SceneLabel, string> = {
  squid_game_mask: "Squid Game-style mask", badge: "badge", toy_gun: "toy-like gun",
  bubble_gun: "bubble gun", gun_shaped_object: "gun-shaped object",
};

function SceneReviewKeyForm() {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const form = event.currentTarget;
    setSaving(true);
    setError("");
    try {
      await api.saveSceneReviewKey(String(new FormData(form).get("apiKey") ?? "").trim());
      form.reset();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the API key.");
    } finally {
      setSaving(false);
    }
  }
  return (
    <form className="pointer-events-auto flex flex-wrap items-end gap-2 rounded bg-slate-950/95 p-2 text-slate-100" onSubmit={save}>
      <label className="grid gap-1">OpenAI API key
        <input name="apiKey" type="password" autoComplete="off" autoCapitalize="none" spellCheck={false} required
               className="w-44 rounded border border-slate-600 bg-slate-900 px-2 py-1" />
      </label>
      <button className="rounded bg-sky-700 px-2 py-1 disabled:opacity-50" disabled={saving}>
        {saving ? "Saving…" : "Save API key"}
      </button>
      {error && <p role="alert" className="basis-full text-amber-300">{error}</p>}
    </form>
  );
}

function CloudReviewOverlay({ camera }: { camera: CameraStatus }) {
  const { value, error, checkNow } = useCameraReading(camera, api.cameraSceneReview, 1000, 15000);
  let message = "Waiting for OpenAI review…";
  if (error || value?.state === "unavailable") {
    message = `OpenAI review unavailable. ${error || value?.detail || "Check the backend configuration."}`;
  } else if (value?.state === "watching") {
    message = "OpenAI review · watching for a scene change";
  } else if (value?.state === "reviewing") {
    message = "OpenAI is reviewing a snapshot…";
  } else if (value?.state === "reviewed") {
    const labels = value.labels.map((label) => sceneNames[label]).filter(Boolean);
    const time = value.captured_at ? new Date(value.captured_at * 1000).toLocaleTimeString() : "";
    message = `Latest OpenAI snapshot ${time} · ${labels.join(", ") || "no listed objects reported"}`;
  }
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 rounded bg-slate-950/90 px-2 py-1 text-slate-100">
        <span role="status">{message}{value && value.state !== "unavailable" && value.detail && ` · ${value.detail}`}</span>
        {value && !value.needs_key && (
          <button className="pointer-events-auto text-sky-300 underline disabled:text-slate-400" disabled={value.state === "reviewing"}
                  title="Send the latest frame to OpenAI for review" onClick={checkNow}>
            Check this frame
          </button>
        )}
      </div>
      {value?.state === "unavailable" && value.needs_key && <SceneReviewKeyForm />}
    </>
  );
}

export function CameraPreview({ camera, detectPeople, drill, checkWeapon, cloudReview }: {
  camera: CameraStatus; detectPeople: boolean; drill: boolean; checkWeapon: boolean; cloudReview: boolean;
}) {
  return (
    <div className="relative aspect-video w-full overflow-hidden bg-black">
      <img className="size-full object-contain" src={`/api/cameras/${camera.id}/video.mjpg?v=${camera.stream_id}`}
           alt={`Live view from ${camera.name}`} />
      {detectPeople && camera.stream_id && <DetectionOverlay key={`${camera.id}:${camera.stream_id}:${drill}`} camera={camera} drill={drill} />}
      {camera.stream_id && (
        <div key={`${camera.id}:${camera.stream_id}`} className="pointer-events-none absolute bottom-3 left-3 flex max-w-[calc(100%-1.5rem)] flex-col items-start gap-1.5 text-xs font-medium">
          {checkWeapon && <AppearanceOverlay camera={camera} />}
          {cloudReview && <CloudReviewOverlay camera={camera} />}
        </div>
      )}
    </div>
  );
}
