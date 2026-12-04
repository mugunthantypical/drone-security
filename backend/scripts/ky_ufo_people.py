"""Optional, sampled people detection for the KY UFO camera preview."""
from pathlib import Path
import threading
import time


class PeoplePreview:
    """One worker consumes the latest frame and never waits on the video producer."""

    def __init__(self, build_sampler, *, sample_s, stale_s):
        self._build_sampler = build_sampler
        self._sample_s = sample_s
        self._stale_s = stale_s
        self._condition = threading.Condition()
        self._enabled = False
        self._closed = False
        self._generation = 0
        self._pending = None
        self._result = None
        self._error = None
        self._worker = None

    def _invalidate(self):
        self._generation += 1
        self._pending = self._result = None

    def enable(self, enabled):
        with self._condition:
            self._enabled = enabled
            self._error = None
            self._invalidate()
            if enabled and self._worker is None and not self._closed:
                self._worker = threading.Thread(target=self._run, name="ky-ufo-yolo", daemon=True)
                self._worker.start()
            self._condition.notify()

    def reset(self):
        """Drop any results or work queued for the camera session that just ended."""
        with self._condition:
            self._invalidate()
            self._condition.notify()

    def submit(self, frame):
        with self._condition:
            if self._enabled and not self._closed and not self._error:
                self._pending = (time.monotonic(), frame)
                self._condition.notify()

    def read(self):
        with self._condition:
            if not self._enabled or self._closed:
                return None, ""
            if self._error:
                return None, self._error
            if self._result is not None:
                captured, sample, count = self._result
                if time.monotonic() - captured <= self._stale_s:
                    return sample, f"YOLO sample · {count} {'person' if count == 1 else 'people'}"
            return None, "Waiting for YOLO sample…"

    def close(self):
        with self._condition:
            self._closed = True
            self._invalidate()
            self._condition.notify()

    def _run(self):
        sampler = None
        next_sample = 0.0
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or self._pending is not None)
                if self._closed:
                    return
                delay = next_sample - time.monotonic()
                if delay > 0:
                    self._condition.wait(delay)
                    continue
                captured, frame = self._pending
                self._pending = None
                generation = self._generation
                next_sample = time.monotonic() + self._sample_s

            try:
                if sampler is None:
                    sampler = self._build_sampler()
                sample, count = sampler(frame)
            except Exception as exc:
                # Optional inference failures leave the raw camera and operator controls running.
                with self._condition:
                    if generation == self._generation:
                        message = str(exc).partition("\n")[0] or type(exc).__name__
                        self._error = f"YOLO unavailable. {message}"
                        self._pending = self._result = None
                continue

            with self._condition:
                if generation == self._generation:
                    self._result = (captured, sample, count)


def build_people_preview():
    from dronesec.config import load_yaml

    settings = load_yaml("settings.yaml")
    config = settings.get("ky_ufo_yolo", {})
    return PeoplePreview(lambda: _build_sampler(settings), sample_s=config.get("sample_s", 0.5),
                         stale_s=config.get("stale_s", 1.5))


def _build_sampler(settings):
    import cv2
    import torch
    from dronesec.config import REPO_ROOT
    from dronesec.vision.camera_detection import CameraDetector

    configured = Path(settings.get("vision", {}).get("model", "yolo11n.pt"))
    candidates = (configured, REPO_ROOT / "backend" / configured, REPO_ROOT / configured)
    model = next((path.resolve() for path in candidates if path.is_file()), None)
    if model is None:
        raise FileNotFoundError(f"Install {configured.name} locally before enabling YOLO.")

    torch.set_num_threads(settings.get("ky_ufo_yolo", {}).get("cpu_threads", 1))
    detector = CameraDetector(model=str(model), **settings.get("camera_detection", {}))

    def sample(frame):
        people = detector.predict_people(frame)
        marked = frame.copy()
        height, width = frame.shape[:2]
        for person in people:
            x1, y1, x2, y2 = map(round, person.box)
            cv2.rectangle(marked, (x1, y1), (x2, y2), (80, 220, 90), 2)
        scale = min(320 / width, 240 / height, 1)
        if scale < 1:
            marked = cv2.resize(marked, (max(1, round(width * scale)), max(1, round(height * scale))),
                                interpolation=cv2.INTER_AREA)
        ok, ppm = cv2.imencode(".ppm", marked)
        if not ok:
            raise RuntimeError("Could not render the detection sample.")
        return ppm.tobytes(), len(people)

    return sample
