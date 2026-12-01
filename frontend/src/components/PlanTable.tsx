import type { Adaptation, PlanItem } from "../lib/types";

/** Shows the *next* mission plan, so the effect of feedback is visible immediately. */
export function PlanTable({ plan, adaptations }: { plan: PlanItem[]; adaptations: Adaptation[] }) {
  return (
    <div className="rounded border border-slate-800 p-3">
      <h2 className="font-semibold mb-2">Next patrol plan (adaptive)</h2>
      <table className="w-full text-sm">
        <thead className="text-left text-slate-400">
          <tr><th>Checkpoint</th><th>Zone</th><th>Priority</th><th>Scan</th><th>Threshold</th></tr>
        </thead>
        <tbody>
          {plan.map((p) => (
            <tr key={p.checkpoint} className="border-t border-slate-800" title={p.why}>
              <td>{p.checkpoint} {p.name}</td>
              <td>{p.zone}{p.restricted ? " 🔒" : ""}</td>
              <td>{p.priority.toFixed(2)}</td>
              <td>{p.scan_s}s</td>
              <td>{p.threshold_offset ? `+${p.threshold_offset}` : "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {adaptations.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs text-slate-400">
          {adaptations.slice(0, 5).map((a, k) => (
            <li key={k}>• {a.checkpoint_id}.{a.field}: {a.old} → {a.new}. {a.reason}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
