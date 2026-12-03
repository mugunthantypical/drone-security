import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { CameraDetections, CameraStatus } from "../lib/types";

function PersonBoxes({ detections }: { detections: CameraDetections }) {
  const { width, height, people } = detections;
  const fontSize = Math.max(14, width / 40);
  const labelWidth = fontSize * 6.7;
  const labelHeight = fontSize * 1.45;
  return (
    <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full" viewBox={`0 0 ${width} ${height}`}>
      {people.map(({ box: [left, top, right, bottom], confidence }, index) => {
        const labelX = Math.min(left, width - labelWidth);
        const labelY = Math.max(0, top - labelHeight);
        return (
          <g key={index}>
            <rect x={left} y={top} width={right - left} height={bottom - top} fill="none"
                  stroke="#34d399" strokeWidth="2" vectorEffect="non-scaling-stroke" />
            <rect x={labelX} y={labelY} width={labelWidth} height={labelHeight} rx="3" fill="#34d399" />
            <text x={labelX + fontSize * 0.32} y={labelY + fontSize * 1.05} fill="#022c22" fontSize={fontSize} fontWeight="700">
              Person {Math.round(confidence * 100)}%
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export function CameraPreview({ camera, detectPeople }: { camera: CameraStatus; detectPeople: boolean }) {
  const [detections, setDetections] = useState<CameraDetections | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setDetections(null);
    setError("");
    if (!detectPeople || !camera.stream_id) return;
    const request = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const result = await api.cameraDetections(camera.id, request.signal);
        if (request.signal.aborted) return;
        setDetections(result?.stream_id === camera.stream_id ? result : null);
        timer = setTimeout(refresh, 150);
      } catch (err) {
        if (request.signal.aborted) return;
        setDetections(null);
        setError(err instanceof Error ? err.message : "YOLO is unavailable.");
      }
    };
    void refresh();
    return () => { request.abort(); clearTimeout(timer); };
  }, [camera.id, camera.stream_id, detectPeople]);

  const current = detectPeople && detections?.stream_id === camera.stream_id ? detections : null;
  const count = current?.people.length;
  return (
    <div className="relative aspect-video w-full overflow-hidden bg-black">
      <img className="size-full object-contain" src={`/api/cameras/${camera.id}/video.mjpg?v=${camera.stream_id}`}
           alt={`Live view from ${camera.name}`} />
      {current && <PersonBoxes detections={current} />}
      {detectPeople && (
        <p className="absolute left-3 top-3 max-w-[calc(100%-1.5rem)] rounded bg-slate-950/90 px-2 py-1 text-xs font-medium text-slate-100" role="status">
          {error || (count === undefined ? "Starting YOLO…" : `YOLO · ${count} ${count === 1 ? "person" : "people"}`)}
        </p>
      )}
    </div>
  );
}
