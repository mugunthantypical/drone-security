import { useState } from "react";
import { api } from "../lib/api";
import type { Incident, PoliceContactReason, ResponseSettings, StaffDelivery } from "../lib/types";
import "./agent-decisions.css";

export const REVIEW_STATUS: Record<Incident["status"], string> = {
  open: "Awaiting review",
  acknowledged: "Acknowledged",
  confirmed: "Confirmed",
  dismissed: "False alarm",
  escalated: "Escalated",
};

const DELIVERY_LABELS: Record<DeliveryRecord["status"], string> = {
  pending: "Pending",
  accepted: "Telegram accepted",
  notified: "Previously notified",
  failed: "Telegram delivery failed",
  disabled: "Disabled",
  unconfigured: "Route missing",
};

const CONTACT_REASONS: Record<PoliceContactReason, string> = {
  reported_gunfire: "Reported gunfire",
  immediate_danger: "Immediate danger",
};

interface DeliveryRecord {
  recipient: string;
  status: StaffDelivery["status"] | "notified";
  updated_at?: number;
}

export function isCameraIncident(incident: Incident) {
  return incident.camera_id != null;
}

function incidentSource(incident: Incident) {
  return isCameraIncident(incident) ? "Fixed camera" : "Patrol";
}

export function cameraLocation(incident: Incident) {
  return incident.checkpoint_id || incident.zone || incident.camera_id || null;
}

export function incidentTitle(incident: Incident) {
  const title = incident.type.replaceAll("_", " ");
  return title.charAt(0).toUpperCase() + title.slice(1);
}

export function dialerHref(phone: string | null | undefined) {
  if (!phone || !/^\+?[\d ().-]+$/.test(phone)) return undefined;
  const normalized = phone.replace(/[ ().-]/g, "");
  return /^\+?\d{2,16}$/.test(normalized) ? `tel:${normalized}` : undefined;
}

export function RecordedTime({ seconds }: { seconds: number }) {
  const time = new Date(seconds * 1000);
  return <time dateTime={time.toISOString()}>{time.toLocaleString(undefined, {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit",
    second: "2-digit", timeZoneName: "short",
  })}</time>;
}

function deliveryHistory(incident: Incident): DeliveryRecord[] {
  const records: DeliveryRecord[] = Object.entries(incident.staff_deliveries ?? {})
    .map(([recipient, delivery]) => ({ recipient, ...delivery }));
  const recipients = new Set(records.map(record => record.recipient));
  for (const channel of incident.notified) {
    const legacyRecipients = channel === "telegram" ? ["Telegram"] :
      channel.startsWith("telegram:") ? channel.slice("telegram:".length).split("+") : [];
    for (const recipient of legacyRecipients) {
      if (recipient && !recipients.has(recipient)) {
        recipients.add(recipient);
        records.push({ recipient, status: "notified" });
      }
    }
  }
  return records;
}

function formatReading(value: number) {
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function traceReadings(incident: Incident) {
  const trace = incident.decision_trace;
  if (!trace) return [];
  return [
    {
      label: "Duration of matching observations",
      value: `${formatReading(trace.matched_duration_s)} s · ${formatReading(trace.required_duration_s)} s required`,
    },
    { label: "People in trigger frame", value: String(trace.people_in_trigger_frame) },
    { label: "Configured appearance cutoff", value: formatReading(trace.object_threshold) },
  ];
}

function downloadReport(incident: Incident) {
  const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
  const trace = traceReadings(incident);
  const deliveries = deliveryHistory(incident);
  const location = cameraLocation(incident);
  const report = [
    `${incidentTitle(incident)} — incident report`,
    "",
    `Incident ID: ${incident.id}`,
    `Source: ${incidentSource(incident)}`,
    ...(location ? [`Location: ${location}`] : []),
    `Recorded (UTC): ${iso(incident.created_at)}`,
    `Review status: ${REVIEW_STATUS[incident.status]}`,
    ...(!isCameraIncident(incident) ? [`Risk: ${incident.score.toFixed(0)}/100`] : []),
    ...(incident.acknowledged_at != null ? [`Acknowledged (UTC): ${iso(incident.acknowledged_at)}`] : []),
    ...(incident.reviewed_at != null ? [`Reviewed (UTC): ${iso(incident.reviewed_at)}`] : []),
    ...(incident.explanation ? ["", `Observation: ${incident.explanation}`] : []),
    ...(incident.summary ? [`Summary: ${incident.summary}`] : []),
    ...(incident.evidence_path ? [`Evidence: ${incident.evidence_path}`] : []),
    ...(trace.length > 0 ? ["", "Recorded decision trace", ...trace.map(({ label, value }) => `${label}: ${value}`)] : []),
    ...(deliveries.length > 0 ? ["", "Recorded delivery", ...deliveries.map(({ recipient, status, updated_at }) =>
      `${recipient}: ${DELIVERY_LABELS[status]}${updated_at != null ? ` (${iso(updated_at)})` : ""}`)] : []),
    ...(incident.gunfire_reported_at != null ? [`Operator reported gunfire (UTC): ${iso(incident.gunfire_reported_at)}`] : []),
    ...(incident.police_contacted_at != null ? [
      `Operator recorded police contact (UTC): ${iso(incident.police_contacted_at)}`,
      ...(incident.police_contact_reason ? [`Contact reason: ${CONTACT_REASONS[incident.police_contact_reason]}`] : []),
    ] : []),
  ].join("\n");
  const url = URL.createObjectURL(new Blob([report], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `incident-${incident.id}.txt`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface IncidentCardProps {
  incident: Incident;
  onChange: () => void;
  responseSettings?: ResponseSettings | null;
}

export function SeverityTag({ severity }: { severity: Incident["severity"] }) {
  return <span className="ad-severity" data-severity={severity}>{severity}</span>;
}

export function IncidentCard({ incident, onChange, responseSettings }: IncidentCardProps) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [failedEvidenceUrl, setFailedEvidenceUrl] = useState<string | null>(null);
  const [attestation, setAttestation] = useState<"gunfire" | "contact" | null>(null);
  const isCamera = isCameraIncident(incident);
  const location = cameraLocation(incident);
  const decided = incident.status === "confirmed" || incident.status === "dismissed" || incident.status === "escalated";
  const evidenceUrl = incident.evidence_path ? `/api/evidence/${encodeURIComponent(incident.evidence_path)}` : null;
  const evidenceFailed = evidenceUrl != null && evidenceUrl === failedEvidenceUrl;
  const trace = traceReadings(incident);
  const deliveries = deliveryHistory(incident);

  const supportsEmergencyActions = isCamera && incident.type === "possible_firearm";
  const gunfireRecorded = incident.gunfire_reported_at != null;
  const contactRecorded = incident.police_contacted_at != null;
  const phoneHref = supportsEmergencyActions && !contactRecorded ? dialerHref(responseSettings?.police_phone) : undefined;
  const canReportGunfire = supportsEmergencyActions && !gunfireRecorded;
  const canRecordContact = supportsEmergencyActions && !contactRecorded && (incident.status === "confirmed" || gunfireRecorded);
  const activeAttestation = (attestation === "gunfire" && canReportGunfire) || (attestation === "contact" && canRecordContact);

  async function save(action: () => Promise<unknown>) {
    setSaving(true);
    setError("");
    let saved = false;
    try {
      await action();
      saved = true;
      setAttestation(null);
      await onChange();
    } catch (err) {
      setError(saved ? "Saved. The report could not refresh." :
        err instanceof Error ? err.message : "Could not save this update.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <article className="ad-surface ad-report" id={incident.id} tabIndex={-1}
             aria-labelledby={`${incident.id}-title`}>
      <header className="ad-report-head">
        <div>
          <p className="ad-source">{incidentSource(incident)}{location && <> · {location}</>}</p>
          <h2 id={`${incident.id}-title`}>{incidentTitle(incident)}</h2>
        </div>
        <div className="ad-report-badges">
          <SeverityTag severity={incident.severity} />
          <span className="ad-review-badge" data-status={incident.status}>{REVIEW_STATUS[incident.status]}</span>
        </div>
      </header>
      <div className="ad-report-meta">
        <RecordedTime seconds={incident.created_at} />
        <code>{incident.id}</code>
        {!isCamera && <span>Risk {incident.score.toFixed(0)}/100</span>}
      </div>

      {error && <p role="alert" className="ad-error">{error}</p>}
      {saving && <p role="status" className="ad-muted">Saving report update…</p>}
      <ol className="ad-timeline" role="list">
        <li>
          <h3>Incident record</h3>
          {incident.explanation && <p>{incident.explanation}</p>}
          {incident.summary && <p>{incident.summary}</p>}
          {evidenceUrl && !evidenceFailed && /\.(?:jpe?g|png)$/i.test(incident.evidence_path ?? "") && (
            <img className="ad-snapshot" src={evidenceUrl} onError={() => setFailedEvidenceUrl(evidenceUrl)}
                 alt={isCamera ? "Fixed-camera incident frame" : "Patrol incident snapshot"} />
          )}
          {evidenceFailed && <p className="ad-muted" role="status">Snapshot could not be loaded.</p>}
          <div className="ad-actions">
            {evidenceUrl && <a className="ad-action" href={evidenceUrl} target="_blank" rel="noreferrer">Open evidence</a>}
            <button type="button" className="ad-action" onClick={() => downloadReport(incident)}>Download report</button>
          </div>
        </li>
        {trace.length > 0 && (
          <li>
            <h3>Recorded decision trace</h3>
            <dl className="ad-delivery">
              {trace.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
            </dl>
          </li>
        )}
        {(!decided || incident.acknowledged_at != null || incident.reviewed_at != null) && (
          <li>
            <h3>Operator review</h3>
            {incident.acknowledged_at != null && <p className="ad-muted">Acknowledged <RecordedTime seconds={incident.acknowledged_at} /></p>}
            {incident.reviewed_at != null && <p className="ad-muted">{REVIEW_STATUS[incident.status]} <RecordedTime seconds={incident.reviewed_at} /></p>}
            {!decided && (
              <div className="ad-actions">
                {incident.status === "open" &&
                  <button type="button" className="ad-action" disabled={saving} onClick={() => void save(() => api.ack(incident.id))}>Acknowledge</button>}
                <button type="button" className="ad-action ad-action-primary" disabled={saving}
                        onClick={() => void save(() => api.feedback(incident.id, "confirmed"))}>Confirm</button>
                <button type="button" className="ad-action" disabled={saving}
                        onClick={() => void save(() => api.feedback(incident.id, "dismissed"))}>False alarm</button>
              </div>
            )}
          </li>
        )}
        {deliveries.length > 0 && (
          <li>
            <h3>Recorded delivery</h3>
            <dl className="ad-delivery">
              {deliveries.map(({ recipient, status, updated_at }) => (
                <div key={recipient}>
                  <dt>{recipient}</dt>
                  <dd data-delivery={status}>{DELIVERY_LABELS[status]}{updated_at != null && <RecordedTime seconds={updated_at} />}</dd>
                </div>
              ))}
            </dl>
          </li>
        )}
        {(gunfireRecorded || contactRecorded || phoneHref || canReportGunfire || canRecordContact) && (
          <li>
            <h3>{gunfireRecorded || contactRecorded ? "Emergency records" : "Emergency actions"}</h3>
            {incident.gunfire_reported_at != null && (
              <p>Operator reported gunfire <RecordedTime seconds={incident.gunfire_reported_at} />.</p>
            )}
            {incident.police_contacted_at != null && (
              <p>Operator recorded police contact <RecordedTime seconds={incident.police_contacted_at} />
                {incident.police_contact_reason && <> · {CONTACT_REASONS[incident.police_contact_reason]}</>}.
              </p>
            )}
            {(phoneHref || canReportGunfire || canRecordContact) && (
              <div className="ad-actions">
                {phoneHref && <a className="ad-action ad-action-danger" href={phoneHref}>Open police dialer</a>}
                {canReportGunfire &&
                  <button type="button" className="ad-action" disabled={saving} onClick={() => setAttestation("gunfire")}>Record gunfire</button>}
                {canRecordContact &&
                  <button type="button" className="ad-action" disabled={saving} onClick={() => setAttestation("contact")}>Record police contact</button>}
              </div>
            )}
            {activeAttestation && (
              <div className="ad-attestation">
                <p>{attestation === "gunfire" ? "Have you personally verified that gunfire occurred?" : "Have you already contacted police?"}</p>
                <div className="ad-actions">
                  <button type="button" className="ad-action ad-action-primary" disabled={saving} onClick={() => void save(() =>
                    attestation === "gunfire" ? api.reportGunfire(incident.id) : api.recordPoliceContact(incident.id)
                  )}>Yes, record this</button>
                  <button type="button" className="ad-action" disabled={saving} onClick={() => setAttestation(null)}>Cancel</button>
                </div>
              </div>
            )}
          </li>
        )}
      </ol>
    </article>
  );
}
