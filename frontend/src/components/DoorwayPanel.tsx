import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { DoorwayStatus } from "../lib/types";

export function DoorwayPanel({ id }: { id: string }) {
  const [status, setStatus] = useState<DoorwayStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const result = await api.doorway(id);
        if (active) setStatus(result);
      } catch {
        if (active) setStatus(null);
      } finally {
        if (active) timer = setTimeout(refresh, 500);
      }
    }
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [id]);

  async function toggle() {
    setBusy(true);
    setError("");
    try {
      setStatus(await api.doorway(id, status?.armed ? "DELETE" : "PUT"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Doorway request failed.");
    } finally {
      setBusy(false);
    }
  }
  return <section className="space-y-2 border-t border-slate-800 p-4 text-sm">
    <div className="flex items-center justify-between">
      <h3 className="font-semibold">Server-room doorway</h3>
      <button className="rounded bg-sky-700 px-3 py-1 disabled:opacity-50" disabled={!status || busy}
              onClick={() => void toggle()}>{status?.armed ? "Disarm doorway" : "Arm doorway"}</button>
    </div>
    {!status && <p>Waiting for doorway service…</p>}
    {status && !status.armed && <p className="text-slate-400">Arming checks the Team 38 badge locally and sends unclear views to OpenAI for review.</p>}
    {status?.armed && <>
      <p role="status">{status.message || status.state.replaceAll("_", " ")}
        {status.remaining_s !== null && ` · ${status.reason?.replaceAll("_", " ")} · ${status.remaining_s}s to show a valid badge`}</p>
      {status.prompt && <p>Badge request · {status.prompt} · {status.prompt_output === "laptop" ? "Laptop speaker" : "Camera speaker"}
        {status.prompt === "failed" && (status.prompt_output === "laptop"
          ? " · Check the Windows audio output." : " · Check the speaker link in Camera settings.")}</p>}
      {status.notice && <p>Routine Telegram notice · {status.notice}</p>}
      {status.badge_message && <p role="status">{status.badge_message}</p>}
      {status.incident_id && <a className="text-sky-300 underline" href={`#${status.incident_id}`}>View doorway incident</a>}
    </>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
