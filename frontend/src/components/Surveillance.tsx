import { useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";
import type { Incident } from "../lib/types";
import { CameraPanel } from "./CameraPanel";
import { useCameraInventory } from "../lib/cameras";
import type { CameraEditorState } from "./CameraPanel";
import "./surveillance.css";

export function Surveillance({ incidents, available, headingRef, alert }: {
  incidents: Incident[];
  available: boolean | null;
  headingRef: RefObject<HTMLHeadingElement>;
  alert?: ReactNode;
}) {
  const inventory = useCameraInventory();
  const [editor, setEditor] = useState<CameraEditorState>(null);
  const [busy, setBusy] = useState(false);
  const returnFocus = useRef<HTMLElement | null>(null);

  function openEditor(target: Exclude<CameraEditorState, null>, opener: HTMLElement) {
    returnFocus.current = opener;
    setEditor(target);
  }

  function closeEditor() {
    setEditor(null);
    requestAnimationFrame(() => returnFocus.current?.focus());
  }

  return <>
    <div className="page-header watch-title">
      <div>
        <h1 ref={headingRef} tabIndex={-1}>Surveillance</h1>
        <p>Camera feeds and incident monitoring.</p>
      </div>
      <button type="button" className="watch-control watch-primary" disabled={busy || !inventory.reachable}
              onClick={(event) => openEditor("new", event.currentTarget)}>
        <span className="watch-add-icon" aria-hidden="true">+</span> Add camera
      </button>
    </div>
    <CameraPanel inventory={inventory} editor={editor} openEditor={openEditor} closeEditor={closeEditor}
                 busy={busy} setBusy={setBusy} incidents={incidents} incidentsAvailable={available} alert={alert} />
  </>;
}
