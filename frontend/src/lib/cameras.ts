import { useEffect, useState } from "react";
import { api } from "./api";
import type { CameraStatus } from "./types";

export function cameraConnection(camera: CameraStatus) {
  if (camera.state === "live") return "Live";
  if (camera.state === "connecting") return "Connecting";
  return "Offline";
}

export function cameraReference(camera: CameraStatus) {
  return camera.id.slice(0, 8).toUpperCase();
}

export function useCameraInventory() {
  const [cameras, setCameras] = useState<CameraStatus[]>([]);
  const [reachable, setReachable] = useState<boolean | null>(null);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const current = await api.cameras();
        if (active) {
          setCameras(current);
          setReachable(true);
          setCheckedAt(new Date());
        }
      } catch {
        if (active) setReachable(false);
      } finally {
        if (active) timer = setTimeout(refresh, 1000);
      }
    };
    void refresh();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  return { cameras, setCameras, reachable, checkedAt };
}
