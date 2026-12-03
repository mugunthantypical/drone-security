import { useCallback, useEffect, useRef, useState } from "react";
import { api, subscribe } from "./lib/api";
import type { Adaptation, BusEvent, Incident, PlanItem, Status } from "./lib/types";
import { AgentDecisions } from "./components/AgentDecisions";
import { DroneOperations } from "./components/DroneOperations";
import { Surveillance } from "./components/Surveillance";
import { WorkspaceIcon } from "./components/WorkspaceIcon";
import "./workspace.css";

const pages = {
  surveillance: { title: "Surveillance", icon: "camera", detail: "Camera feeds and incident monitoring." },
  decisions: { title: "Agent decisions", icon: "decisions", detail: "Review the evidence, staff alerts and emergency response for each incident." },
  drone: { title: "Drone operations", icon: "drone", detail: "Aircraft status, flight controls and patrol planning." },
} as const;
type Page = keyof typeof pages;

function route() {
  const hash = window.location.hash.slice(1);
  if (/^(CAM|INC)-/.test(hash)) return { page: "decisions" as Page, incident: hash };
  const [path, query] = hash.replace(/^\//, "").split("?");
  const page: Page = Object.hasOwn(pages, path) ? path as Page : "surveillance";
  return { page, incident: new URLSearchParams(query).get("incident") || undefined };
}

function LocalClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return <time className="workspace-clock" dateTime={now.toISOString()}>
    <WorkspaceIcon name="clock" size={14} />
    {now.toLocaleTimeString([], {hour12:false, hour:"2-digit",minute:"2-digit",second:"2-digit"})}
    <span>LOCAL</span>
  </time>;
}

function describeEvent(event: BusEvent) {
  const data = event.data;
  switch (event.type) {
    case "state": return `${data.from} → ${data.to} ${data.reason ?? ""}`;
    case "incident": return `${String(data.type).replaceAll("_"," ")} · ${data.checkpoint_id}`;
    case "adaptation": return `${data.checkpoint_id} · ${data.field} ${data.old} → ${data.new}`;
    case "mission": return `Mission ${data.event} ${data.outcome ?? ""}`;
    default: return String(data.msg ?? "");
  }
}

export default function App() {
  const [view, setView] = useState(route);
  const [status, setStatus] = useState<Status | null>(null);
  const [plan, setPlan] = useState<PlanItem[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [adaptations, setAdaptations] = useState<Adaptation[]>([]);
  const [log, setLog] = useState<string[]>([]);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [stopError, setStopError] = useState("");
  const nextRefresh = useRef(0);
  const lastApplied = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const refresh = useCallback(async () => {
    const request = ++nextRefresh.current;
    try {
      const [s, p, i, a] = await Promise.all([api.status(), api.plan(), api.incidents(), api.adaptations()]);
      if (request < lastApplied.current) return;
      lastApplied.current = request;
      setStatus(s); setPlan(p); setIncidents(i); setAdaptations(a); setAvailable(true);
    } catch {
      if (request >= lastApplied.current) {
        lastApplied.current = request;
        setAvailable(false);
      }
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 10000);
    const unsubscribe = subscribe(e => {
      if (e.type === "telemetry") {
        setStatus(current => current ? { ...current, telemetry: e.data as Status["telemetry"] } : current);
      } else if (e.type !== "assessment") {
        const line = e.type === "incident_updated" ? "" : describeEvent(e);
        if (line) {
          const entry = `${new Date(e.ts * 1000).toLocaleTimeString()}   ${line}`;
          setLog(lines => [entry, ...lines.filter(existing => existing !== entry)].slice(0, 100));
        }
        void refresh();
      }
    });
    return () => { clearInterval(timer); unsubscribe(); };
  }, [refresh]);
  useEffect(() => {
    const navigate = () => {
      setView(route()); setStopError("");
      requestAnimationFrame(() => { heading.current?.focus({preventScroll:true}); window.scrollTo(0,0); });
    };
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  const page = pages[view.page];
  useEffect(() => { document.title = `${page.title} · DroneSec`; }, [page.title]);

  const gunfireAlert = incidents.find(i => i.gunfire_reported_at && !i.police_contacted_at);
  const cameraAlert = available && (gunfireAlert ?? incidents.find(i =>
    i.camera_id && i.type === "possible_firearm" && i.status === "open"));
  return <div className="workspace-shell">
    <a className="skip-link" href="#workspace-main" onClick={e => { e.preventDefault(); heading.current?.focus(); }}>Skip navigation</a>
    <aside className="workspace-sidebar">
      <a className="brand" href="#/surveillance" aria-label="DroneSec surveillance">
        <span className="brand-mark"><WorkspaceIcon name="focus" size={25}/></span>Drone<span className="brand-accent">Sec</span>
      </a>
      <nav className="workspace-nav" aria-label="Workspace">
        {(Object.keys(pages) as Page[]).map(key => <a key={key} href={`#/${key}`} aria-current={view.page === key ? "page" : undefined}>
          <WorkspaceIcon name={pages[key].icon} size={18}/><span>{pages[key].title}</span>
        </a>)}
      </nav>
      <div className="sidebar-status"><i className={available ? "connected" : ""}/><div><strong>Local backend</strong><small>{available === null ? "Connecting…" : available ? "Connected" : "Unavailable"}</small></div></div>
    </aside>
    <div className="workspace-body">
      <header className="utility-bar"><div>Workspace <span>/</span> <b>{page.title}</b></div><LocalClock/></header>
      <main className="workspace-main" id="workspace-main">
        <div className="page-header"><div><h1 ref={heading} tabIndex={-1}>{page.title}</h1><p>{page.detail}</p></div>
          {view.page !== "drone" && status?.busy && <button className="stop-btn" onClick={() => void api.estop().then(refresh).catch(() => setStopError("Emergency stop request failed. Check the aircraft link."))}>E-STOP</button>}
        </div>
        {stopError && <p role="alert" className="status-warning">{stopError}</p>}
        {available === false && <p role="status" className="status-warning">Local backend unavailable. Reconnecting…</p>}
        {cameraAlert && view.page !== "decisions" && <a role="alert" className="urgent-alert" href={`#/decisions?incident=${encodeURIComponent(cameraAlert.id)}`}>
          <WorkspaceIcon name="alert" size={18}/> {cameraAlert.gunfire_reported_at ? "Operator-reported gunfire" : "Possible firearm"} · {cameraAlert.checkpoint_id}<strong>Review incident →</strong>
        </a>}
        {view.page === "surveillance" && <Surveillance incidents={incidents} available={available === true}/>}
        {view.page === "decisions" && <>
          <AgentDecisions incidents={incidents} onChange={refresh} focusedId={view.incident}/>
          <details className="ops-panel event-log"><summary>Agent activity log</summary>
            {log.length ? <ol>{log.map(entry => <li key={entry}>{entry}</li>)}</ol> : <p>No events received in this session.</p>}
          </details>
        </>}
        {view.page === "drone" && <DroneOperations status={available ? status : null} plan={plan} adaptations={adaptations} onChange={refresh}/>}
      </main>
    </div>
  </div>;
}
