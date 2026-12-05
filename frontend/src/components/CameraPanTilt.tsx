import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { CameraDirection } from "../lib/types";
import "./camera-pan-tilt.css";

const directions: CameraDirection[] = ["up", "left", "right", "down"];

export function CameraPanTilt({ id }: { id?: string | null }) {
  return <CameraDirectionPad key={id ?? ""} id={id ?? null} />;
}

function CameraDirectionPad({ id }: { id: string | null }) {
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const moving = useRef(false);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    api.cameraPosition(id, controller.signal).then(() => {
      if (!controller.signal.aborted) setReady(true);
    }).catch((err) => {
      if (!controller.signal.aborted) {
        setError(err instanceof Error ? err.message : "Camera movement unavailable.");
      }
    });
    return () => controller.abort();
  }, [id, attempt]);

  async function move(direction: CameraDirection) {
    if (!id || !ready || moving.current) return;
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

  const canMove = Boolean(id && ready);
  const message = !id ? "Waiting for live video." :
    error || (!ready ? "Checking camera movement…" : busy ? "Moving camera…" : "");

  return (
    <div className="camera-ptz">
      <span className="camera-ptz-label">Pan / tilt</span>
      <div role="group" aria-label="Camera direction" className="camera-ptz-pad">
        <span className="camera-ptz-center" aria-hidden="true" />
        {directions.map(direction => (
          <button key={direction} type="button" data-direction={direction} className="camera-ptz-direction"
            aria-label={`Move camera ${direction}`} title={`Move camera ${direction}`}
            disabled={!canMove} aria-disabled={busy || undefined}
            onKeyDown={event => {
              if (event.repeat && (event.key === "Enter" || event.key === " ")) event.preventDefault();
            }}
            onClick={() => void move(direction)}>
            <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7"
                 strokeLinecap="round" strokeLinejoin="round">
              <path d="M10 15V5m-5 5 5-5 5 5" />
            </svg>
          </button>
        ))}
      </div>
      <div role="status" className="camera-ptz-status">{message}</div>
      {id && error && !ready && (
        <button type="button" className="camera-ptz-retry" onClick={() => {
          setError("");
          setAttempt(current => current + 1);
        }}>Retry movement</button>
      )}
    </div>
  );
}
