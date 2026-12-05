import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { CameraDirection } from "../lib/types";

const directions: [CameraDirection, number][] = [["left", -90], ["right", 90], ["up", 0], ["down", 180]];

export function CameraPanTilt({ id, onMoved }: { id: string; onMoved?: () => void }) {
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const moving = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api.cameraPosition(id, controller.signal).then(() => {
      if (!controller.signal.aborted) setReady(true);
    }).catch(() => {
      if (!controller.signal.aborted) setError("Pan and tilt unavailable");
    });
    return () => controller.abort();
  }, [id, attempt]);

  async function move(direction: CameraDirection) {
    if (moving.current) return;
    moving.current = true;
    setBusy(true);
    setError("");
    try {
      await api.moveCamera(id, direction);
      onMoved?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Camera movement failed.");
    } finally {
      moving.current = false;
      setBusy(false);
    }
  }

  return <div className="flex flex-wrap items-center gap-2">
    <span className="text-xs text-slate-400">Pan / tilt</span>
    <div role="group" aria-label="Camera direction" className="flex divide-x divide-slate-700 overflow-hidden rounded-md border border-slate-700">
      {directions.map(([direction, angle]) => <button key={direction} type="button"
        aria-label={`Move camera ${direction}`} title={`Move camera ${direction}`}
        className="grid size-8 place-items-center text-slate-200 hover:bg-slate-700 focus-visible:bg-slate-700 disabled:opacity-40"
        disabled={!ready || busy} onClick={() => void move(direction)}>
        <svg aria-hidden="true" viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.6"
             strokeLinecap="round" strokeLinejoin="round" style={{ transform: `rotate(${angle}deg)` }}>
          <path d="M10 15V5m-5 5 5-5 5 5" />
        </svg>
      </button>)}
    </div>
    {error && <span role="status" className="text-xs text-amber-300">{error}</span>}
    {error && !ready && <button className="text-xs text-sky-300" onClick={() => setAttempt((n) => n + 1)}>Retry movement</button>}
  </div>;
}
