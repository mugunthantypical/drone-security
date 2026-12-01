// Phase 1 dashboard skeleton: status, controls, plan (adaptive priorities), incidents + feedback, live log.
// TODO(phase2): live video panel (MJPEG from /api/video.mjpg) with detection overlays.
import { useCallback, useEffect, useState } from "react";
import { api, subscribe } from "./lib/api";
import type { Adaptation, BusEvent, Incident, PlanItem, Status } from "./lib/types";
import { IncidentCard } from "./components/IncidentCard";
import { PlanTable } from "./components/PlanTable";

const STATE_COLOR: Record<string, string> = {
  EMERGENCY: "bg-red-600", ABORTED: "bg-red-800", WAIT_FOR_OPERATOR: "bg-amber-500",
  INCIDENT_RESPONSE: "bg-red-500", INCIDENT_ASSESSMENT: "bg-amber-600", COMPLETED: "bg-emerald-600",
};

export default function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [plan, setPlan] = useState<PlanItem[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [adaptations, setAdaptations] = useState<Adaptation[]>([]);
  const [log, setLog] = useState<string[]>([]);

  const refresh = useCallback(async () => {
    const [s, p, i, a] = await Promise.all([api.status(), api.plan(), api.incidents(), api.adaptations()]);
    setStatus(s); setPlan(p); setIncidents(i); setAdaptations(a);
  }, []);

  useEffect(() => {
    refresh();
    return subscribe((e: BusEvent) => {
      if (e.type === "telemetry") {
        setStatus((s) => (s ? { ...s, telemetry: e.data as Status["telemetry"] } : s));
        return;
      }
      if (e.type === "assessment") return; // high volume; feeds the video overlay later
      const line =
        e.type === "state" ? `${e.data.from} → ${e.data.to} ${e.data.reason ?? ""}` :
        e.type === "incident" ? `INCIDENT ${e.data.severity}: ${e.data.type} @ ${e.data.checkpoint_id}` :
        e.type === "adaptation" ? `ADAPT ${e.data.checkpoint_id}.${e.data.field} ${e.data.old} → ${e.data.new}` :
        e.type === "mission" ? `mission ${e.data.event}: ${e.data.outcome ?? ""}` : String(e.data.msg ?? "");
      setLog((l) => [`${new Date(e.ts * 1000).toLocaleTimeString()}  ${line}`, ...l].slice(0, 200));
      refresh();
    });
  }, [refresh]);

  const t = status?.telemetry;
  return (
    <div className="mx-auto max-w-7xl p-4 space-y-4">
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">Drone Security Agent</h1>
        <span className={`rounded px-2 py-1 text-sm ${STATE_COLOR[status?.state ?? ""] ?? "bg-slate-700"}`}>
          {status?.state ?? "…"}
        </span>
        <span className="text-sm text-slate-400">
          mode {status?.mode} · checkpoint {status?.checkpoint ?? "-"} · battery {t?.battery ?? "-"}% · height {t?.height_cm ?? "-"}cm
        </span>
        <div className="ml-auto flex gap-2">
          <button className="rounded bg-sky-600 px-3 py-2 disabled:opacity-40" disabled={status?.busy}
                  onClick={() => api.start().then(refresh)}>Start patrol</button>
          <button className="rounded bg-slate-600 px-3 py-2" onClick={() => api.returnHome()}>Return to base</button>
          {status?.estop_latched
            ? <button className="rounded bg-slate-500 px-3 py-2" onClick={() => api.estopReset().then(refresh)}>Reset E-STOP</button>
            : <button className="rounded bg-red-600 px-4 py-2 font-bold" onClick={() => api.estop().then(refresh)}>E-STOP</button>}
        </div>
      </header>

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="lg:col-span-2 space-y-4">
          <div className="aspect-video rounded border border-slate-800 bg-slate-900 grid place-items-center text-slate-500">
            Live video + detection overlay (Phase 2)
          </div>
          <PlanTable plan={plan} adaptations={adaptations} />
        </section>
        <section className="space-y-3">
          <h2 className="font-semibold">Incidents</h2>
          {incidents.length === 0 && <p className="text-sm text-slate-500">None yet.</p>}
          {incidents.filter((i) => i.status !== "escalated").map((i) => (
            <IncidentCard key={i.id} incident={i} onChange={refresh} />
          ))}
        </section>
      </div>

      <section>
        <h2 className="font-semibold mb-1">Agent log</h2>
        <pre className="h-56 overflow-auto rounded bg-black/60 p-2 text-xs leading-5">{log.join("\n")}</pre>
      </section>
    </div>
  );
}
