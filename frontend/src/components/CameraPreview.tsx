import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../lib/api";
import type { CameraAppearance, CameraDetections, CameraSceneReview, CameraStatus, DrillBadge, SceneLabel } from "../lib/types";

import { CameraPanTilt } from "./CameraPanTilt";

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
        const { text: name, color } = badge ? badgeLabel(badge) : { text: "Person", color: "#34d399" };
        const text = `${name} ${Math.round(confidence * 100)}%`;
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

type Trigger = "auto" | "manual" | "object";

function useReview(camera: CameraStatus, enabled: boolean) {
  const [review, setReview] = useState<CameraSceneReview | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<(trigger: Trigger) => void>(() => {});
  useEffect(() => {
    setReview(null);
    setSending(false);
    setError("");
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let latest = 0;
    let immediate = 0;
    async function send(trigger: Trigger) {
      const seq = ++latest;
      const result = await api.cameraSceneReview(camera.id,
        AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]), trigger);
      if (seq === latest && !controller.signal.aborted) {
        setReview(result?.stream_id === camera.stream_id ? result : null);
        setError("");
      }
      return result;
    }
    function failed(err: unknown) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Snapshot review unavailable.");
    }
    async function poll() {
      let delay = 430;
      try {
        if (!immediate && (await send("auto"))?.state === "unavailable") delay = 3000;
      } catch (err) {
        failed(err);
        delay = 3000;
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, delay);
      }
    }
    request.current = (trigger) => {
      immediate++;
      if (trigger === "manual") setSending(true);
      void send(trigger).catch(failed).finally(() => {
        immediate--;
        if (!controller.signal.aborted && trigger === "manual") setSending(false);
      });
    };
    void poll();
    return () => { request.current = () => {}; controller.abort(); clearTimeout(timer); };
  }, [camera.id, camera.stream_id, enabled]);
  const onObject = useCallback(() => request.current("object"), []);
  return { review: enabled ? review : null, error, sending, onObject, checkNow: () => request.current("manual") };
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

function ReviewStrip({ review, error, sending, checkNow }: ReturnType<typeof useReview>) {
  const time = review?.captured_at ? new Date(review.captured_at * 1000).toLocaleTimeString() : "";
  let message = "Watching for a snapshot";
  if (sending) message = "Capturing frame…";
  else if (error || review?.state === "unavailable") message = error || review?.detail || "Snapshot review unavailable.";
  else if (review?.state === "reviewing") message = `Captured ${time} · ${review.queued ? "next in review" : "reviewing"}`;
  else if (review?.state === "reviewed") {
    const labels = review.labels.map((label) => sceneNames[label]);
    message = `Snapshot ${time} · ${labels.join(", ") || "no listed objects"}`;
  }
  return <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-slate-800 px-4 py-2 text-xs text-slate-300">
    <span className="font-semibold text-slate-200">OpenAI</span><span role="status">{message}</span>
    {review?.needs_key ? <SceneReviewKeyForm /> : <button className="ml-auto text-sky-300 hover:underline disabled:opacity-50"
      disabled={sending} onClick={checkNow}>Check this frame</button>}
  </div>;
}

function AlertChip({ title, detail }: { title: string; detail: string }) {
  return <span className="camera-alert flex items-center gap-2 rounded-md border border-amber-200/35 bg-slate-950/90 px-2.5 py-1.5 text-xs text-slate-100 shadow-sm">
    <svg aria-hidden="true" className="size-3.5 shrink-0 text-amber-300" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path d="m8 1.8 6.2 11H1.8L8 1.8Z" strokeLinejoin="round"/><path d="M8 5.5v3.6m0 1.4v1"/>
    </svg>
    <strong className="font-semibold">{title}</strong><span className="text-slate-300">{detail}</span>
  </span>;
}

export function CameraPreview({ camera, detectPeople, drill, checkWeapon, cloudReview }: {
  camera: CameraStatus; detectPeople: boolean; drill: boolean; checkWeapon: boolean; cloudReview: boolean;
}) {
  const [development, setDevelopment] = useState(false);
  const people = usePeople(camera, detectPeople && (development || drill), drill);
  const cloud = useReview(camera, cloudReview);
  const appearance = useAppearance(camera, checkWeapon, cloud.onObject);
  const badges = drill ? people.result?.drill?.badges ?? [] : [];
  const wrongZone = badges.some((b) => b.reason === "wrong_zone");
  const unknown = badges.some((b) => b.reason === "unknown");
  const count = people.result?.people.length;
  const snapshotObject = cloud.review?.state === "reviewed" && cloud.review.captured_at
    && Math.abs(Date.now() / 1000 - cloud.review.captured_at) <= 10
    ? cloud.review.labels.find((label) => ["toy_gun", "bubble_gun", "gun_shaped_object"].includes(label)) : null;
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
      <div aria-live="polite" aria-atomic="true" className="pointer-events-none absolute bottom-3 left-3 right-3 flex flex-wrap gap-1.5">
        {appearance.hit?.bubble_gun
          ? <AlertChip title="Bubble gun" detail="Photo match" />
          : appearance.hit?.possible_weapon ? <AlertChip title="Possible weapon" detail="Review" />
          : snapshotObject ? <AlertChip title={sceneNames[snapshotObject]} detail="Recent snapshot" /> : null}
        {wrongZone && <AlertChip title="No room clearance" detail="Wrong zone" />}
        {unknown && <AlertChip title="Unregistered badge" detail="Check access" />}
      </div>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 px-4 py-2.5">
      <CameraPanTilt id={camera.id} />
      <button type="button" role="switch" aria-checked={development} aria-label="Development overlay"
              title="Show person boxes, confidence and diagnostic labels"
              className="flex items-center gap-2 rounded px-1 py-1 text-xs text-slate-300 hover:text-white"
              onClick={() => setDevelopment((v) => !v)}>
        Development overlay
        <span aria-hidden="true" className={`relative inline-flex h-4 w-7 items-center rounded-full ${development ? "bg-sky-600" : "bg-slate-600"}`}>
          <span className={`size-3 rounded-full bg-white transition-transform motion-reduce:transition-none ${development ? "translate-x-3.5" : "translate-x-0.5"}`}/>
        </span>
      </button>
    </div>
    {(people.error || appearance.error) && <p role="status" className="px-4 pb-2 text-xs text-amber-300">
      {[people.error, appearance.error].filter(Boolean).join(" ")}
    </p>}
    {cloudReview && <ReviewStrip {...cloud}/>}
  </>;
}
