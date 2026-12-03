import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../lib/api";
import type { CameraReviewMode, CameraSceneReview, CameraStatus, SceneLabel } from "../lib/types";

type Trigger = "auto" | "manual" | "object";

export function useCameraReview(camera: CameraStatus | undefined, mode: CameraReviewMode) {
  const id = camera?.id;
  const epoch = camera?.stream_id;
  const [review, setReview] = useState<CameraSceneReview | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<(trigger: Trigger) => void>(() => {});
  useEffect(() => {
    setReview(null);
    setSending(false);
    setError("");
    if (mode === "off" || !id || !epoch) return;
    const cameraId = id;
    const session = crypto.randomUUID();
    const pulse = mode === "pulse";
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let latest = 0;
    let immediate = 0;
    async function send(trigger: Trigger) {
      const seq = ++latest;
      const result = await api.cameraSceneReview(cameraId,
        AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]), trigger, pulse, session);
      if (seq === latest && !controller.signal.aborted) {
        setReview(result?.stream_id === epoch ? result : null);
        setError("");
      }
      return result;
    }
    function failed(err: unknown) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Snapshot review unavailable.");
    }
    async function poll() {
      let delay = pulse ? 220 : 430;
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
  }, [id, epoch, mode]);
  const onObject = useCallback(() => request.current("object"), []);
  return { review: mode !== "off" && review?.stream_id === epoch ? review : null, error, sending, onObject, checkNow: () => request.current("manual") };
}

export const sceneNames: Record<SceneLabel, string> = {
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
      <p className="basis-full text-slate-400">The backend uses session or passphrase-encrypted storage. You can also set OPENAI_API_KEY on the backend.</p>
      {error && <p role="alert" className="basis-full text-amber-300">{error}</p>}
    </form>
  );
}

export function ReviewStrip({ review, error, sending, checkNow }: ReturnType<typeof useCameraReview>) {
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
