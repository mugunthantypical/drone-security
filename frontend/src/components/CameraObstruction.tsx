import { useEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import type { CameraDetections } from "../lib/types";

type Point = { x: number; y: number };
type Zone = { left: number; top: number; right: number; bottom: number };
type Verdict = NonNullable<CameraDetections["badge_verdict"]>;
type Reading = { verdict: Verdict; lastSeen: boolean };
type Track = { box: Zone; touching: boolean; entered: boolean; seenAt: number; verdict: Verdict };

const lastSeenMs = 6000;
const continuityMs = 1800;

function savedZone(key: string): Zone | null {
  try {
    const area = JSON.parse(localStorage.getItem(key) ?? "null");
    if (area && [area.left, area.top, area.right, area.bottom].every(
      (value) => typeof value === "number" && value >= 0 && value <= 1,
    ) && area.left < area.right && area.top < area.bottom) return area;
  } catch { /* The zone can still be set for this tab. */ }
  return null;
}

function horizontalOverlap(a: Zone, b: Zone) {
  return Math.min(a.right, b.right) - Math.max(a.left, b.left);
}

function verticalOverlap(a: Zone, b: Zone) {
  return Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
}

function touchingZone(box: Zone, zone: Zone) {
  // An occluded person's visible box can shrink back toward the edge of the screen.
  const width = Math.min(box.right - box.left, zone.right - zone.left);
  const height = Math.min(box.bottom - box.top, zone.bottom - zone.top);
  return horizontalOverlap(box, zone) >= width * .18 && verticalOverlap(box, zone) >= height * .12;
}

function partlyHidden(box: Zone, previous: Track, zone: Zone) {
  const height = box.bottom - box.top;
  return previous.entered && horizontalOverlap(box, zone) > 0
    && verticalOverlap(box, zone) >= -.75 * height
    && (height <= .7 * (previous.box.bottom - previous.box.top) || !previous.touching);
}

function matchTracks(boxes: Zone[], previous: Track[], now: number) {
  const pairs = previous.flatMap(track => now - track.seenAt > continuityMs ? [] : boxes.flatMap(box => {
    const width = Math.min(box.right - box.left, track.box.right - track.box.left);
    if (verticalOverlap(box, track.box) <= 0 || horizontalOverlap(box, track.box) < -.3 * width) return [];
    const dx = (box.left + box.right - track.box.left - track.box.right) / 2;
    const dy = (box.top + box.bottom - track.box.top - track.box.bottom) / 2;
    return [{ box, track, shift: Math.hypot(dx, dy * .35) }];
  })).sort((a, b) => a.shift - b.shift);
  const matched = new Map<Zone, Track>();
  const used = new Set<Track>();
  for (const { box, track } of pairs) {
    if (!matched.has(box) && !used.has(track)) {
      matched.set(box, track);
      used.add(track);
    }
  }
  return { matched, used };
}

export function useCameraObstruction(cameraId: string, detections: CameraDetections | null) {
  const key = `dronesec.obstruction.${cameraId}`;
  const [zone, setZone] = useState(() => savedZone(key));
  const [editing, setEditing] = useState(false);
  const [corner, setCorner] = useState<Point | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const tracks = useRef<Track[]>([]);

  useEffect(() => {
    tracks.current = [];
    setReading(null);
  }, [zone, editing]);

  useEffect(() => {
    if (!zone || editing) {
      tracks.current = [];
      setReading(null);
      return;
    }
    const now = performance.now();
    const boxes = detections?.people.map(({ box: [left, top, right, bottom] }) => ({
      left: left / detections.width, top: top / detections.height,
      right: right / detections.width, bottom: bottom / detections.height,
    })) ?? [];
    const observedVerdict = boxes.length === 1 ? detections?.badge_verdict : null;
    const { matched, used } = matchTracks(boxes, tracks.current, now);
    const visible = boxes.map(box => {
      const previous = matched.get(box);
      const touching = touchingZone(box, zone);
      const entered = !!previous &&
        ((touching && (!previous.touching || previous.entered)) || partlyHidden(box, previous, zone));
      const verdict = observedVerdict && observedVerdict !== "unknown" ? observedVerdict
        : previous?.verdict ?? "unknown";
      return { box, touching, entered, seenAt: now, verdict };
    });
    const missing = tracks.current.filter(track => !used.has(track) &&
      now - track.seenAt < (track.entered ? lastSeenMs : continuityMs));
    tracks.current = [...visible, ...missing];
    const priority = { unauthorized: 2, unknown: 1, authorized: 0 };
    const alert = tracks.current.filter(track => track.entered)
      .sort((a, b) => priority[b.verdict] - priority[a.verdict] || b.seenAt - a.seenAt)[0];
    const lastSeen = !!alert && !visible.includes(alert);
    setReading(alert ? { verdict: alert.verdict, lastSeen } : null);
    if (lastSeen) {
      const timeout = window.setTimeout(() => setReading(null), alert.seenAt + lastSeenMs - now);
      return () => window.clearTimeout(timeout);
    }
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
    : reading?.lastSeen ? `${person} last seen at obstruction` : `${person} at obstruction`;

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
