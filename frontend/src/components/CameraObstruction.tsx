import { useEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import type { CameraDetections } from "../lib/types";

type Point = { x: number; y: number };
type Zone = { left: number; top: number; right: number; bottom: number };
type Box = CameraDetections["people"][number]["box"];
type Verdict = NonNullable<CameraDetections["badge_verdict"]>;
type Reading = { verdict: Verdict; lastSeen: boolean };
type Track = { box: Box; inside: boolean; entered: boolean; seenAt: number; verdict: Verdict };

const lastSeenMs = 6000;

function savedZone(key: string): Zone | null {
  try {
    const area = JSON.parse(localStorage.getItem(key) ?? "null");
    if (area && [area.left, area.top, area.right, area.bottom].every(
      (value) => typeof value === "number" && value >= 0 && value <= 1,
    ) && area.left < area.right && area.top < area.bottom) return area;
  } catch { /* The zone can still be set for this tab. */ }
  return null;
}

function insideZone(detections: CameraDetections, box: Box, zone: Zone) {
  const [left, top, right, bottom] = box;
  const x = (left + right) / 2 / detections.width;
  const y = (top + bottom) / 2 / detections.height;
  return x >= zone.left && x <= zone.right && y >= zone.top && y <= zone.bottom;
}

function overlaps(a: Box, b: Box) {
  return Math.max(a[0], b[0]) < Math.min(a[2], b[2]) && Math.max(a[1], b[1]) < Math.min(a[3], b[3]);
}

export function useCameraObstruction(cameraId: string, detections: CameraDetections | null) {
  const key = `dronesec.obstruction.${cameraId}`;
  const [zone, setZone] = useState(() => savedZone(key));
  const [editing, setEditing] = useState(false);
  const [corner, setCorner] = useState<Point | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const track = useRef<Track | null>(null);

  useEffect(() => {
    track.current = null;
    setReading(null);
  }, [zone, editing]);

  useEffect(() => {
    if (!zone || editing || !detections || detections.people.length > 1) {
      track.current = null;
      setReading(null);
      return;
    }
    const now = performance.now();
    const previous = track.current;
    const person = detections.people[0];
    if (person) {
      const continuing = previous && now - previous.seenAt <= 1000 && overlaps(previous.box, person.box);
      const inside = insideZone(detections, person.box, zone);
      const entered = inside && !!continuing && (!previous.inside || previous.entered);
      const verdict = detections.badge_verdict ?? "unknown";
      track.current = { box: person.box, inside, entered, seenAt: now, verdict };
      setReading(entered ? { verdict, lastSeen: false } : null);
      return;
    }
    const remaining = previous ? previous.seenAt + lastSeenMs - now : 0;
    if (previous?.entered && remaining > 0) {
      setReading({ verdict: previous.verdict, lastSeen: true });
      const timeout = window.setTimeout(() => setReading(null), remaining);
      return () => window.clearTimeout(timeout);
    }
    track.current = null;
    setReading(null);
  }, [detections, editing, zone]);

  function save(value: Zone | null) {
    setZone(value);
    setCorner(null);
    setEditing(false);
    try {
      if (value) localStorage.setItem(key, JSON.stringify(value));
      else localStorage.removeItem(key);
    } catch { /* The zone remains available for this tab. */ }
  }

  function select(point: Point) {
    if (!corner) {
      setCorner(point);
      return;
    }
    const next = {
      left: Math.min(corner.x, point.x), top: Math.min(corner.y, point.y),
      right: Math.max(corner.x, point.x), bottom: Math.max(corner.y, point.y),
    };
    if (next.right - next.left >= 0.025 && next.bottom - next.top >= 0.025) save(next);
    else setCorner(point);
  }

  function toggleEditing() {
    setCorner(null);
    setEditing(!editing);
  }

  return { zone, editing, corner, reading, select, toggleEditing, clear: () => save(null) };
}

export function CameraObstruction({ obstruction, width, height }: {
  obstruction: ReturnType<typeof useCameraObstruction>; width: number; height: number;
}) {
  const { zone, editing, corner, reading, select } = obstruction;
  if (!editing && (!zone || !reading)) return null;
  const color = reading?.verdict === "unauthorized" ? "#f87171"
    : reading?.verdict === "authorized" ? "#34d399" : "#fbbf24";
  const person = reading?.verdict === "unauthorized" ? "Unauthorized person"
    : reading?.verdict === "authorized" ? "Authorized person" : "Unverified person";
  const label = editing ? "Obstructed view"
    : reading?.lastSeen ? `${person} last seen at obstruction` : `${person} entered obstructed area`;

  function onClick(event: MouseEvent<SVGSVGElement>) {
    const matrix = event.currentTarget.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    if (point.x >= 0 && point.x <= width && point.y >= 0 && point.y <= height) {
      select({ x: point.x / width, y: point.y / height });
    }
  }

  const font = width / 52;
  return <>
    <svg aria-hidden="true" viewBox={`0 0 ${width} ${height}`} onClick={editing ? onClick : undefined}
         className={`absolute inset-0 size-full ${editing ? "z-10 cursor-crosshair" : "pointer-events-none"}`}>
      {zone && <g>
        <rect x={zone.left * width} y={zone.top * height}
              width={(zone.right - zone.left) * width} height={(zone.bottom - zone.top) * height}
              fill={color} fillOpacity={reading ? .16 : .05} stroke={color}
              strokeWidth="2" strokeDasharray="7 5" vectorEffect="non-scaling-stroke" />
        <text x={Math.min(zone.left * width + font / 3, width - label.length * font * .61)}
              y={Math.max(font, zone.top * height - font / 3)} fill={color} stroke="#0f172a" strokeWidth={font / 5}
              paintOrder="stroke" fontSize={font} fontWeight="700">{label}</text>
      </g>}
      {corner && <circle cx={corner.x * width} cy={corner.y * height} r={font / 3} fill="#fbbf24" />}
    </svg>
    {reading && <span role="status" className="sr-only">{label}</span>}
    {editing && <p role="status" className="pointer-events-none absolute inset-x-0 bottom-3 z-10 mx-auto w-fit rounded bg-slate-950 px-3 py-1 text-xs text-amber-200">
      {corner ? "Select the opposite corner of the obstructed area." : "Select one corner of the obstructed area."}
    </p>}
  </>;
}
