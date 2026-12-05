import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { cameraConnection, cameraReference } from "../lib/cameras";
import { isOpenIncident } from "../lib/incidents";
import type { CameraStatus, Incident } from "../lib/types";
import { incidentTitle } from "./IncidentCard";
import { RemoteStick } from "./RemoteStick";
import { WorkspaceIcon } from "./WorkspaceIcon";

type Overlay = "status" | "queue";
type Inventory = { cameras: CameraStatus[]; reachable: boolean | null };

function CameraStatusList({ cameras, reachable }: Inventory) {
  if (!reachable || !cameras.length) {
    const message = reachable === null ? "Checking camera service…" : reachable ? "No cameras saved." : "Camera service unavailable.";
    return <p className="watch-empty">{message}</p>;
  }
  return <>{cameras.map(camera => {
    const state = cameraConnection(camera);
    return <div className="watch-source" key={camera.id}>
      <span><strong>{camera.name}</strong><small className="watch-meta" title={camera.id}>{cameraReference(camera)} · fixed camera</small></span>
      <span className="watch-link-state" data-state={state.toLowerCase()}><i aria-hidden="true" />{state}</span>
    </div>;
  })}</>;
}

function IncidentQueue({ open, available }: { open: Incident[]; available: boolean | null }) {
  return <>
    {!available || !open.length
      ? <p className="watch-empty">{available === null ? "Loading incidents…" : available ? "No open incidents." : "Incident reports unavailable."}</p>
      : <ul className="watch-queue">{open.slice(0, 4).map(incident => {
        const recorded = new Date(incident.created_at * 1000);
        return <li key={incident.id}>
          <a href={`#/decisions?incident=${encodeURIComponent(incident.id)}`}>
            <span className="watch-severity" data-severity={incident.severity}>{incident.severity}</span>
            <span className="watch-queue-description"><strong>{incidentTitle(incident)}</strong>
              <small>{[incident.checkpoint_id, incident.camera_id ? "Fixed camera" : "Patrol"].filter(Boolean).join(" · ")}</small>
            </span>
            <time className="watch-meta" dateTime={recorded.toISOString()} title={recorded.toLocaleString()}>
              {recorded.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}
            </time>
          </a>
        </li>;
      })}</ul>}
    <a className="watch-rail-link" href="#/decisions">Review in Agent decisions <WorkspaceIcon name="arrow" size={16}/></a>
  </>;
}

export function CameraScreen({ inventory, incidents, incidentsAvailable, editing, alert, controller, previewOptions, children }: {
  inventory: Inventory;
  incidents: Incident[];
  incidentsAvailable: boolean | null;
  editing: boolean;
  alert?: ReactNode;
  controller: ReactNode;
  previewOptions: ReactNode;
  children: ReactNode;
}) {
  const screen = useRef<HTMLElement>(null);
  const sizeButton = useRef<HTMLButtonElement>(null);
  const openController = useRef<HTMLButtonElement>(null);
  const hideController = useRef<HTMLButtonElement>(null);
  const overlayTrigger = useRef<HTMLButtonElement | null>(null);
  const [controllerOpen, setControllerOpen] = useState(true);
  const [source, setSource] = useState<"camera" | "remote">("camera");
  const [overlay, setOverlay] = useState<Overlay | null>(null);
  const [nativeFull, setNativeFull] = useState(false);
  const [windowFull, setWindowFull] = useState(false);
  const full = nativeFull || windowFull;
  const id = useId();
  const open = incidents.filter(isOpenIncident);

  useEffect(() => {
    const sync = () => setNativeFull(document.fullscreenElement === screen.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);

  // Embedded browsers can deny native fullscreen. Keep keyboard focus and scrolling
  // inside the same viewer when expanding it to fill the browser window instead.
  useLayoutEffect(() => {
    if (!windowFull || editing || !screen.current) return;
    const siblings: HTMLElement[] = [];
    for (let node: HTMLElement | null = screen.current; node && node !== document.body; node = node.parentElement) {
      for (const sibling of Array.from(node.parentElement?.children ?? [])) {
        if (sibling !== node && sibling instanceof HTMLElement && !sibling.inert) {
          sibling.inert = true;
          siblings.push(sibling);
        }
      }
    }
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = oldOverflow;
      siblings.forEach(sibling => { sibling.inert = false; });
    };
  }, [windowFull, editing]);

  useEffect(() => {
    if (!editing) return;
    setOverlay(null);
    setWindowFull(false);
    if (document.fullscreenElement === screen.current) void document.exitFullscreen().catch(() => {});
  }, [editing]);

  async function toggleSize() {
    const element = screen.current;
    if (!element) return;
    if (windowFull) {
      setWindowFull(false);
    } else if (document.fullscreenElement === element) {
      await document.exitFullscreen();
    } else {
      try {
        if (!element.requestFullscreen || !document.fullscreenEnabled) {
          setWindowFull(true);
          return;
        }
        await element.requestFullscreen();
      } catch {
        if (element.isConnected) setWindowFull(true);
      }
    }
  }

  function toggleOverlay(next: Overlay, trigger: HTMLButtonElement) {
    overlayTrigger.current = trigger;
    setOverlay(current => current === next ? null : next);
  }

  function showController(show: boolean) {
    setControllerOpen(show);
    requestAnimationFrame(() => (show ? hideController : openController).current?.focus({ preventScroll: true }));
  }

  return <section ref={screen} className="watch-screen" aria-label="Camera screen" data-expanded={full}
    data-controller-open={controllerOpen} data-window-full={windowFull}
    onKeyDown={event => {
      if (event.key !== "Escape") return;
      if (overlay) {
        event.preventDefault();
        setOverlay(null);
        overlayTrigger.current?.focus();
      } else if (windowFull) {
        event.preventDefault();
        setWindowFull(false);
        sizeButton.current?.focus();
      }
    }}>
    <aside className="watch-controller" id={`${id}-controller`} aria-label="Camera controller" hidden={!controllerOpen}>
      <header className="watch-controller-header">
        <h3>Controller</h3>
        <button type="button" ref={hideController} aria-label="Hide controller" title="Hide controller"
          aria-expanded={controllerOpen} aria-controls={`${id}-controller`} onClick={() => showController(false)}>
          <WorkspaceIcon name="hidePanel" size={18}/>
        </button>
        <label className="watch-controller-source">
          Source
          <select aria-label="Controller source" value={source}
            onChange={event => setSource(event.target.value === "remote" ? "remote" : "camera")}>
            <option value="camera">Camera position</option>
            <option value="remote">Physical remote</option>
          </select>
        </label>
      </header>
      <div className="watch-controller-input">
        {source === "remote" ? <RemoteStick visible={controllerOpen}/> : controllerOpen && controller}
      </div>
      {previewOptions}
    </aside>
    <div className="watch-camera-view">
      {children}
      <div className="watch-screen-overlay">
        <div className="watch-screen-dock">
          {alert}
          <div role="group" aria-label="Camera screen controls" className="watch-screen-controls">
            <button type="button" ref={openController} hidden={controllerOpen} aria-label="Open controller" title="Open controller"
              aria-controls={`${id}-controller`} aria-expanded={controllerOpen} onClick={() => showController(true)}>
              <WorkspaceIcon name="showPanel" size={16}/><span className="watch-overlay-label">Controller</span>
            </button>
            <button type="button" title="Camera status" aria-controls={`${id}-status`} aria-expanded={overlay === "status"}
              onClick={e => toggleOverlay("status", e.currentTarget)}>
              <WorkspaceIcon name="camera" size={16}/><span className="watch-overlay-label">Camera status</span>
            </button>
            <button type="button" title="Incident queue" aria-controls={`${id}-queue`} aria-expanded={overlay === "queue"}
              onClick={e => toggleOverlay("queue", e.currentTarget)}>
              <WorkspaceIcon name="queue" size={16}/><span className="watch-overlay-label">Incident queue</span>
              {incidentsAvailable && open.length > 0 && <span className="watch-queue-count">{open.length}</span>}
            </button>
            <button type="button" ref={sizeButton} className="watch-screen-size" aria-label={full ? "Exit full screen" : "Full screen"}
              title={full ? "Exit full screen" : "Full screen"} onClick={() => void toggleSize()}>
              <WorkspaceIcon name={full ? "collapse" : "expand"} size={18}/>
            </button>
          </div>
          <section className="watch-screen-drawer" id={`${id}-status`} aria-label="Camera status" hidden={overlay !== "status"}>
            <h3>Camera status</h3><CameraStatusList {...inventory}/>
          </section>
          <section className="watch-screen-drawer" id={`${id}-queue`} aria-label="Incident queue" hidden={overlay !== "queue"}>
            <h3>Incident queue</h3><IncidentQueue open={open} available={incidentsAvailable}/>
          </section>
        </div>
      </div>
    </div>
  </section>;
}
