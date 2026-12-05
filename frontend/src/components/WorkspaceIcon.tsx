import type { ReactNode } from "react";

const paths = {
  hidePanel: <><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m7-11-3 3 3 3"/></>,
  showPanel: <><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m4-11 3 3-3 3"/></>,
  expand: <path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5"/>,
  collapse: <path d="M4 9h5V4m11 5h-5V4M9 20v-5H4m11 5v-5h5"/>,
  queue: <><path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4" cy="6" r=".8"/><circle cx="4" cy="12" r=".8"/><circle cx="4" cy="18" r=".8"/></>,
  camera: <><rect x="2.5" y="6.5" width="13" height="11" rx="2"/><path d="m15.5 10 5.5-3v10l-5.5-3"/></>,
  decisions: <><rect x="8" y="3" width="8" height="5" rx="1.4"/><rect x="2" y="16" width="7" height="5" rx="1.3"/><rect x="15" y="16" width="7" height="5" rx="1.3"/><path d="M12 8v4M5.5 16v-4h13v4"/></>,
  drone: <><path d="m8 8 8 8m0-8-8 8"/><rect x="9" y="9" width="6" height="6" rx="2"/><circle cx="5" cy="5" r="3.2"/><circle cx="19" cy="5" r="3.2"/><circle cx="5" cy="19" r="3.2"/><circle cx="19" cy="19" r="3.2"/></>,
  activity: <><path d="M2 12h4l3-7 5 14 3-7h5"/></>,
  layers: <><path d="m12 3 9 5-9 5-9-5zM3 12l9 5 9-5m-18 4 9 5 9-5"/></>,
  arrow: <><path d="M6 12h12m-5-5 5 5-5 5"/></>,
  clock: <><circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/></>,
  alert: <><path d="m10.5 4-8 14a1.5 1.5 0 0 0 1.3 2.2h16.4a1.5 1.5 0 0 0 1.3-2.2l-8-14a1.7 1.7 0 0 0-3 0Z"/><path d="M12 9v4m0 3v.2"/></>,
  focus: <><path d="M4 9V5a1 1 0 0 1 1-1h4m6 0h4a1 1 0 0 1 1 1v4m0 6v4a1 1 0 0 1-1 1h-4m-6 0H5a1 1 0 0 1-1-1v-4"/><circle cx="12" cy="12" r="3.5"/></>,
} satisfies Record<string, ReactNode>;

export function WorkspaceIcon({ name, size = 19 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
              stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}
