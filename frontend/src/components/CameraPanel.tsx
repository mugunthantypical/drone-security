import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../lib/api";
import type { CameraStatus } from "../lib/types";

const inputStyle = "w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100";

export function CameraPanel() {
  const [camera, setCamera] = useState<CameraStatus>({ state: "disconnected", message: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const status = await api.camera();
        if (active) setCamera(status);
      } catch {
        if (active) setCamera({ state: "error", message: "Camera service is unavailable." });
      } finally {
        if (active) timer = setTimeout(refresh, 1000);
      }
    };
    void refresh();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  const update = async (request: () => Promise<CameraStatus>) => {
    setBusy(true);
    setError("");
    try {
      setCamera(await request());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Camera request failed.");
    } finally {
      setBusy(false);
    }
  };

  const connect = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const ip = String(fields.get("ip")).trim();
    const username = String(fields.get("username"));
    const password = String(fields.get("password"));
    (form.elements.namedItem("password") as HTMLInputElement).value = "";
    void update(() => api.connectCamera({ ip, username, password }));
  };

  const connected = camera.state === "live" || camera.state === "connecting";
  return (
    <section className="rounded border border-slate-800 bg-slate-900">
      <header className="flex items-center gap-3 px-4 py-3">
        <h2 className="font-semibold">Tapo camera</h2>
        <span className={`text-sm ${camera.state === "live" ? "text-emerald-400" : "text-slate-400"}`} role="status">
          {camera.state === "live" ? "Live" : camera.state === "connecting" ? "Connecting…" : "Offline"}
        </span>
        {connected && (
          <button className="ml-auto rounded bg-slate-700 px-3 py-1 text-sm disabled:opacity-40" disabled={busy}
                  onClick={() => void update(api.disconnectCamera)}>Disconnect</button>
        )}
      </header>
      {camera.state === "live" && (
        <img className="aspect-video w-full bg-black object-contain" src="/api/camera/video.mjpg" alt="Live Tapo camera feed" />
      )}
      {!connected && (
        <form className="space-y-3 border-t border-slate-800 p-4" onSubmit={connect}>
          <p className="text-sm text-slate-400">Use the IP shown in Tapo under Device Info and the login from Advanced Settings → Camera Account.</p>
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="space-y-1 text-sm">Camera IP<input className={inputStyle} name="ip" placeholder="192.168.1.50" autoComplete="off" required /></label>
            <label className="space-y-1 text-sm">Camera username<input className={inputStyle} name="username" autoComplete="off" maxLength={32} required /></label>
            <label className="space-y-1 text-sm">Camera password<input className={inputStyle} name="password" type="password" autoComplete="off" maxLength={32} required /></label>
          </div>
          <button className="rounded bg-sky-600 px-3 py-2 text-sm disabled:opacity-40" disabled={busy}>Connect camera</button>
        </form>
      )}
      {(error || camera.message) && <p className="px-4 pb-4 text-sm text-amber-400" role="alert">{error || camera.message}</p>}
    </section>
  );
}
