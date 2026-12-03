import { useEffect, useRef, useState } from "react";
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

function phaseLabel(state: string) {
  return state.toLowerCase().replaceAll("_", " ").replace(/^\w/, (letter) => letter.toUpperCase());
}

function AircraftReference() {
  const [available, setAvailable] = useState(true);
  return (
    <figure className="drone-reference">
      {available && <img src="/images/patrol-drone.webp" alt=""
                         width={640} height={320} onError={() => setAvailable(false)} />}
      <figcaption>Aircraft reference <span>Concept illustration</span></figcaption>
    </figure>
  );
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
  const link = !telemetry ? null : telemetry.connected ? "Connected" : "Disconnected";
  const aircraft = !telemetry ? null : telemetry.flying ? "Airborne" : "On ground";
  const sim = status?.mode === "sim" || status?.mode === "replay";
  const units = (value: number | null | undefined, unit: string) =>
    typeof value === "number" && Number.isFinite(value) ? `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}${unit}` : "—";

  return (
    <section className="drone-panel" aria-labelledby="drone-telemetry-title">
      <header className="drone-section-heading">
        <h2 id="drone-telemetry-title">{sim ? "Simulated telemetry" : "Aircraft telemetry"}</h2>
        <span className={`drone-pill${current ? " drone-pill-current" : ""}`}>
          {telemetry ? current ? "Current sample" : "Last recorded" : "Waiting for data"}
        </span>
      </header>
      <dl className="drone-metrics">
        <div>
          <dt>Battery</dt>
          <dd>{units(telemetry?.battery, "%")}</dd>
          {telemetry && Number.isFinite(telemetry.battery) && (
            <meter min={0} max={100} value={Math.min(100, Math.max(0, telemetry.battery))} aria-label="Battery remaining" />
          )}
        </div>
        <div>
          <dt>Altitude</dt>
          <dd>{units(telemetry?.height_cm == null ? null : telemetry.height_cm / 100, " m")}</dd>
        </div>
        <div>
          <dt>Yaw</dt>
          <dd>{units(telemetry?.yaw_deg, "°")}</dd>
        </div>
        <div>
          <dt>{sim ? "Aircraft state" : "Temperature"}</dt>
          <dd>{sim ? aircraft ?? "—" : units(telemetry?.temperature_c, " °C")}</dd>
        </div>
      </dl>
      <p className="drone-meta-line">
        {telemetry ? (
          <>
            {current ? "Link" : "Recorded link"} <strong>{link}</strong>
            {!sim && <> · <strong>{aircraft}</strong></>}
            {sampleTime && Number.isFinite(sampleTime.getTime()) && (
              <> · <time dateTime={sampleTime.toISOString()}>{sampleTime.toLocaleString()}</time></>
            )}
          </>
        ) : "Telemetry appears when a patrol reports its first sample."}
      </p>
    </section>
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
  const modeLabel = mode?.label ?? (status ? "Unsupported mode" : "Connecting");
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
      <section className="drone-overview drone-panel" aria-labelledby="drone-overview-title">
        <div className="drone-overview-copy">
          <header className="drone-section-heading">
            <h2 id="drone-overview-title">Fleet overview</h2>
            <span className="drone-pill">{modeLabel}</span>
          </header>
          <p className="drone-overview-description">
            {mode?.description ?? (status ? "Flight controls are unavailable in this backend mode." : "Waiting for the patrol backend.")}
          </p>
          <dl className="drone-mission">
            <div><dt>Flight phase</dt><dd>{phase}</dd></div>
            <div><dt>{status?.busy ? "Active mission" : "Last mission"}</dt><dd>{mission}</dd></div>
            <div><dt>Checkpoint</dt><dd>{status?.checkpoint || "—"}</dd></div>
            <div><dt>Emergency stop</dt><dd className={stopped ? "drone-warning" : ""}>{status ? stopped ? "Latched" : "Clear" : "—"}</dd></div>
          </dl>
          {outcome && outcome !== "running" && <p className="drone-meta-line">Last outcome <strong>{outcome}</strong></p>}
        </div>
        <AircraftReference />
      </section>

      <div className="drone-detail-grid">
        <TelemetryPanel status={status} />

        <section className="drone-panel" aria-labelledby="flight-controls-title">
          <header className="drone-section-heading">
            <h2 id="flight-controls-title">Flight controls</h2>
          </header>
          <p className="drone-control-note">
            {stopped ? "Emergency stop is latched. Reset it to allow another patrol."
              : !controlsAvailable ? "Controls become available when a supported patrol backend is ready."
                : "Start the configured route, request a return, or stop the aircraft in an emergency."}
          </p>
          <div className="drone-control-buttons">
            <button type="button" className="drone-button drone-primary" disabled={!canStart}
                    onClick={requestStart}>{pending.includes("start") ? "Requesting…" : "Start patrol"}</button>
            <button type="button" className="drone-button" disabled={!canReturn}
                    onClick={() => void send("return")}>Return to base</button>
            {stopped ? (
              <button type="button" className="drone-button" disabled={!canReset}
                      onClick={() => void send("reset")}>Reset emergency stop</button>
            ) : (
              <button type="button" className="drone-button drone-emergency"
                      disabled={!controlsAvailable || pending.includes("stop")}
                      onClick={() => void send("stop")}>Emergency stop</button>
            )}
          </div>
          {notice && (
            <p role={notice.kind === "error" ? "alert" : "status"}
               className={`drone-notice${notice.kind === "error" ? " drone-warning" : ""}`}>{notice.text}</p>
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
