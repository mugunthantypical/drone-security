import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useCameraInventory } from "../lib/cameras";
import { isOpenIncident } from "../lib/incidents";
import type { Incident, ResponseSettings } from "../lib/types";
import {
  cameraLocation, IncidentCard, incidentTitle, isCameraIncident, RecordedTime, REVIEW_STATUS, SeverityTag,
} from "./IncidentCard";

interface AgentDecisionsProps {
  incidents: Incident[];
  available: boolean | null;
  onChange: () => void;
  focusedId?: string;
}

const FILTERS = [
  { value: "all", label: "All" },
  { value: "camera", label: "Fixed camera" },
  { value: "patrol", label: "Patrol" },
] as const;

type SourceFilter = (typeof FILTERS)[number]["value"];

interface Selection {
  focusedId?: string;
  selectedId?: string;
  filter: SourceFilter;
}

export function AgentDecisions({ incidents, available, onChange, focusedId }: AgentDecisionsProps) {
  const { cameras, reachable } = useCameraInventory();
  const [settings, setSettings] = useState<ResponseSettings | null>(null);
  const [selection, setSelection] = useState<Selection>({ focusedId, selectedId: focusedId, filter: "all" });
  const { filter, selectedId }: Selection = selection.focusedId === focusedId ? selection :
    { filter: "all", selectedId: focusedId };
  const mixedSources = incidents.some(isCameraIncident) && incidents.some((i) => !isCameraIncident(i));
  const filtered = mixedSources && filter !== "all"
    ? incidents.filter((incident) => (filter === "camera") === isCameraIncident(incident))
    : incidents;
  const missingFocusedReport = focusedId && selectedId === focusedId && !incidents.some((i) => i.id === focusedId);
  const selected = missingFocusedReport ? undefined : filtered.find((i) => i.id === selectedId) ?? filtered[0];
  const reportId = selected?.id;
  const needsDialer = available === true && !!selected && isCameraIncident(selected) &&
    selected.type === "possible_firearm" && selected.police_contacted_at == null;

  useEffect(() => {
    if (!needsDialer || settings) return;
    const controller = new AbortController();
    api.responseSettings(controller.signal).then((value) => {
      if (!controller.signal.aborted) setSettings(value);
    }).catch(() => {
      // A dialer is optional. The report still shows its manual phone action when needed.
    });
    return () => controller.abort();
  }, [needsDialer, settings]);

  useEffect(() => {
    if (selection.focusedId !== focusedId || (!selectedId && reportId)) {
      setSelection({ focusedId, filter, selectedId: selectedId ?? reportId });
    }
  }, [filter, focusedId, reportId, selectedId, selection.focusedId]);

  useEffect(() => {
    if (available && focusedId && reportId === focusedId) document.getElementById(focusedId)?.focus();
  }, [available, focusedId, reportId]);

  const live = cameras.filter((camera) => camera.state === "live").length;
  const monitored = cameras.filter((camera) => camera.incident_monitor?.state === "monitoring").length;
  const open = incidents.filter(isOpenIncident).length;
  const cameraDetail = reachable === null ? "Checking camera service…" :
    reachable ? `${cameras.length} camera${cameras.length === 1 ? "" : "s"} saved` : "Camera service unavailable";
  const metrics = (
    <dl className="ad-metrics" aria-label="Monitoring totals">
      <div>
        <dt>Live feeds</dt>
        <dd className="ad-metric-value">{reachable ? live : "—"}{reachable && <span> / {cameras.length}</span>}</dd>
        <dd className="ad-metric-detail">{cameraDetail}</dd>
      </div>
      <div>
        <dt>Monitored</dt>
        <dd className="ad-metric-value">{reachable ? monitored : "—"}</dd>
        <dd className="ad-metric-detail">Local incident detection</dd>
      </div>
      <div>
        <dt>Open incidents</dt>
        <dd className="ad-metric-value">{available ? open : "—"}</dd>
        <dd className="ad-metric-detail">Awaiting staff review</dd>
      </div>
    </dl>
  );

  if (!available || !incidents.length) {
    const message = available === null ? "Loading incidents…" :
      available ? "No live incidents yet." : "Incident reports unavailable.";
    return <>{metrics}<p className="ad-surface ad-page-status" role="status">{message}</p></>;
  }

  const pending = incidents.filter((i) => i.status === "open" || i.status === "acknowledged").length;
  return <>
    {metrics}
    <div className="ad-console ad-workspace">
      <section className="ad-surface ad-queue" aria-labelledby="ad-queue">
        <header className="ad-queue-head">
          <h2 id="ad-queue">Incident reports</h2>
          {pending > 0 && <span>{pending} to review</span>}
        </header>
        {mixedSources && (
          <div className="ad-filters" role="group" aria-label="Filter incident reports">
            {FILTERS.map(({ value, label }) => (
              <button type="button" key={value} onClick={() => setSelection({ focusedId, filter: value })}
                      aria-pressed={filter === value}>{label}</button>
            ))}
          </div>
        )}
        <ul className="ad-queue-list" role="list">
          {filtered.map((incident) => {
            const location = cameraLocation(incident);
            return (
              <li key={incident.id}>
                <button type="button" aria-pressed={selected?.id === incident.id} onClick={() => setSelection({ focusedId, filter, selectedId: incident.id })}>
                  <span className="ad-queue-item-head">
                    <strong>{incidentTitle(incident)}</strong>
                    <SeverityTag severity={incident.severity} />
                  </span>
                  <span className="ad-queue-item-detail">{location && <>{location} · </>}{REVIEW_STATUS[incident.status]}</span>
                  <RecordedTime seconds={incident.created_at} />
                </button>
              </li>
            );
          })}
        </ul>
      </section>
      {selected ? <IncidentCard key={selected.id} incident={selected} onChange={onChange} responseSettings={settings} /> :
        <p className="ad-surface ad-page-status" role="status">Incident report unavailable.</p>}
    </div>
  </>;
}
