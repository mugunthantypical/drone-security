import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../lib/api";
import type { CameraAppearance, CameraVoiceStatus, VoiceCue } from "../lib/types";

const button = "rounded bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700 disabled:opacity-50";
type Output = "camera" | "laptop";

function waitForToy(id: string, stream: string, seconds: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted();
    const source = new EventSource(`/api/cameras/${id}/appearance/events`);
    const timer = window.setTimeout(() => finish(new Error("Time expired without a bubble-gun match.")), seconds * 1000);
    const stopped = () => finish(new DOMException("Stopped", "AbortError"));
    function finish(error?: Error) {
      source.close();
      clearTimeout(timer);
      signal.removeEventListener("abort", stopped);
      if (error) reject(error); else resolve();
    }
    signal.addEventListener("abort", stopped, { once: true });
    source.onmessage = (event) => {
      try {
        const reading: CameraAppearance = JSON.parse(event.data);
        if (reading.stream_id !== stream) finish(new Error("The camera reconnected. Start a new voice test."));
        else if (reading.bubble_gun === true) finish();
      } catch { finish(new Error("The camera returned an unreadable appearance result.")); }
    };
    source.onerror = () => finish(new Error("The local bubble-gun check is unavailable."));
    source.addEventListener("unavailable", source.onerror);
  });
}

function playOnLaptop(audio: HTMLAudioElement, cue: VoiceCue, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted();
    const stopped = () => { audio.pause(); finish(new DOMException("Stopped", "AbortError")); };
    function finish(error?: Error) {
      audio.onended = audio.onerror = null;
      signal.removeEventListener("abort", stopped);
      if (error) reject(error); else resolve();
    }
    signal.addEventListener("abort", stopped, { once: true });
    audio.onended = () => finish();
    audio.onerror = () => finish(new Error("The saved voice clip could not play on this laptop."));
    audio.src = `/api/cameras/voice/clips/${cue}`;
    void audio.play().catch(() => finish(new Error("The browser could not play audio. Check this tab’s sound permission.")));
  });
}

export function CameraVoice({ id, stream }: { id: string; stream: string | null }) {
  const [config, setConfig] = useState<CameraVoiceStatus | null>(null);
  const [choice, setChoice] = useState<Output | null>(null);
  const [busy, setBusy] = useState(false);
  const [linking, setLinking] = useState(false);
  const [edit, setEdit] = useState(false);
  const [message, setMessage] = useState("");
  const run = useRef<AbortController | null>(null);
  const output = choice ?? (config?.linked ? "camera" : "laptop");

  useEffect(() => {
    const load = new AbortController();
    void api.cameraSpeaker(id, load.signal).then(setConfig).catch(() => {
      if (!load.signal.aborted) setMessage("Could not load the camera speaker settings.");
    });
    return () => { load.abort(); run.current?.abort(); };
  }, [id, stream]);

  async function link(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    event.currentTarget.reset();
    setLinking(true);
    setMessage("Checking the camera talk channel…");
    try {
      await api.linkSpeaker(id, password);
      setConfig((value) => value && { ...value, linked: true });
      setEdit(false);
      setMessage("Camera speaker connected.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Could not connect the camera speaker.");
    } finally { setLinking(false); }
  }

  async function start(cue: VoiceCue) {
    if (!config || run.current) return;
    const controller = new AbortController();
    const { signal } = controller;
    const session = crypto.randomUUID();
    run.current = controller;
    setBusy(true);
    const audio = new Audio();
    const destination = output === "camera" ? "camera speaker" : "laptop";
    const stopCamera = () => { void api.stopVoice(id, session).catch(() => {}); };
    if (output === "camera") signal.addEventListener("abort", stopCamera, { once: true });
    const play = (line: VoiceCue) => output === "camera"
      ? api.playVoice(id, line, session, signal) : playOnLaptop(audio, line, signal);
    try {
      if (cue === "entry") {
        if (!stream) {
          setMessage(`Playing the entry warning on the ${destination}.`);
          await play("entry");
          if (!signal.aborted) setMessage(`Entry warning played on the ${destination}.`);
          return;
        }
        setMessage(`Playing the entry warning on the ${destination}. Show the blue bubble gun.`);
        // Watch immediately so a brief appearance during the entry line is remembered.
        await Promise.all([waitForToy(id, stream, config.window_s, signal), play("entry").then(() => {
          if (!signal.aborted) setMessage(`Waiting for the blue bubble gun · ${config.window_s}s test window.`);
        })]);
      }
      signal.throwIfAborted();
      setMessage(`Playing the exercise response on the ${destination}.`);
      await play("bubble_gun");
      if (!signal.aborted) setMessage(`Voice test complete on the ${destination}.`);
    } catch (err) {
      if (!signal.aborted) {
        setMessage(err instanceof Error ? err.message : "Voice test unavailable.");
        controller.abort();
      }
    } finally {
      signal.removeEventListener("abort", stopCamera);
      run.current = null;
      setBusy(false);
    }
  }

  return <div className="space-y-2 border-t border-slate-800 px-4 py-3" role="group" aria-label="Voice test">
    <div className="flex flex-wrap items-center gap-2">
      <span className="mr-1 text-sm font-medium">Voice test</span>
      <select aria-label="Voice output" disabled={busy || linking} value={output}
        className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
        onChange={(event) => { setChoice(event.target.value as Output); setMessage(""); setEdit(false); }}>
        <option value="laptop">Laptop speaker</option>
        <option value="camera">Camera speaker</option>
      </select>
      {busy ? <button className={button} onClick={() => { run.current?.abort(); setMessage("Voice test stopped."); }}>Stop test</button> :
        <>
          <button className={button} disabled={!config || linking || (output === "camera" && !config.linked)}
            onClick={() => void start("entry")}>{stream ? "Start voice test" : "Play entry line"}</button>
          <button className={button} disabled={!config || linking || (output === "camera" && !config.linked)}
            onClick={() => void start("bubble_gun")}>Play bubble-gun line</button>
        </>}
      {output === "camera" && config?.linked && !busy && !linking &&
        <button className="text-xs text-sky-300" onClick={() => setEdit(!edit)}>Speaker login</button>}
    </div>
    {output === "camera" && config && (!config.linked || edit) && <form onSubmit={link} className="flex flex-wrap items-end gap-2">
      <label className="grid gap-1 text-xs text-slate-300">TP-Link ID password
        <input name="password" type="password" autoComplete="off" required maxLength={256} disabled={linking}
          className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5"/>
      </label>
      <button className={button} disabled={linking}>Connect speaker</button>
      <p className="w-full text-xs text-slate-400">Use your Tapo app sign-in password. A successful connection saves it in this laptop’s credential manager.</p>
    </form>}
    <p className="text-xs text-slate-400">{stream
      ? "The AI voice plays an entry warning, then one exercise response when the blue bubble gun appears."
      : "Preview either AI voice line here. The live toy trigger becomes available when the camera reconnects."}</p>
    {message && <p className="text-xs text-sky-200" role="status">{message}</p>}
  </div>;
}
