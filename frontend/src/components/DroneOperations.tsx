import { useEffect, useId, useRef, useState } from "react";
import { api } from "../lib/api";
import type { Adaptation, PlanItem, Status } from "../lib/types";
import { PlanTable } from "./PlanTable";
import "./DroneOperations.css";

type Operation = "start" | "return" | "stop" | "reset";
type Notice = { kind: "success" | "error"; text: string };

interface DroneOperationsProps {
  status: Status | null;
  plan: PlanItem[];
  adaptations: Adaptation[];
  onChange: () => void;
}

const OPERATIONS = {
  start: { send: api.start, accepted: "Patrol requested. The backend is running its preflight checks." },
  return: { send: api.returnHome, accepted: "Return to base requested." },
  stop: { send: api.estop, accepted: "Emergency stop requested." },
  reset: { send: api.estopReset, accepted: "Emergency stop latch cleared." },
};

const MODES: Record<string, { label: string; description: string }> = {
  sim: { label: "Simulation", description: "Patrol commands control a simulated aircraft." },
  replay: { label: "Replay", description: "Patrol commands control a simulated aircraft during a vision replay." },
  tello: { label: "Tello hardware", description: "Patrol commands control the configured physical aircraft." },
  esp32: { label: "ESP32 · unavailable", description: "The ESP32 aircraft adapter is awaiting hardware support." },
};

export function getDroneModeLabel(mode: string) {
  return MODES[mode]?.label ?? "Unsupported mode";
}

function phaseLabel(state: string) {
  return state.toLowerCase().replaceAll("_", " ").replace(/^\w/, (letter) => letter.toUpperCase());
}

function routeLabel(text: string, limit: number) {
  return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
}

function PatrolRoute({ plan, status }: { plan: PlanItem[]; status: Status | null }) {
  const gridId = useId();
  const titleId = useId();
  const descriptionId = useId();
  const width = Math.max(520, 256 + (plan.length - 1) * 126);
  const height = 236;
  const base = { x: 57, y: 175 };
  const points = plan.map((checkpoint, index) => {
    const progress = index / Math.max(1, plan.length - 1);
    return {
      checkpoint,
      x: plan.length === 1 ? width / 2 : 152 + progress * (width - 243),
      y: 77 + progress ** 2 * 93,
    };
  });
  const route = [base, ...points, base].map(({ x, y }) => `${x},${y}`).join(" ");
  const reportedCheckpoint = status?.checkpoint;
  const hasCheckpoint = reportedCheckpoint === "BASE" || plan.some((point) => point.checkpoint === reportedCheckpoint);
  const checkpointLabel = status?.busy ? "Current checkpoint" : "Last checkpoint";

  return (
    <section className="drone-panel drone-route-panel" aria-labelledby="drone-route-title">
      <header className="drone-section-heading">
        <h2 id="drone-route-title">Patrol route</h2>
        {plan.length > 0 && <span className="drone-section-meta">{plan.length} {plan.length === 1 ? "checkpoint" : "checkpoints"}</span>}
      </header>
      {plan.length === 0 ? (
        <p className="drone-route-empty">Waiting for a configured patrol route.</p>
      ) : (
        <>
          <div className="drone-route-scroll" tabIndex={0} role="region" aria-label="Scrollable patrol route diagram">
            <svg className="drone-route-graphic" viewBox={`0 0 ${width} ${height}`} style={{ minWidth: width * 0.76 }}
                 role="img" aria-labelledby={titleId} aria-describedby={descriptionId}>
              <title id={titleId}>Patrol route schematic</title>
              <desc id={descriptionId}>
                {`Base, then ${plan.map((point) => `${point.checkpoint}, ${point.name}${point.restricted ? ", restricted" : ""}`).join(", then ")}, then return to base.`}
                {hasCheckpoint && ` ${checkpointLabel}: ${reportedCheckpoint === "BASE" ? "Base" : reportedCheckpoint}.`}
              </desc>
              <defs>
                <pattern id={gridId} patternUnits="userSpaceOnUse" width={32} height={32}>
                  <path className="drone-route-grid" d="M32 0H0V32" fill="none" />
                </pattern>
              </defs>
              <rect width={width} height={height} fill={`url(#${gridId})`} />
              {points.filter(({ checkpoint }) => checkpoint.restricted).map(({ checkpoint, x, y }) => (
                <g key={checkpoint.checkpoint}>
                  <rect className="drone-route-restriction" x={x - 55} y={y - 35} width={110} height={76} />
                  <text className="drone-route-zone" x={x} y={y - 42} textAnchor="middle">Restricted zone</text>
                </g>
              ))}
              <polyline className="drone-route-line" points={route} />
              {reportedCheckpoint === "BASE" && <circle className="drone-route-active-ring" cx={base.x} cy={base.y} r={17} />}
              <rect className="drone-route-point" x={base.x - 8} y={base.y - 8} width={16} height={16}
                    data-reported={reportedCheckpoint === "BASE"} />
              <text className="drone-route-id" x={base.x} y={base.y + 32} textAnchor="middle">BASE</text>
              {points.map(({ checkpoint, x, y }) => {
                const reported = reportedCheckpoint === checkpoint.checkpoint;
                return (
                  <g key={checkpoint.checkpoint}>
                    <title>{`${checkpoint.checkpoint} · ${checkpoint.name}`}</title>
                    {reported && <circle className="drone-route-active-ring" cx={x} cy={y} r={16} />}
                    <circle className="drone-route-point" cx={x} cy={y} r={reported ? 6 : 5} data-reported={reported} />
                    <text className="drone-route-id" x={x} y={y - 21} textAnchor="middle">{routeLabel(checkpoint.checkpoint, 17)}</text>
                    <text className="drone-route-name" x={x} y={y + 30} textAnchor="middle">{routeLabel(checkpoint.name, 21)}</text>
                  </g>
                );
              })}
            </svg>
          </div>
          <div className="drone-route-caption drone-section-meta">
            <span>Schematic route order</span>
            {hasCheckpoint && <span>{checkpointLabel} · {reportedCheckpoint}</span>}
          </div>
        </>
      )}
    </section>
  );
}

function MetricValue({ value, unit }: { value?: number | null; unit: string }) {
  if (value == null || !Number.isFinite(value)) return <>—</>;
  return <>{value.toLocaleString(undefined, { maximumFractionDigits: 2 })}<span className="drone-unit">{unit}</span></>;
}

function TelemetryPanel({ status }: { status: Status | null }) {
  const telemetry = status?.telemetry;
  const sampleTime = telemetry?.ts == null ? null : new Date(telemetry.ts * 1000);
  const [now, setNow] = useState(Date.now);
  const hasSampleTime = telemetry?.ts != null;

  useEffect(() => {
    if (!hasSampleTime || !status?.busy) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [hasSampleTime, status?.busy]);

  const current = Boolean(status?.busy && sampleTime && now - sampleTime.getTime() <= 5000);
  const sim = status?.mode === "sim" || status?.mode === "replay";
  const heading = sim ? "Simulated telemetry" : "Aircraft telemetry";
  const yaw = telemetry?.yaw_deg;
  const aircraft = telemetry ? telemetry.flying ? "Airborne" : "On ground" : "—";

  return (
    <section className="drone-panel drone-telemetry" aria-labelledby="drone-telemetry-title">
      <header className="drone-section-heading">
        <h2 id="drone-telemetry-title">{heading}</h2>
        <span className="drone-section-meta">
          {telemetry
            ? `${current ? "Current sample" : "Last recorded"} · link ${telemetry.connected ? "connected" : "disconnected"}`
            : "Waiting for telemetry"}
        </span>
      </header>
      <dl className="drone-metrics">
        <div>
          <dt>Battery</dt>
          <dd><MetricValue value={telemetry?.battery} unit="%" /></dd>
          {telemetry && Number.isFinite(telemetry.battery) && (
            <meter min={0} max={100} value={Math.min(100, Math.max(0, telemetry.battery))} aria-label="Battery remaining" />
          )}
        </div>
        <div>
          <dt>Altitude</dt>
          <dd><MetricValue value={telemetry ? telemetry.height_cm / 100 : null} unit=" m" /></dd>
        </div>
        <div>
          <dt>Yaw</dt>
          <dd className="drone-yaw">
            <span><MetricValue value={yaw} unit="°" /></span>
            {yaw != null && Number.isFinite(yaw) && (
              <svg className="drone-compass" width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
                <circle cx="13" cy="13" r="11" />
                <path d="M13 13V4" transform={`rotate(${yaw} 13 13)`} />
                <circle cx="13" cy="13" r="2" />
              </svg>
            )}
          </dd>
        </div>
        <div>
          <dt>{sim ? "Aircraft state" : "Temperature"}</dt>
          <dd className={sim ? "drone-aircraft-state" : undefined}>
            {sim ? aircraft : <MetricValue value={telemetry?.temperature_c} unit=" °C" />}
          </dd>
        </div>
      </dl>
      {sampleTime && Number.isFinite(sampleTime.getTime()) && (
        <p className="drone-telemetry-sample drone-section-meta">
          <time dateTime={sampleTime.toISOString()}>{sampleTime.toLocaleString()}</time>
          {!sim && <> · {aircraft}</>}
        </p>
      )}
    </section>
  );
}

function EmergencyBanner({ status }: { status: Status | null }) {
  if (!status || (status.state !== "EMERGENCY" && !status.estop_latched)) return null;
  const outcome = status.summary?.outcome;
  const label = status.estop_latched ? "Emergency stop latched"
    : status.busy ? "Flight phase: Emergency"
      : outcome === "emergency" ? "Last mission ended in emergency" : "Last flight phase: Emergency";
  const details = [
    status.summary?.mission,
    status.checkpoint ? `Checkpoint ${status.checkpoint}` : null,
    status.estop_latched ? null : "Emergency stop clear",
  ].filter(Boolean).join(" · ");

  return (
    <div className="drone-emergency-banner" role={status.estop_latched || status.busy ? "alert" : "status"}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path d="M12 3l10 18H2L12 3zM12 10v5m0 3v.5" />
      </svg>
      <div>
        <strong>{label}</strong>
        {details && <span className="drone-banner-details">{details}</span>}
      </div>
      {outcome && outcome !== "running" && <span className="drone-banner-outcome">Outcome · {outcome}</span>}
    </div>
  );
}

export function DroneOperations({ status, plan, adaptations, onChange }: DroneOperationsProps) {
  const [pending, setPending] = useState<Operation[]>([]);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [physicalReady, setPhysicalReady] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const requests = useRef(new Set<Operation>());
  const requestVersion = useRef(0);
  const mode = status ? MODES[status.mode] : undefined;
  const physical = status?.mode === "tello";
  const controlsAvailable = physical || status?.mode === "sim" || status?.mode === "replay";
  const stopped = Boolean(status?.estop_latched);
  const canStart = controlsAvailable && !status?.busy && !stopped && pending.length === 0;
  const canReturn = controlsAvailable && status?.busy && !stopped && pending.length === 0;
  const canReset = controlsAvailable && stopped && !status?.busy && pending.length === 0;
  const phase = status?.state ? phaseLabel(status.state) : "—";
  const mission = status?.summary?.mission || status?.mission_id || "—";
  const outcome = status?.summary?.outcome;

  useEffect(() => {
    if ((!physical || !canStart) && dialog.current?.open) dialog.current.close();
  }, [physical, canStart]);

  async function send(operation: Operation) {
    if (!controlsAvailable || requests.current.has(operation)) return;
    if (operation === "start" && (!canStart || (physical && !physicalReady))) return;
    if (operation === "return" && !canReturn) return;
    if (operation === "reset" && !canReset) return;
    if (operation === "stop" && stopped) return;
    if (operation !== "stop" && requests.current.size > 0) return;

    const id = ++requestVersion.current;
    requests.current.add(operation);
    setPending([...requests.current]);
    setNotice(null);
    if (dialog.current?.open) dialog.current.close();

    try {
      if (operation === "start") {
        const current = await api.status();
        if (requestVersion.current !== id) return;
        if (current.mode !== status?.mode || current.busy || current.estop_latched) {
          throw new Error("Patrol state changed. Review the current controls before starting.");
        }
      }
      await OPERATIONS[operation].send();
      if (requestVersion.current === id) setNotice({ kind: "success", text: OPERATIONS[operation].accepted });
    } catch (error) {
      if (requestVersion.current === id) {
        setNotice({ kind: "error", text: error instanceof Error ? error.message : "The command request failed." });
      }
    } finally {
      requests.current.delete(operation);
      setPending([...requests.current]);
      try {
        await onChange();
      } catch {
        if (requestVersion.current === id) {
          setNotice((current) => current
            ? { ...current, text: `${current.text} Status refresh failed.` }
            : { kind: "error", text: "Could not refresh patrol status." });
        }
      }
    }
  }

  function requestStart() {
    if (!canStart) return;
    if (physical) {
      setPhysicalReady(false);
      dialog.current?.showModal();
    } else {
      void send("start");
    }
  }

  return (
    <div className="drone-operations">
      <EmergencyBanner status={status} />

      <div className="drone-fleet-grid">
        <section className="drone-overview drone-panel" aria-labelledby="drone-overview-title">
          <header className="drone-section-heading">
            <h2 id="drone-overview-title">Fleet overview</h2>
          </header>
          <dl className="drone-mission">
            <div><dt>Flight phase</dt><dd>{phase}</dd></div>
            <div><dt>{status?.busy ? "Active mission" : "Last mission"}</dt><dd className="drone-mission-name">{mission}</dd></div>
            <div><dt>Checkpoint</dt><dd>{status?.checkpoint || "—"}</dd></div>
            <div><dt>Emergency stop</dt><dd>{status ? stopped ? "Latched" : "Clear" : "—"}</dd></div>
            <div><dt>Last outcome</dt><dd>{outcome && outcome !== "running" ? outcome : "—"}</dd></div>
          </dl>
          {mode?.description && <p className="drone-mode-note">{mode.description}</p>}
        </section>

        <PatrolRoute status={status} plan={plan} />
      </div>

      <div className="drone-detail-grid">
        <TelemetryPanel status={status} />

        <section className="drone-panel drone-controls" aria-labelledby="flight-controls-title">
          <div>
            <h2 id="flight-controls-title">Flight controls</h2>
            <p className="drone-control-note">
              {stopped ? "Emergency stop is latched. Reset it to allow another patrol."
                : !controlsAvailable ? "Controls become available when a supported patrol backend is ready."
                  : "Start the configured route, request a return, or stop the aircraft."}
            </p>
          </div>
          <div className="drone-control-buttons">
            <button type="button" className="drone-button drone-primary" disabled={!canStart}
                    onClick={requestStart}>{pending.includes("start") ? "Requesting…" : "Start patrol"}</button>
            <button type="button" className="drone-button" disabled={!canReturn}
                    onClick={() => void send("return")}>Return to base</button>
          </div>
          {stopped ? (
            <button type="button" className="drone-button drone-emergency" disabled={!canReset}
                    onClick={() => void send("reset")}>Reset emergency stop</button>
          ) : (
            <button type="button" className="drone-button drone-emergency"
                    disabled={!controlsAvailable || pending.includes("stop")}
                    onClick={() => void send("stop")}><span aria-hidden="true" /> Emergency stop</button>
          )}
          {notice && (
            <p role={notice.kind === "error" ? "alert" : "status"}
               className={`drone-notice${notice.kind === "error" ? " drone-notice-error" : ""}`}>{notice.text}</p>
          )}
        </section>
      </div>

      <PlanTable plan={plan} adaptations={adaptations} />

      <dialog ref={dialog} className="drone-confirm" aria-labelledby="physical-patrol-title"
              onClose={() => setPhysicalReady(false)}>
        <h2 id="physical-patrol-title">Start a physical patrol</h2>
        <p>The configured Tello may take off once its preflight checks pass.</p>
        <label className="drone-confirm-check">
          <input type="checkbox" checked={physicalReady}
                 onChange={(event) => setPhysicalReady(event.target.checked)} />
          I have cleared the flight area and am ready to supervise the aircraft.
        </label>
        <div className="drone-control-buttons">
          <button type="button" className="drone-button" onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="button" className="drone-button drone-primary" disabled={!physicalReady || !canStart}
                  onClick={() => void send("start")}>Start physical patrol</button>
        </div>
      </dialog>
    </div>
  );
}
