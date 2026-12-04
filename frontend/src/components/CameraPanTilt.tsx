import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { CameraDirection } from "../lib/types";

const directions: [CameraDirection, number][] = [["left", -90], ["right", 90], ["up", 0], ["down", 180]];

export function CameraPanTilt({ id }: { id: string }) {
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Camera movement failed.");
    } finally {
      moving.current = false;
      setBusy(false);
    }
  }

  return <div className="watch-action-row">
    <span className="watch-help">Pan / tilt</span>
    <div role="group" aria-label="Camera direction" className="watch-direction-controls">
      {directions.map(([direction, angle]) => <button key={direction} type="button"
        aria-label={`Move camera ${direction}`} title={`Move camera ${direction}`}
        className="watch-direction"
        disabled={!ready || busy} onClick={() => void move(direction)}>
        <svg aria-hidden="true" viewBox="0 0 20 20" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.6"
             strokeLinecap="round" strokeLinejoin="round" style={{ transform: `rotate(${angle}deg)` }}>
          <path d="M10 15V5m-5 5 5-5 5 5" />
        </svg>
      </button>)}
    </div>
    {error && <span role="status" className="watch-help">{error}</span>}
    {error && !ready && <button className="watch-control" onClick={() => setAttempt((n) => n + 1)}>Retry movement</button>}
  </div>;
}
