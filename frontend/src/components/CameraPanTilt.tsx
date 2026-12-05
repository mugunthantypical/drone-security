import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { CameraDirection, CameraPosition } from "../lib/types";
import "./camera-pan-tilt.css";

const directions: CameraDirection[] = ["up", "left", "right", "down"];
const defaultPollIntervalMs = 1000;
const maxTimerMs = 2_147_483_647;
const readTimeoutMs = 5000;
const movementThreshold = 0.01;

interface Reading {
  position: CameraPosition;
  requestedAt: number;
  change: CameraDirection[] | null;
}

function observedChange(previous: CameraPosition, current: CameraPosition): CameraDirection[] {
  const change: CameraDirection[] = [];
  const pan = current.pan - previous.pan;
  const tilt = current.tilt - previous.tilt;
  if (Math.abs(pan) >= movementThreshold) change.push(pan < 0 ? "left" : "right");
  if (Math.abs(tilt) >= movementThreshold) change.push(tilt < 0 ? "down" : "up");
  return change;
}

function formatPosition(value: number | undefined) {
  return value === undefined ? "—" : (Math.round(value * 100) / 100).toFixed(2);
}

export function CameraPanTilt({ id, pollIntervalMs = defaultPollIntervalMs }: { id?: string | null; pollIntervalMs?: number }) {
  const interval = Number.isFinite(pollIntervalMs) && pollIntervalMs > 0 ?
    Math.max(250, Math.min(pollIntervalMs, maxTimerMs)) : defaultPollIntervalMs;
  return <CameraDirectionPad key={`${id ?? ""}:${interval}`} id={id ?? null} pollIntervalMs={interval} />;
}

function CameraDirectionPad({ id, pollIntervalMs }: { id: string | null; pollIntervalMs: number }) {
  const [reading, setReading] = useState<Reading | null>(null);
  const [busy, setBusy] = useState(false);
  const [positionError, setPositionError] = useState("");
  const [moveError, setMoveError] = useState("");
  const pad = useRef<HTMLDivElement>(null);
  const actions = useRef<{ refresh(): void; move(direction: CameraDirection): Promise<void> } | null>(null);

  useEffect(() => {
    if (!id) return;
    const cameraId = id;
    const recoveryIntervalMs = Math.min(pollIntervalMs * 3, maxTimerMs);
    const maxPositionAgeMs = Math.max(3500, Math.min(recoveryIntervalMs, 15000));
    let disposed = false;
    let visibilityVersion = 0;
    let moving = false;
    let last: Reading | null = null;
    let pendingRead: Promise<void> | null = null;
    let abortRead: AbortController | null = null;
    let nextPoll: ReturnType<typeof setTimeout>;
    let expiration: ReturnType<typeof setTimeout>;

    function active() {
      return !disposed && pad.current?.isConnected === true && !document.hidden;
    }

    function fresh() {
      return last !== null && performance.now() - last.requestedAt < maxPositionAgeMs;
    }

    function clearReading(message: string) {
      clearTimeout(expiration);
      last = null;
      setReading(null);
      setPositionError(message);
    }

    async function readPosition() {
      const controller = new AbortController();
      abortRead = controller;
      const version = visibilityVersion;
      const requestedAt = performance.now();
      const timeout = setTimeout(() => controller.abort(), readTimeoutMs);
      try {
        const position = await api.cameraPosition(cameraId, controller.signal);
        if (!active() || version !== visibilityVersion) return;
        if (!position || ![position.pan, position.tilt].every(axis => Number.isFinite(axis) && Math.abs(axis) <= 1)) {
          throw new Error("The camera returned an invalid position.");
        }
        const age = performance.now() - requestedAt;
        if (age >= maxPositionAgeMs) {
          clearReading("The camera position is stale.");
          return;
        }
        const change = last && fresh() ? observedChange(last.position, position) : null;
        last = { position, requestedAt, change };
        setReading(last);
        setPositionError("");
        clearTimeout(expiration);
        expiration = setTimeout(() => clearReading("The camera position is stale."), maxPositionAgeMs - age);
      } catch (err) {
        if (active() && version === visibilityVersion) {
          clearReading(controller.signal.aborted ? "Camera position readback timed out." :
            err instanceof Error ? err.message : "Camera position unavailable.");
        }
      } finally {
        clearTimeout(timeout);
        abortRead = null;
      }
    }

    function schedule() {
      nextPoll = setTimeout(refresh, last === null ? recoveryIntervalMs : pollIntervalMs);
    }

    function refresh() {
      if (!active() || moving || pendingRead) return;
      clearTimeout(nextPoll);
      const version = visibilityVersion;
      pendingRead = readPosition().finally(() => {
        pendingRead = null;
        if (active() && !moving) {
          if (version === visibilityVersion) schedule();
          else refresh();
        }
      });
    }

    async function move(direction: CameraDirection) {
      if (!active() || moving || !fresh()) return;
      const version = visibilityVersion;
      moving = true;
      let sent = false;
      clearTimeout(nextPoll);
      setBusy(true);
      setMoveError("");
      try {
        await pendingRead;
        if (!active() || version !== visibilityVersion || !fresh()) return;
        // The POST returns an accepted target. Only GET measurements update the readout.
        sent = true;
        await api.moveCamera(cameraId, direction);
      } catch (err) {
        if (!disposed) setMoveError(err instanceof Error ? err.message : "Camera movement failed.");
      } finally {
        let readVersion: number | undefined;
        if (active() && sent) {
          readVersion = visibilityVersion;
          await readPosition();
        }
        if (!disposed) {
          moving = false;
          setBusy(false);
          if (active()) {
            if (readVersion === visibilityVersion) schedule();
            else refresh();
          }
        }
      }
    }

    function visibilityChanged() {
      if (document.hidden) {
        visibilityVersion++;
        clearTimeout(nextPoll);
        abortRead?.abort();
        clearReading("");
      } else {
        refresh();
      }
    }

    actions.current = { refresh, move };
    document.addEventListener("visibilitychange", visibilityChanged);
    queueMicrotask(refresh);
    return () => {
      disposed = true;
      actions.current = null;
      document.removeEventListener("visibilitychange", visibilityChanged);
      clearTimeout(nextPoll);
      clearTimeout(expiration);
      abortRead?.abort();
    };
  }, [id, pollIntervalMs]);

  const canMove = Boolean(id && reading);
  const message = !id ? "Waiting for live video." : busy ? "Camera step in progress…" :
    positionError || moveError || (!reading ? "Reading camera position…" : "");
  const change = reading?.change;

  return (
    <div className="camera-ptz" ref={pad}>
      <span className="camera-ptz-label">Pan / tilt</span>
      <div role="group" aria-label="Camera direction" className="camera-ptz-pad">
        <span className="camera-ptz-center" aria-hidden="true" data-steady={change?.length === 0} />
        {directions.map(direction => (
          <button key={direction} type="button" data-direction={direction} className="camera-ptz-direction"
            data-observed={change?.includes(direction) || undefined}
            aria-label={`Move camera ${direction}`} title={`Move camera ${direction}`}
            disabled={!canMove} aria-disabled={busy || undefined}
            onKeyDown={event => {
              if (event.repeat && (event.key === "Enter" || event.key === " ")) event.preventDefault();
            }}
            onClick={() => void actions.current?.move(direction)}>
            <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7"
                 strokeLinecap="round" strokeLinejoin="round">
              <path d="M10 15V5m-5 5 5-5 5 5" />
            </svg>
          </button>
        ))}
      </div>
      <div className="camera-ptz-readout">
        <span className="camera-ptz-label">Measured position <span className="camera-ptz-units">(normalized)</span></span>
        <dl className="camera-ptz-axes">
          <div><dt>Pan</dt><dd>{formatPosition(reading?.position.pan)}</dd></div>
          <div><dt>Tilt</dt><dd>{formatPosition(reading?.position.tilt)}</dd></div>
        </dl>
        {change && (
          <p className="camera-ptz-change">{change.length ? `Moved ${change.join(" and ")}.` : "No notable change."}</p>
        )}
      </div>
      <div role="status" className="camera-ptz-status">{message}</div>
      {id && positionError && !busy && (
        <button type="button" className="camera-ptz-retry" onClick={() => actions.current?.refresh()}>Retry position</button>
      )}
    </div>
  );
}
