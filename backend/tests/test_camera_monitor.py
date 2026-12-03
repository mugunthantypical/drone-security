import asyncio
import time

import httpx
import pytest

from dronesec.api.app import create_app
from dronesec.incidents.camera_monitor import CameraIncidentMonitor
from dronesec.incidents.manager import CameraIncidentNotSaved
from dronesec.models import CameraDetections, PersonDetection, SavedCamera
from dronesec.vision.camera import CameraFeed
from dronesec.vision.camera_appearance import AppearanceReading, CameraAppearanceCheck
from dronesec.vision.camera_detection import CameraDetector
from dronesec.vision.cameras import CameraManager


@pytest.fixture
def camera_monitor(make_rt, monkeypatch):
    rt = make_rt()
    cameras = CameraManager(rt.store)
    appearance = CameraAppearanceCheck(None, 0.5, 0)  # Inference is stubbed below.
    detector = CameraDetector(**rt.settings["camera_detection"])
    clock = [0.0]

    def check(jpeg):
        if jpeg == b"unavailable":
            raise RuntimeError("test inference failure")
        return (0.9 if jpeg in {b"match", b"retry match", b"object only", b"known prop"} else 0.0, jpeg == b"known prop")

    def predict(history, jpeg, frame_time, drill):
        people = [PersonDetection(box=(0, 0, 10, 10), confidence=0.9)] if jpeg in {b"match", b"retry match"} else []
        if jpeg == b"retry match":
            people.append(PersonDetection(box=(10, 10, 20, 20), confidence=0.9))
        return CameraDetections(stream_id=history.stream_id, width=20, height=20, people=people)

    monkeypatch.setattr(appearance, "_check_jpeg", check)
    monkeypatch.setattr(detector, "_predict", predict)

    def setup(report):
        timings = dict(rt.settings["camera_incident"])
        timings.pop("enabled")
        timings["shutdown_grace_s"] = 0.03
        return CameraIncidentMonitor(cameras, appearance, detector, report, **timings,
                                     monotonic=lambda: clock[0]), clock

    return setup


def add_feed(monitor, camera_id):
    camera = SavedCamera(id=camera_id, name=camera_id, ip="192.0.2.1", username="test")
    feed = CameraFeed()
    feed.state, feed.stream_id = "live", "first stream"
    monitor.cameras._saved[camera_id] = camera
    monitor.cameras.feeds[camera_id] = feed
    return feed


def set_frame(clock, feed, sampled_at, jpeg):
    clock[0] = feed.frame_time = sampled_at
    feed.jpeg = jpeg


def test_alert_requires_distinct_fresh_matching_samples(camera_monitor):
    async def run():
        reported = []

        async def report(camera, jpeg, trace):
            reported.append((camera.id, jpeg, trace))

        monitor, clock = camera_monitor(report)
        feed = add_feed(monitor, "lobby")

        try:
            set_frame(clock, feed, 10, b"match")
            await monitor.poll()
            clock[0] = 11.3
            await monitor.poll()
            assert reported == []  # The frame has not changed.

            monitor.appearance.confidence = 0.73
            set_frame(clock, feed, 11.5, b"match")
            await monitor.poll()
            (camera_id, jpeg, trace), = reported
            assert (camera_id, jpeg) == ("lobby", b"match")
            assert trace.model_dump() == {
                "matched_duration_s": 1.5,
                "required_duration_s": monitor.confirm_s,
                "people_in_trigger_frame": 1,
                "object_threshold": 0.73,
            }

            set_frame(clock, feed, 12.0, b"match")
            await monitor.poll()
            assert len(reported) == 1
        finally:
            await monitor.close()

    asyncio.run(run())


def test_mismatched_clear_and_unavailable_samples_break_confirmation(camera_monitor):
    async def run():
        reports = []

        async def report(camera, jpeg, trace):
            reports.append(camera)

        monitor, clock = camera_monitor(report)
        feed = add_feed(monitor, "lobby")
        try:
            for stamp, reading in [
                (10, b"match"),
                (10.7, b"object only"),
                (11.5, b"match"),
                (12, b"known prop"),
                (12.6, b"known prop"),
                (13.2, b"match"),
                (13.9, b"unavailable"),
                (14.6, b"match"),
            ]:
                set_frame(clock, feed, stamp, reading)
                await monitor.poll()
            assert reports == []

            set_frame(clock, feed, 15.9, b"match")
            await monitor.poll()
            assert len(reports) == 1
        finally:
            await monitor.close()

    asyncio.run(run())


def test_rearm_needs_observed_clear_interval_across_fresh_frames(camera_monitor):
    async def run():
        reports = []

        async def report(camera, jpeg, trace):
            reports.append(camera)

        monitor, clock = camera_monitor(report)
        feed = add_feed(monitor, "lobby")

        async def sample(stamp, jpeg=b"match"):
            set_frame(clock, feed, stamp, jpeg)
            await monitor.poll()

        try:
            await sample(10)
            await sample(11.3)
            await sample(12, b"clear")
            feed.state, feed.stream_id = "offline", None
            await monitor.poll()
            feed.state, feed.stream_id = "live", "reconnected"
            await sample(30)
            await sample(31.3)
            assert len(reports) == 1  # Disconnect never clears an alert.

            await sample(32, b"clear")
            await sample(36, b"clear")  # Missing observations interrupt the clear interval.
            await sample(37)
            await sample(38.3)
            assert len(reports) == 1

            await sample(39, b"clear")
            await sample(40.5, b"clear")
            await sample(42, b"clear")
            await sample(43)
            await sample(44.3)
            assert len(reports) == 2
        finally:
            await monitor.close()

    asyncio.run(run())


def test_camera_monitor_uses_the_appearance_frame_after_feed_advances(camera_monitor, monkeypatch):
    async def run():
        reported = []

        async def report(camera, jpeg, trace):
            reported.append((jpeg, trace.people_in_trigger_frame))

        monitor, clock = camera_monitor(report)
        feed = add_feed(monitor, "lobby")
        original_reading = monitor.appearance.reading

        async def reading_then_update(feed):
            reading = await original_reading(feed)
            feed.frame_time += 0.05
            feed.jpeg = b"object only"
            await monitor.detector.detect(feed)  # Prime the dashboard's newer sample.
            return reading

        monkeypatch.setattr(monitor.appearance, "reading", reading_then_update)

        try:
            set_frame(clock, feed, 10, b"match")
            await monitor.poll()
            set_frame(clock, feed, 11.3, b"match")
            await monitor.poll()
            assert reported == [(b"match", 1)]
            assert (await monitor.detector.detect(feed)).people == []
        finally:
            await monitor.close()

    asyncio.run(run())


def test_slow_report_does_not_block_other_cameras_and_is_cancelled_on_close(camera_monitor):
    async def run():
        first_started = asyncio.Event()
        second_delivered = asyncio.Event()
        first_stopped = asyncio.Event()

        async def report(camera, jpeg, trace):
            if camera.id == "lobby":
                first_started.set()
                try:
                    await asyncio.Future()
                finally:
                    first_stopped.set()
            else:
                second_delivered.set()

        monitor, clock = camera_monitor(report)
        lobby = add_feed(monitor, "lobby")
        doorway = add_feed(monitor, "doorway")
        try:
            set_frame(clock, lobby, 10, b"match")
            await monitor.poll()
            set_frame(clock, lobby, 11.3, b"match")
            await monitor.poll()
            assert first_started.is_set()

            set_frame(clock, doorway, 12, b"match")
            await monitor.poll()
            set_frame(clock, doorway, 13.3, b"match")
            await monitor.poll()
            assert second_delivered.is_set()
        finally:
            await monitor.close()

        assert first_stopped.is_set()

    asyncio.run(run())


@pytest.mark.parametrize(("failure", "attempts"), [(CameraIncidentNotSaved, 2), (RuntimeError, 1)])
def test_monitor_retries_only_one_failed_local_save(camera_monitor, failure, attempts):
    async def run():
        reports = []

        async def report(camera, jpeg, trace):
            reports.append((camera.id, jpeg, trace))
            raise failure("test report failure")

        monitor, clock = camera_monitor(report)
        feed = add_feed(monitor, "lobby")
        try:
            for stamp in [10, 11.3, 12, 12.5, 13]:
                if stamp >= 12:
                    monitor.appearance.confidence = 0.70
                set_frame(clock, feed, stamp, b"match" if stamp < 12 else b"retry match")
                await monitor.poll()
            assert len(reports) == attempts
            assert reports == [reports[0]] * attempts
            camera_id, jpeg, trace = reports[0]
            assert (camera_id, jpeg) == ("lobby", b"match")
            assert trace.people_in_trigger_frame == 1
            assert trace.matched_duration_s == pytest.approx(1.3)
            assert trace.object_threshold == 0.50
        finally:
            await monitor.close()

    asyncio.run(run())


def test_api_lifespan_samples_camera_without_browser(make_rt, monkeypatch):
    async def run():
        rt = make_rt()
        rt.settings["camera_incident"].update(sample_s=0.01, confirm_s=0.02)
        saved = asyncio.Event()
        camera = SavedCamera(id="lobby", name="Lobby", ip="192.0.2.1", username="test")

        async def start(cameras):
            feed = CameraFeed()
            feed.state, feed.stream_id = "live", "test stream"
            cameras._saved[camera.id] = camera
            cameras.feeds[camera.id] = feed

        async def reading(appearance, feed):
            return AppearanceReading(time.monotonic(), feed.stream_id, b"evidence", 0.9, False)

        async def detect(detector, feed, *, frame):
            person = PersonDetection(box=(0, 0, 10, 10), confidence=0.9)
            return CameraDetections(stream_id=frame.stream_id, width=20, height=20, people=[person])

        async def report(reported_camera, jpeg, people, bus, *, decision_trace):
            assert (reported_camera, jpeg, people, bus) == (camera, b"evidence", 1, rt.bus)
            assert decision_trace.people_in_trigger_frame == people
            assert decision_trace.matched_duration_s >= decision_trace.required_duration_s == 0.02
            saved.set()

        monkeypatch.setattr(CameraManager, "start", start)
        monkeypatch.setattr(CameraAppearanceCheck, "reading", reading)
        monkeypatch.setattr(CameraDetector, "detect", detect)
        monkeypatch.setattr(rt.agent.incidents, "report_camera_incident", report)

        app = create_app(rt)
        async with app.router.lifespan_context(app):
            await asyncio.wait_for(saved.wait(), timeout=1)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost") as client:
                response = await client.get("/api/cameras")
            assert response.status_code == 200
            status = response.json()[0]["incident_monitor"]
            assert status["state"] == "monitoring"
            assert 0 <= status["age_s"] <= rt.settings["camera_incident"]["max_gap_s"]

    asyncio.run(run())


@pytest.mark.parametrize(("enabled", "expected"), [(False, "disabled"), (True, "unavailable")])
def test_camera_monitor_status_with_no_background_loop(make_rt, monkeypatch, enabled, expected):
    async def run():
        rt = make_rt()
        rt.settings["camera_incident"]["enabled"] = enabled
        if enabled:
            rt.settings.pop("camera_appearance")
        camera = SavedCamera(id="lobby", name="Lobby", ip="192.0.2.1", username="test")

        async def start(cameras):
            cameras._saved[camera.id] = camera
            cameras.feeds[camera.id] = CameraFeed()

        def unexpected_start(monitor):
            pytest.fail("unavailable camera monitor started")

        monkeypatch.setattr(CameraManager, "start", start)
        monkeypatch.setattr(CameraIncidentMonitor, "start", unexpected_start)
        app = create_app(rt)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost") as client:
                response = await client.get("/api/cameras")
            assert response.status_code == 200
            assert response.json()[0]["incident_monitor"] == {"state": expected, "age_s": None}

    asyncio.run(run())


def test_monitor_status_tracks_fresh_evaluation_stall_and_stream_change(camera_monitor, monkeypatch):
    async def run():
        async def report(*_args):
            pytest.fail("status checks must not report incidents")

        monitor, clock = camera_monitor(report)
        feed = add_feed(monitor, "lobby")
        stop = asyncio.Event()
        monkeypatch.setattr(monitor, "_run", stop.wait)

        assert monitor.status("lobby").state == "unavailable"
        monitor.start()
        try:
            assert monitor.status("lobby").state == "waiting"
            clock[0] = monitor.max_gap_s + 0.5
            assert monitor.status("lobby").model_dump() == {"state": "unavailable", "age_s": None}

            set_frame(clock, feed, 10, b"clear")
            await monitor.poll()
            clock[0] = 10.25
            assert monitor.status("lobby").model_dump() == {"state": "monitoring", "age_s": 0.25}

            set_frame(clock, feed, 10.5, b"unavailable")
            await monitor.poll()
            assert monitor.status("lobby").model_dump() == {"state": "unavailable", "age_s": 0.5}

            set_frame(clock, feed, 11, b"clear")
            await monitor.poll()
            assert monitor.status("lobby").model_dump() == {"state": "monitoring", "age_s": 0.0}
            clock[0] = 14
            assert monitor.status("lobby").model_dump() == {"state": "unavailable", "age_s": 3.0}

            feed.stream_id = "replacement stream"
            set_frame(clock, feed, 14, b"")
            await monitor.poll()
            assert monitor.status("lobby").model_dump() == {"state": "waiting", "age_s": None}
            feed.state = "offline"
            assert monitor.status("lobby").model_dump() == {"state": "waiting", "age_s": None}
        finally:
            await monitor.close()

    asyncio.run(run())
