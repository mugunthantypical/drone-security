import threading
import time
from types import SimpleNamespace

from dronesec.vision.camera_detection import CameraDetector
from scripts.ky_ufo_people import PeoplePreview


def test_decoded_people_prediction_reuses_tapo_model_and_filters_person_class():
    detector = CameraDetector(confidence=0.45)
    args = []
    boxes = SimpleNamespace(xyxy=SimpleNamespace(tolist=lambda: [[1, 2, 3, 4]]),
                            conf=SimpleNamespace(tolist=lambda: [0.9]))

    def predict(frame, **kwargs):
        args.append((frame, kwargs))
        return [SimpleNamespace(boxes=boxes)]

    detector._yolo = SimpleNamespace(predict=predict)
    frame = object()
    result = detector.predict_people(frame)
    assert result[0].box == (1, 2, 3, 4)
    assert result[0].confidence == 0.9
    assert args == [(frame, {"classes": [0], "imgsz": 512, "conf": 0.45, "device": "cpu", "verbose": False})]


def wait_for_sample(preview, expected):
    end = time.monotonic() + 2
    while time.monotonic() < end:
        current = preview.read()
        if current[0] == expected:
            return current
        time.sleep(0.005)
    raise AssertionError(f"Expected preview {expected!r}. Last read {preview.read()!r}")


def test_busy_detector_skips_old_frames_and_discards_previous_camera_session():
    called = []
    started = threading.Event()
    release = threading.Event()

    def sample(frame):
        called.append(frame)
        if frame == b"old camera":
            started.set()
            assert release.wait(2)
        return frame, 1

    preview = PeoplePreview(lambda: sample, sample_s=0, stale_s=2)
    try:
        preview.submit(b"disabled")
        assert not called and preview.read() == (None, "")
        preview.enable(True)
        preview.submit(b"old camera")
        assert started.wait(2)
        preview.reset()
        preview.submit(b"superseded new frame")
        preview.submit(b"newest frame")
        assert preview.read()[0] is None
        release.set()
        assert wait_for_sample(preview, b"newest frame")[1].endswith("1 person")
        assert called == [b"old camera", b"newest frame"]
        preview.enable(False)
        assert preview.read() == (None, "")
    finally:
        release.set()
        preview.close()


def test_detector_failure_stays_local_and_disabling_clears_its_status():
    def unavailable():
        raise ImportError("missing optional package")

    preview = PeoplePreview(unavailable, sample_s=0, stale_s=1)
    try:
        preview.enable(True)
        preview.submit(b"frame")
        end = time.monotonic() + 2
        while time.monotonic() < end and "unavailable" not in preview.read()[1]:
            time.sleep(0.005)
        assert preview.read() == (None, "YOLO unavailable. missing optional package")
        preview.enable(False)
        assert preview.read() == (None, "")
    finally:
        preview.close()
