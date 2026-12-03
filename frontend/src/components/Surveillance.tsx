import type { Incident } from "../lib/types";
import { CameraPanel, useCameraInventory } from "./CameraPanel";
import { WorkspaceIcon } from "./WorkspaceIcon";

export function Surveillance({ incidents, available }: { incidents: Incident[]; available: boolean }) {
  const inventory = useCameraInventory();
  const live = inventory.cameras.filter(camera => camera.state === "live").length;
  const active = inventory.cameras.filter(camera => camera.incident_monitor?.state === "monitoring").length;
  const open = incidents.filter(incident => incident.status === "open" || incident.status === "escalated");
  const metrics = [
    { label: "Live feeds", value: inventory.reachable ? live : "—", icon: "camera", detail: inventory.reachable ? `${inventory.cameras.length} saved` : "Checking connection" },
    { label: "Monitored feeds", value: inventory.reachable ? active : "—", icon: "focus", detail: "Local incident detection" },
    { label: "Open incidents", value: available ? open.length : "—", icon: "alert", detail: "Awaiting staff review" },
  ] as const;
  return <>
    <div className="overview-metrics">
      {metrics.map(metric => <div className="overview-metric" key={metric.label}>
        <span className="metric-icon"><WorkspaceIcon name={metric.icon} size={19}/></span>
        <div><p>{metric.label}</p><strong>{metric.value}</strong><small>{metric.detail}</small></div>
      </div>)}
    </div>
    <div className="watch-grid">
      <CameraPanel inventory={inventory} />
      <aside className="watch-rail">
        <section className="ops-panel queue-panel">
          <header><h2>Incident queue</h2><WorkspaceIcon name="layers" size={17}/></header>
          {!available ? <p className="rail-empty">Waiting for incident data.</p> : open.length === 0 ?
            <p className="rail-empty">No incidents awaiting review.</p> :
            <ul>{open.slice(0, 4).map(incident => <li key={incident.id}>
              <a href={`#/decisions?incident=${encodeURIComponent(incident.id)}`}>
                <div className="queue-meta"><span className={incident.severity === "incident" ? "severity serious" : "severity"}>
                  {incident.severity}</span><time>{new Date(incident.created_at * 1000).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})}</time></div>
                <strong>{incident.type.replaceAll("_", " ")}</strong><small>{incident.checkpoint_id} · {incident.camera_id ? "Fixed camera" : "Patrol"}</small>
              </a></li>)}</ul>}
          <a className="rail-link" href="#/decisions">Open agent decisions <WorkspaceIcon name="arrow" size={15}/></a>
        </section>
        <section className="ops-panel sources-panel">
          <header><h2>Camera status</h2><WorkspaceIcon name="activity" size={17}/></header>
          {inventory.reachable && inventory.cameras.map(camera => <div className="source-row" key={camera.id}>
            <span className="source-icon"><WorkspaceIcon name="camera" size={16}/></span><div><strong>{camera.name}</strong><small>Fixed camera</small></div>
            <span className={'link-state '+(camera.state === "live" ? "online" : "")}><i/>{camera.state === "live" ? "Live" : camera.state === "connecting" ? "Connecting" : "Offline"}</span>
          </div>)}
          {(!inventory.reachable || !inventory.cameras.length) && <p className="rail-empty">{inventory.reachable ? "No cameras saved." : "Waiting for camera status."}</p>}
        </section>
      </aside>
    </div>
  </>;
}
