import { api } from "../lib/api";
import type { Incident } from "../lib/types";

const SEV: Record<string, string> = { incident: "border-red-500", warning: "border-amber-500" };

export function IncidentCard({ incident: i, onChange }: { incident: Incident; onChange: () => void }) {
  const decided = i.status === "confirmed" || i.status === "dismissed";
  return (
    <div id={i.id} className={`rounded border-l-4 ${SEV[i.severity] ?? "border-slate-500"} bg-slate-900 p-3 text-sm space-y-1`}>
      <div className="flex justify-between">
        <b>{i.type.replaceAll("_", " ")}</b>
        <span className="text-slate-400">{i.checkpoint_id}{!i.camera_id && ` · ${i.score.toFixed(0)}/100`}</span>
      </div>
      {i.summary && <p>{i.summary}</p>}
      <p className="text-slate-400">{i.explanation}</p>
      {i.camera_id && <>
        <p>Camera {i.camera_id} · {new Date(i.created_at * 1000).toLocaleTimeString()}</p>
        <p>{Object.entries(i.delivery ?? {}).map(([channel, result]) => `${channel} ${result}`).join(" · ")}</p>
        {i.scan_before_s != null && <p>{i.checkpoint_id} scan after feedback · {i.scan_before_s}s → {i.scan_after_s}s</p>}
      </>}
      {i.evidence_path?.endsWith(".jpg") && (
        <img className="rounded" src={`/api/evidence/${i.evidence_path}`} alt="evidence snapshot" />
      )}
      <div className="flex items-center gap-2 pt-1">
        <span className="text-xs uppercase text-slate-500">{i.status}</span>
        {!decided && (
          <>
            {i.status === "open" && (
              <button className="ml-auto rounded bg-slate-700 px-2 py-1" onClick={() => api.ack(i.id).then(onChange)}>Ack</button>
            )}
            <button className={`${i.status === "open" ? "" : "ml-auto "}rounded bg-red-700 px-2 py-1`}
                    onClick={() => api.feedback(i.id, "confirmed").then(onChange)}>Confirm</button>
            <button className="rounded bg-slate-600 px-2 py-1"
                    onClick={() => api.feedback(i.id, "dismissed").then(onChange)}>False alarm</button>
          </>
        )}
      </div>
    </div>
  );
}
