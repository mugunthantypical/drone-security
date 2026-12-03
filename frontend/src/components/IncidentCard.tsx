import { useState } from "react";
import { api } from "../lib/api";
import type { Incident, PoliceContactReason, ResponseSettings, StaffDelivery, StaffRole } from "../lib/types";
import "./agent-decisions.css";

export const REVIEW_STATUS: Record<Incident["status"], string> = {
  open: "Awaiting review",
  acknowledged: "Acknowledged",
  confirmed: "Confirmed",
  dismissed: "False alarm",
  escalated: "Escalated",
};

export const STAFF_ROLES: StaffRole[] = ["supervisor", "security", "manager"];

const DELIVERY_LABELS: Record<StaffDelivery["status"], string> = {
  pending: "Pending",
  accepted: "Telegram accepted",
  failed: "Telegram delivery failed",
  disabled: "Disabled",
  unconfigured: "Route missing",
};

const CONTACT_REASONS: Record<PoliceContactReason, string> = {
  reported_gunfire: "Reported gunfire",
  immediate_danger: "Immediate danger",
};

export function isCameraIncident(incident: Incident) {
  return incident.type === "possible_firearm" && Boolean(incident.camera_id);
}

export function cameraLocation(incident: Incident) {
  return incident.checkpoint_id || incident.zone || incident.camera_id || "Camera location unavailable";
}

export function incidentTitle(incident: Incident) {
  if (isCameraIncident(incident)) return "Possible firearm";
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

function deliveryHistory(incident: Incident) {
  return STAFF_ROLES.map((role) => {
    const delivery = incident.staff_deliveries?.[role];
    const legacy = incident.notified.some((channel) => channel.startsWith("telegram:") &&
      channel.slice("telegram:".length).split("+").includes(role));
    return {
      role,
      status: delivery?.status ?? (legacy ? "accepted" : undefined),
      description: delivery ? DELIVERY_LABELS[delivery.status] : legacy ? "Previously notified" : "No delivery recorded",
      updatedAt: delivery?.updated_at,
    };
  });
}

function agentRule(incident: Incident) {
  return isCameraIncident(incident)
    ? "The agent raised a possible-firearm report when sampled frames repeatedly showed at least one person and a gun-shaped object together."
    : "The patrol scored the observed conditions against its configured reporting thresholds.";
}

function formatReading(value: number) {
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function downloadReport(incident: Incident) {
  const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
  const trace = incident.decision_trace;
  const report = [
    `${incidentTitle(incident)} — incident report`,
    "",
    `Incident ID: ${incident.id}`,
    `Location: ${cameraLocation(incident)}`,
    `Recorded (UTC): ${iso(incident.created_at)}`,
    `Review status: ${REVIEW_STATUS[incident.status]}`,
    ...(incident.acknowledged_at ? [`Acknowledged (UTC): ${iso(incident.acknowledged_at)}`] : []),
    ...(incident.reviewed_at ? [`Reviewed (UTC): ${iso(incident.reviewed_at)}`] : []),
    "",
    `Observation: ${incident.explanation}`,
    `Agent decision: ${agentRule(incident)}`,
    ...(trace ? [
      `Qualifying sample span: ${formatReading(trace.matched_duration_s)} s (required ${formatReading(trace.required_duration_s)} s)`,
      `People in trigger frame: ${trace.people_in_trigger_frame}`,
      `Configured appearance cutoff: ${formatReading(trace.object_threshold)}`,
    ] : []),
    `Suggested action: ${incident.recommended_action}`,
    `Evidence: ${incident.evidence_path ?? "Unavailable"}`,
    ...(isCameraIncident(incident) ? ["", "Staff delivery",
      ...deliveryHistory(incident).map(({ role, description, updatedAt }) =>
        `${role}: ${description}${updatedAt ? ` (${iso(updatedAt)})` : ""}`)] : []),
    ...(incident.gunfire_reported_at ? [`Operator reported confirmed gunfire (UTC): ${iso(incident.gunfire_reported_at)}`] : []),
    ...(incident.police_contacted_at ? [`Operator recorded police contact (UTC): ${iso(incident.police_contacted_at)}`] : []),
    ...(incident.police_contact_reason ? [`Reason: ${CONTACT_REASONS[incident.police_contact_reason]}`] : []),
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

export function IncidentCard({ incident, onChange, responseSettings }: IncidentCardProps) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [evidenceFailed, setEvidenceFailed] = useState(false);
  const [attestation, setAttestation] = useState<"gunfire" | "contact" | null>(null);
  const isCamera = isCameraIncident(incident);
  const decided = incident.status === "confirmed" || incident.status === "dismissed" || incident.status === "escalated";
  const evidenceUrl = incident.evidence_path ? `/api/evidence/${encodeURIComponent(incident.evidence_path)}` : null;
  const phoneHref = dialerHref(responseSettings?.police_phone);
  const canRecordContact = incident.status === "confirmed" || Boolean(incident.gunfire_reported_at);
  const policePending = Boolean(incident.gunfire_reported_at && !incident.police_contacted_at);
  const trace = incident.decision_trace;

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
          <p className="ad-source">{isCamera ? "Fixed camera" : "Patrol"} · {cameraLocation(incident)}</p>
          <h2 id={`${incident.id}-title`}>{incidentTitle(incident)}</h2>
        </div>
        <span className="ad-review-badge" data-status={incident.status}>{REVIEW_STATUS[incident.status]}</span>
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
          <h3>Evidence and observation</h3>
          <p>{incident.explanation}</p>
          {incident.summary && <p>{incident.summary}</p>}
          {evidenceUrl && !evidenceFailed && /\.(?:jpe?g|png)$/i.test(incident.evidence_path ?? "") && (
            <img className="ad-snapshot" src={evidenceUrl} onError={() => setEvidenceFailed(true)}
                 alt={isCamera ? "Fixed-camera incident frame" : "Patrol incident snapshot"}/>
          )}
          {!evidenceUrl && <p className="ad-muted">No evidence file was saved.</p>}
          {evidenceFailed && <p className="ad-muted">Snapshot could not be loaded.</p>}
          <div className="ad-actions">
            {evidenceUrl && <a className="ad-action" href={evidenceUrl} target="_blank" rel="noreferrer">Open evidence</a>}
            <button className="ad-action" onClick={() => downloadReport(incident)}>Download report</button>
          </div>
        </li>
        <li>
          <h3>Agent decision</h3>
          <p>{agentRule(incident)}</p>
          {trace && (
            <dl className="ad-delivery">
              <div>
                <dt>Qualifying sample span</dt>
                <dd>{formatReading(trace.matched_duration_s)} s · {formatReading(trace.required_duration_s)} s required</dd>
              </div>
              <div><dt>People in trigger frame</dt><dd>{trace.people_in_trigger_frame}</dd></div>
              <div><dt>Configured appearance cutoff</dt><dd>{formatReading(trace.object_threshold)}</dd></div>
            </dl>
          )}
          {isCamera && !trace && <p className="ad-muted">Sample timing is unavailable for this report.</p>}
        </li>
        <li>
          <h3>Operator decision</h3>
          <p>{incident.recommended_action}</p>
          {incident.acknowledged_at && <p className="ad-muted">Acknowledged <RecordedTime seconds={incident.acknowledged_at} /></p>}
          {incident.reviewed_at && <p className="ad-muted">{REVIEW_STATUS[incident.status]} <RecordedTime seconds={incident.reviewed_at} /></p>}
          {!decided && (
            <div className="ad-actions">
              {incident.status === "open" &&
                <button className="ad-action" disabled={saving} onClick={() => void save(() => api.ack(incident.id))}>Acknowledge</button>}
              <button className="ad-action ad-action-primary" disabled={saving}
                      onClick={() => void save(() => api.feedback(incident.id, "confirmed"))}>Confirm</button>
              <button className="ad-action" disabled={saving}
                      onClick={() => void save(() => api.feedback(incident.id, "dismissed"))}>False alarm</button>
            </div>
          )}
        </li>
        <li>
          <h3>Staff delivery</h3>
          {isCamera ? (
            <dl className="ad-delivery">
              {deliveryHistory(incident).map(({ role, status, description, updatedAt }) => (
                <div key={role}>
                  <dt>{role}</dt>
                  <dd data-delivery={status}>{description}{updatedAt && <RecordedTime seconds={updatedAt} />}</dd>
                </div>
              ))}
            </dl>
          ) : <p className="ad-muted">{incident.notified.includes("telegram") ? "Telegram accepted the patrol alert." : "No Telegram delivery recorded."}</p>}
        </li>
        {isCamera && (
          <li>
            <h3>Emergency escalation</h3>
            {incident.gunfire_reported_at ? (
              <p>Operator reported confirmed gunfire <RecordedTime seconds={incident.gunfire_reported_at} />.</p>
            ) : (
              <p>Record confirmed gunfire only if you have verified it. The camera finding is a possible firearm.</p>
            )}
            {incident.police_contacted_at ? (
              <p>Operator recorded police contact <RecordedTime seconds={incident.police_contacted_at} />
                {incident.police_contact_reason && <> · {CONTACT_REASONS[incident.police_contact_reason]}</>}.
              </p>
            ) : policePending ? (
              <div className="ad-police-pending" role="status">
                <strong>Police follow-up pending</strong>
                <p>{phoneHref ? "Use the dialer to contact police, then record the contact." :
                  "Use a phone to call your local police emergency number, then record the contact."}</p>
              </div>
            ) : <p className="ad-muted">No police contact recorded.</p>}
            <div className="ad-actions">
              {phoneHref && !incident.police_contacted_at &&
                <a className="ad-action ad-action-danger" href={phoneHref}>Open police dialer</a>}
              {!incident.gunfire_reported_at &&
                <button className="ad-action" disabled={saving} onClick={() => setAttestation("gunfire")}>Record confirmed gunfire</button>}
              {canRecordContact && !incident.police_contacted_at &&
                <button className="ad-action" disabled={saving} onClick={() => setAttestation("contact")}>Record police contact</button>}
            </div>
            {attestation && (
              <div className="ad-attestation">
                <p>{attestation === "gunfire" ? "Have you personally verified that gunfire occurred?" : "Have you already contacted police?"}</p>
                <div className="ad-actions">
                  <button className="ad-action ad-action-primary" disabled={saving} onClick={() => void save(() =>
                    attestation === "gunfire" ? api.reportGunfire(incident.id) : api.recordPoliceContact(incident.id)
                  )}>Yes, record this</button>
                  <button className="ad-action" disabled={saving} onClick={() => setAttestation(null)}>Cancel</button>
                </div>
              </div>
            )}
          </li>
        )}
      </ol>
    </article>
  );
}
