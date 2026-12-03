import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Incident, ResponseSettings, StaffRouteStatus } from "../lib/types";
import {
  cameraLocation, dialerHref, IncidentCard, incidentTitle, isCameraIncident,
  RecordedTime, REVIEW_STATUS, STAFF_ROLES,
} from "./IncidentCard";

interface AgentDecisionsProps {
  incidents: Incident[];
  onChange: () => void;
  focusedId?: string;
}

const ROUTE_LABELS: Record<StaffRouteStatus, string> = {
  ready: "Configured",
  disabled: "Disabled",
  unconfigured: "Setup needed",
};

const FILTERS = [
  { value: "all", label: "All" },
  { value: "camera", label: "Fixed camera" },
  { value: "patrol", label: "Patrol" },
] as const;

export function AgentDecisions({ incidents, onChange, focusedId }: AgentDecisionsProps) {
  const [settings, setSettings] = useState<ResponseSettings | null>(null);
  const [routingError, setRoutingError] = useState(false);
  const [routingAttempt, setRoutingAttempt] = useState(0);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["value"]>("all");
  const [selectedId, setSelectedId] = useState(focusedId);
  const filtered = incidents.filter((incident) => filter === "all" || (filter === "camera") === isCameraIncident(incident));
  const selected = filtered.find((incident) => incident.id === selectedId) ?? filtered[0];
  const pending = incidents.filter((incident) => incident.status === "open" || incident.status === "acknowledged").length;
  const policeDialer = dialerHref(settings?.police_phone);
  const reportId = selected?.id;

  useEffect(() => {
    const controller = new AbortController();
    setRoutingError(false);
    api.responseSettings(controller.signal).then((value) => {
      if (!controller.signal.aborted) setSettings(value);
    }).catch(() => {
      if (!controller.signal.aborted) setRoutingError(true);
    });
    return () => controller.abort();
  }, [routingAttempt]);

  useEffect(() => {
    if (focusedId) {
      setFilter("all");
      setSelectedId(focusedId);
    }
  }, [focusedId]);

  useEffect(() => {
    if (!selectedId && reportId) setSelectedId(reportId);
  }, [reportId, selectedId]);

  useEffect(() => {
    if (focusedId && reportId === focusedId) document.getElementById(focusedId)?.focus();
  }, [focusedId, reportId]);

  return (
    <div className="ad-console">
      <div className="ad-context">
        <section className="ad-surface ad-context-panel" aria-labelledby="ad-protocol">
          <h2 id="ad-protocol">Response protocol</h2>
          <ol className="ad-protocol">
            <li><strong>Inspect evidence.</strong> Verify the location and what the frame shows.</li>
            <li><strong>Record your decision.</strong> Confirm the observation or mark a false alarm.</li>
            <li><strong>Check staff delivery.</strong> Review routing for the supervisor, security, and manager.</li>
            <li><strong>Escalate immediate danger.</strong> Call emergency services directly when needed and record contact after the call.</li>
          </ol>
        </section>
        <section className="ad-surface ad-context-panel" aria-labelledby="ad-routing">
          <h2 id="ad-routing">Response routing</h2>
          {routingError ? (
            <div className="ad-actions">
              <p role="status" className="ad-muted">Routing settings unavailable.</p>
              <button className="ad-action" onClick={() => setRoutingAttempt((attempt) => attempt + 1)}>Retry</button>
            </div>
          ) : settings ? (
            <dl className="ad-routing">
              {STAFF_ROLES.map((role) => (
                <div key={role}><dt>{role}</dt><dd data-route={settings.staff[role]}>{ROUTE_LABELS[settings.staff[role]]}</dd></div>
              ))}
              <div><dt>Police dialer</dt><dd data-route={policeDialer ? "ready" : "unconfigured"}>
                {policeDialer ? settings.police_phone : "Number not configured"}
              </dd></div>
            </dl>
          ) : <p role="status" className="ad-muted">Checking routing settings…</p>}
          {policeDialer && (
            <a className="ad-action ad-action-danger" href={policeDialer}>Open police dialer</a>
          )}
        </section>
      </div>

      <div className="ad-workspace">
        <section className="ad-surface ad-queue" aria-labelledby="ad-queue">
          <header className="ad-queue-head">
            <h2 id="ad-queue">Incident reports</h2>
            {pending > 0 && <span>{pending} to review</span>}
          </header>
          <div className="ad-filters" aria-label="Filter incident reports">
            {FILTERS.map(({ value, label }) => (
              <button key={value} onClick={() => { setFilter(value); setSelectedId(undefined); }}
                      aria-pressed={filter === value}>{label}</button>
            ))}
          </div>
          {filtered.length ? (
            <ul className="ad-queue-list">
              {filtered.map((incident) => (
                <li key={incident.id}>
                  <button aria-pressed={selected?.id === incident.id} onClick={() => setSelectedId(incident.id)}>
                    <strong>{incidentTitle(incident)}</strong>
                    <span>{cameraLocation(incident)} · {REVIEW_STATUS[incident.status]}</span>
                    <RecordedTime seconds={incident.created_at} />
                  </button>
                </li>
              ))}
            </ul>
          ) : <p className="ad-empty">{incidents.length ? "No reports match this filter." : "No incident reports yet."}</p>}
        </section>
        {selected ? <IncidentCard key={selected.id} incident={selected} onChange={onChange} responseSettings={settings} /> : (
          <section className="ad-surface ad-report ad-report-empty">
            <h2>Incident details</h2>
            <p className="ad-muted">Reports show the evidence, operator decision, and recorded notifications.</p>
          </section>
        )}
      </div>
    </div>
  );
}
