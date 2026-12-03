import type { Adaptation, PlanItem } from "../lib/types";

/** Shows the next configured patrol so feedback adjustments remain visible. */
export function PlanTable({ plan, adaptations }: { plan: PlanItem[]; adaptations: Adaptation[] }) {
  return (
    <section className="drone-panel drone-plan rounded-lg border border-slate-800 p-4" aria-labelledby="drone-plan-title">
      <header className="drone-section-heading">
        <h2 id="drone-plan-title" className="font-semibold">Next patrol plan</h2>
        {plan.length > 0 && (
          <span className="drone-pill">{plan.length} {plan.length === 1 ? "checkpoint" : "checkpoints"}</span>
        )}
      </header>
      {plan.length === 0 ? (
        <p className="drone-plan-subtitle text-sm text-slate-400">The backend has not returned a route yet.</p>
      ) : (
        <div className="drone-plan-scroll" tabIndex={0} role="region" aria-label="Patrol checkpoint table">
          <table className="w-full text-sm">
            <thead className="text-left text-slate-400">
              <tr>
                <th scope="col">Checkpoint</th><th scope="col">Zone</th><th scope="col">Priority</th>
                <th scope="col">Scan duration</th><th scope="col">Threshold adjustment</th>
              </tr>
            </thead>
            <tbody>
              {plan.map((p) => (
                <tr key={p.checkpoint} title={p.why}>
                  <td><span className="drone-plan-id">{p.checkpoint}</span> {p.name}</td>
                  <td>{p.zone.replaceAll("_", " ")}{p.restricted && " · Restricted"}</td>
                  <td>{p.priority.toFixed(2)}</td>
                  <td>{p.scan_s} s</td>
                  <td>{p.threshold_offset ? (p.threshold_offset > 0 ? `+${p.threshold_offset}` : p.threshold_offset) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {adaptations.length > 0 && (
        <details>
          <summary>Recent patrol adjustments</summary>
          <ul>
            {adaptations.slice(0, 5).map((change, index) => (
              <li key={`${change.ts}-${change.checkpoint_id}-${change.field}-${index}`}>
                {change.checkpoint_id} {change.field.replaceAll("_", " ")} changed from {change.old} to {change.new}.
                {" "}{change.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
