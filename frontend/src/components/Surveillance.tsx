import { useRef, useState } from "react";
import type { RefObject } from "react";
import type { Incident } from "../lib/types";
import { CameraPanel, cameraConnection, cameraReference, useCameraInventory } from "./CameraPanel";
import type { CameraEditorState } from "./CameraPanel";
import { incidentTitle } from "./IncidentCard";
import { WorkspaceIcon } from "./WorkspaceIcon";
import "./surveillance.css";

export function Surveillance({ incidents, available, headingRef }: {
  incidents: Incident[];
  available: boolean | null;
  headingRef: RefObject<HTMLHeadingElement>;
}) {
  const inventory = useCameraInventory();
  const [editor, setEditor] = useState<CameraEditorState>(null);
  const [busy, setBusy] = useState(false);
  const returnFocus = useRef<HTMLElement | null>(null);
  const live = inventory.cameras.filter((camera) => camera.state === "live").length;
  const active = inventory.cameras.filter((camera) => camera.incident_monitor?.state === "monitoring").length;
  const open = incidents.filter((incident) => incident.status === "open" || incident.status === "escalated");
  const cameraState = inventory.reachable === null ? "Checking camera service…" : "Camera service unavailable";
  const cameraCount = inventory.cameras.length;

  function openEditor(target: Exclude<CameraEditorState, null>, opener: HTMLElement) {
    returnFocus.current = opener;
    setEditor(target);
  }

  function closeEditor() {
    setEditor(null);
    requestAnimationFrame(() => returnFocus.current?.focus());
  }

  return <>
    <div className="page-header watch-title">
      <div>
        <h1 ref={headingRef} tabIndex={-1}>Surveillance</h1>
        <p>Camera feeds and incident monitoring.</p>
      </div>
      <button type="button" className="watch-control watch-primary" disabled={busy || !inventory.reachable}
              onClick={(event) => openEditor("new", event.currentTarget)}>
        <span className="watch-add-icon" aria-hidden="true">+</span> Add camera
      </button>
    </div>
    <dl className="watch-metrics">
      <div>
        <dt>Live feeds</dt>
        <dd className="watch-metric-value">{inventory.reachable ? live : "—"}{inventory.reachable && <span> / {cameraCount}</span>}</dd>
        <dd className="watch-metric-detail">{inventory.reachable ? `${cameraCount} camera${cameraCount === 1 ? "" : "s"} saved` : cameraState}</dd>
      </div>
      <div>
        <dt>Monitored</dt>
        <dd className="watch-metric-value">{inventory.reachable ? active : "—"}</dd>
        <dd className="watch-metric-detail">Local incident detection</dd>
      </div>
      <div>
        <dt>Open incidents</dt>
        <dd className="watch-metric-value">{available ? open.length : "—"}</dd>
        <dd className="watch-metric-detail">Awaiting staff review</dd>
      </div>
    </dl>
    <div className="watch-grid">
      <CameraPanel inventory={inventory} editor={editor} openEditor={openEditor} closeEditor={closeEditor}
                   busy={busy} setBusy={setBusy} />
      <aside className="watch-rail">
        <section className="watch-panel" aria-labelledby="watch-incidents">
          <header><h2 id="watch-incidents">Incident queue</h2>{available && <span className="watch-meta">{open.length} open</span>}</header>
          {!available ? <p className="watch-empty">{available === null ? "Loading incidents…" : "Incident reports unavailable."}</p> :
            open.length === 0 ? <p className="watch-empty">No open incidents.</p> :
            <ul className="watch-queue">{open.slice(0, 4).map((incident) => {
              const recorded = new Date(incident.created_at * 1000);
              return <li key={incident.id}>
                <a href={`#/decisions?incident=${encodeURIComponent(incident.id)}`}>
                  <span className="watch-severity" data-severity={incident.severity}>{incident.severity}</span>
                  <span className="watch-queue-description">
                    <strong>{incidentTitle(incident)}</strong>
                    <small>{[incident.checkpoint_id, incident.camera_id ? "Fixed camera" : "Patrol"].filter(Boolean).join(" · ")}</small>
                  </span>
                  <time className="watch-meta" dateTime={recorded.toISOString()} title={recorded.toLocaleString()}>
                    {recorded.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}
                  </time>
                </a>
              </li>;
            })}</ul>}
          <a className="watch-rail-link" href="#/decisions">Review in Agent decisions <WorkspaceIcon name="arrow" size={16}/></a>
        </section>
        <section className="watch-panel" aria-labelledby="watch-camera-status">
          <header><h2 id="watch-camera-status">Camera status</h2></header>
          {inventory.reachable && inventory.cameras.map((camera) => {
            const state = cameraConnection(camera);
            return <div className="watch-source" key={camera.id}>
              <span><strong>{camera.name}</strong><small className="watch-meta"><span title={camera.id}>{cameraReference(camera)}</span> · fixed camera</small></span>
              <span className="watch-link-state" data-state={state.toLowerCase()}><i aria-hidden="true" />{state}</span>
            </div>;
          })}
          {(!inventory.reachable || !cameraCount) && <p className="watch-empty">{inventory.reachable ? "No cameras saved." : cameraState}</p>}
        </section>
      </aside>
    </div>
  </>;
}
