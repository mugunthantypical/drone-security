import { useCallback, useEffect, useRef, useState } from "react";
import { api, subscribe } from "./lib/api";
import { isOpenIncident } from "./lib/incidents";
import type { Adaptation, Incident, PlanItem, Status } from "./lib/types";
import { AgentDecisions } from "./components/AgentDecisions";
import { DroneOperations, getDroneModeLabel } from "./components/DroneOperations";
import { Surveillance } from "./components/Surveillance";
import { WorkspaceIcon } from "./components/WorkspaceIcon";
import "./workspace.css";

const pages = {
  surveillance: { title: "Surveillance", icon: "camera", detail: "Camera feeds and incident monitoring." },
  decisions: { title: "Agent decisions", icon: "decisions", detail: "" },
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

const clockDate = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "2-digit", month: "short" });
const clockTime = new Intl.DateTimeFormat("en-MY", {
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", timeZoneName: "short",
});

function LocalClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return <time className="workspace-clock" dateTime={now.toISOString()}>
    {clockDate.format(now).replace(",", "")} · {clockTime.formatToParts(now).map((part, index) =>
      part.type === "timeZoneName" ? <span key={index}>{part.value}</span> : part.value)}
  </time>;
}

export default function App() {
  const [view, setView] = useState(route);
  const [status, setStatus] = useState<Status | null>(null);
  const [plan, setPlan] = useState<PlanItem[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [adaptations, setAdaptations] = useState<Adaptation[]>([]);
  const [incidentsAvailable, setIncidentsAvailable] = useState<boolean | null>(null);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [stopError, setStopError] = useState("");
  const nextRefresh = useRef(0);
  const lastApplied = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const refresh = useCallback(async () => {
    const request = ++nextRefresh.current;
    const [system, reports] = await Promise.allSettled([
      Promise.all([api.status(), api.plan(), api.adaptations()]),
      api.liveIncidents(),
    ]);
    if (request < lastApplied.current) return;
    lastApplied.current = request;
    setAvailable(system.status === "fulfilled");
    if (system.status === "fulfilled") {
      const [currentStatus, currentPlan, currentAdaptations] = system.value;
      setStatus(currentStatus);
      setPlan(currentPlan);
      setAdaptations(currentAdaptations);
    }
    setIncidentsAvailable(reports.status === "fulfilled");
    if (reports.status === "fulfilled") setIncidents(reports.value);
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 10000);
    const unsubscribe = subscribe(e => {
      if (e.type === "telemetry") {
        setStatus(current => current ? { ...current, telemetry: e.data as Status["telemetry"] } : current);
      } else if (e.type !== "assessment") {
        void refresh();
      }
    });
    return () => { clearInterval(timer); unsubscribe(); };
  }, [refresh]);
  useEffect(() => {
    const navigate = () => {
      const next = route();
      setView(next);
      setStopError("");
      if (!next.incident) {
        requestAnimationFrame(() => { heading.current?.focus({preventScroll:true}); window.scrollTo(0,0); });
      }
    };
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  const page = pages[view.page];
  useEffect(() => { document.title = `${page.title} · DroneSec`; }, [page.title]);

  const openCount = incidents.filter(isOpenIncident).length;
  const gunfireAlert = incidents.find(i => i.gunfire_reported_at && !i.police_contacted_at);
  const cameraAlert = incidentsAvailable && (gunfireAlert ?? incidents.find(i =>
    i.camera_id && i.type === "possible_firearm" && i.status === "open"));
  const alertBanner = cameraAlert && <a role="alert" className="urgent-alert" href={`#/decisions?incident=${encodeURIComponent(cameraAlert.id)}`}>
    <WorkspaceIcon name="alert" size={18}/> {cameraAlert.gunfire_reported_at ? "Operator-reported gunfire" : "Possible firearm"} · {cameraAlert.checkpoint_id}<strong>Review incident →</strong>
  </a>;
  return <div className="workspace-shell">
    <a className="skip-link" href="#workspace-main" onClick={e => { e.preventDefault(); heading.current?.focus(); }}>Skip navigation</a>
    <aside className="workspace-sidebar">
      <a className="brand" href="#/surveillance" aria-label="DroneSec surveillance">
        <img src="/logo.svg" width="28" height="28" alt="" /><span>dronesec</span>
      </a>
      <nav className="workspace-nav" aria-label="Workspace">
        <span className="nav-label" aria-hidden="true">Workspace</span>
        {(Object.keys(pages) as Page[]).map(key => <a key={key} href={`#/${key}`} aria-current={view.page === key ? "page" : undefined}>
          <WorkspaceIcon name={pages[key].icon} size={18}/><span>{pages[key].title}</span>
          {key === "decisions" && incidentsAvailable && <span className="nav-count"
            aria-label={`${openCount} open incidents`}>{openCount}</span>}
        </a>)}
      </nav>
      <div className="sidebar-status">
        <strong><i aria-hidden="true" className={available ? "connected" : ""}/> Local backend</strong>
        <small>{available === null ? "connecting…" : available ? "connected" : "unavailable"} · {window.location.host}</small>
      </div>
    </aside>
    <div className="workspace-body">
      <header className="utility-bar">
        <div className="breadcrumb">Workspace <span>/</span> <b>{page.title}</b></div>
        <div className="utility-status">
          {view.page !== "drone" && status?.busy && <button className="stop-btn" onClick={() => void api.estop().then(refresh).catch(() => setStopError("Emergency stop request failed. Check the aircraft link."))}>E-STOP</button>}
          <LocalClock/>
        </div>
      </header>
      <main className="workspace-main" id="workspace-main">
        {view.page !== "surveillance" && <header className="page-header">
          <div>
            <div className="page-title-row"><h1 ref={heading} tabIndex={-1}>{page.title}</h1>
              {view.page === "drone" && available && status && <span className="mode-tag">{getDroneModeLabel(status.mode)}</span>}
            </div>
            {page.detail && <p>{page.detail}</p>}
          </div>
        </header>}
        {stopError && <p role="alert" className="status-warning">{stopError}</p>}
        {available === false && <p role="status" className="status-warning">Local backend unavailable. Reconnecting…</p>}
        {view.page === "drone" && alertBanner}
        {view.page === "surveillance" && <Surveillance headingRef={heading} incidents={incidents} available={incidentsAvailable} alert={alertBanner}/>}
        {view.page === "decisions" && <AgentDecisions incidents={incidents} available={incidentsAvailable}
          onChange={refresh} focusedId={view.incident}/>}
        {view.page === "drone" && <DroneOperations status={available ? status : null} plan={plan} adaptations={adaptations} onChange={refresh}/>}
      </main>
    </div>
  </div>;
}
