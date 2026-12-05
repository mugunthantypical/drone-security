"""Operator-armed fixed-camera demo, independent of the mission lifecycle."""
import asyncio
import logging
import math
import time
from time import monotonic
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from .models import AuthStatus, CameraDetections, Incident, Severity
from .notify.camera_voice import CLIP_DIR
from .notify.telegram import TelegramNotifier
from .runtime import Runtime
from .vision.camera_detection import CameraDetector
from .vision.cameras import CameraManager
from .vision.doorway_badge import DoorwayBadgeVerifier

log = logging.getLogger(__name__)


@dataclass
class Encounter:
    id: UUID = field(default_factory=uuid4)
    state: str = "unverified"
    reason: str = "missing"
    deadline: float = 0
    absent_since: float | None = None
    prompt: str | None = None
    notice: str | None = None
    incident_id: str | None = None
    badge_verdict: str = "unknown"
    badge_review: asyncio.Task | None = None
    next_review_at: float = 0
    badge_error: str | None = None
    badge_source: str | None = None
    local_review_at: float = 0


class Doorway:
    def __init__(self, rt: Runtime, cameras: CameraManager, detector: CameraDetector):
        self.rt, self.cameras, self.detector = rt, cameras, detector
        self.settings = rt.settings.get("doorway", {})
        self.prompt_output = self.settings.get("prompt_output", "camera")
        badge_config = self.settings.get("printed_badge")
        self.badge_verifier = DoorwayBadgeVerifier(**badge_config) if badge_config else None
        self.telegram = (TelegramNotifier.from_env("DOORWAY_TELEGRAM_CHAT_ID")
                         if rt.settings["notify"].get("telegram") else None)
        self.camera_id: str | None = None
        self.encounter: Encounter | None = None
        self.message = ""
        self.latest: CameraDetections | None = None
        self.worker: asyncio.Task | None = None
        self.outputs: set[asyncio.Task] = set()
        self.lock = asyncio.Lock()

    def status(self, camera_id: str) -> dict:
        armed = self.camera_id == camera_id
        e = self.encounter if armed else None
        return dict(armed=armed, state=e.state if e else ("watching" if armed else "off"),
                    badge_message=e.badge_error if e else None,
                    badge_source=e.badge_source if e else None,
                    encounter_id=str(e.id) if e else None, reason=e.reason if e else None,
                    remaining_s=max(0, math.ceil(e.deadline - monotonic()))
                    if e and e.state == "unverified" else None,
                    prompt=e.prompt if e else None, prompt_output=self.prompt_output, notice=e.notice if e else None,
                    incident_id=e.incident_id if e else None, message=self.message if armed else "")

    def arm(self, camera_id: str):
        if self.camera_id == camera_id:
            return
        if self.camera_id:
            raise ValueError("Disarm the current doorway camera first.")
        self.camera_id = camera_id
        self.latest = None
        self.message = ""
        self.worker = asyncio.create_task(self._watch(camera_id))

    async def stop(self):
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
        if self.outputs:
            await asyncio.gather(*self.outputs, return_exceptions=True)
        self.worker = self.camera_id = self.encounter = None
        self.latest = None
        self.message = ""

    async def close(self):
        await self.stop()
        if self.badge_verifier:
            await self.badge_verifier.close()

    def _output(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.outputs.add(task)
        task.add_done_callback(self.outputs.discard)
        return task

    async def _watch(self, camera_id: str):
        stream = None
        last = -math.inf
        while True:
            try:
                feed = self.cameras.feeds.get(camera_id)
                if feed is None:
                    self.camera_id = self.encounter = None
                    return
                if feed.stream_id != stream:
                    self.encounter = self.latest = None
                    stream, last = feed.stream_id, -math.inf
                if feed.state != "live" or monotonic() - feed.frame_time > self.settings["absence_s"]:
                    self.encounter = self.latest = None
                    self.message = "Waiting for fresh camera frames."
                elif feed.frame_time > last:
                    sample = await self.detector.sample(feed, drill=True, activity=True)
                    if sample and sample[0].stream_id == stream:
                        result, captured, jpeg = sample
                        if monotonic() - captured <= self.settings["absence_s"] and captured > last:
                            self.message = ""
                            await self.observe(camera_id, result, captured, jpeg)
                            if self.badge_verifier and len(result.people) == 1 and self.encounter:
                                result = result.model_copy(update={"badge_verdict": self.encounter.badge_verdict})
                            self.latest = result
                            last = captured
                        else:
                            self.encounter = self.latest = None
                            self.message = "Waiting for fresh detections."
                    else:
                        self.encounter = self.latest = None
                        self.message = "Waiting for a readable frame."
            except Exception:
                log.exception("Doorway observation failed")
                self.encounter = self.latest = None
                self.message = "Doorway observation failed. Check the backend log."
            await asyncio.sleep(0.2)

    async def observe(self, camera_id: str, result: CameraDetections, captured: float, jpeg: bytes):
        drill = result.drill
        if drill is None:
            raise ValueError("Doorway drill unavailable")
        if self.badge_verifier and len(result.people) > 1:
            self.encounter = None
            self.message = "Badge review needs one person in view."
            return
        e = self.encounter
        if not result.people:
            if e and e.absent_since is None:
                e.absent_since = captured
            if e and captured - e.absent_since >= self.settings["absence_s"]:
                self.encounter = None
            return
        if e and e.absent_since is not None and captured - e.absent_since >= self.settings["absence_s"]:
            e = None
        if e is None:
            e = self.encounter = Encounter(deadline=captured + self.settings["deadline_s"])
        e.absent_since = None
        if e.state != "unverified":
            return
        if self.badge_verifier:
            await self._observe_printed_badge(camera_id, e, result, captured, jpeg)
            return
        badge = drill.badges[0] if len(result.people) == len(drill.badges) == 1 else None
        e.reason = badge.reason if badge else "ambiguous"
        # A visible staged prop takes precedence. At the deadline an outstanding check expires.
        if drill.prop_visible or captured >= e.deadline:
            reason = "marked_prop" if drill.prop_visible else "badge_timeout"
            self._incident(camera_id, e, reason, drill.zone, jpeg)
        elif badge and badge.status == AuthStatus.AUTHORIZED:
            await self._authorize(camera_id, e, f"badge {badge.marker_id}")
        elif e.prompt is None:
            e.prompt = "pending"
            self._output(self._prompt(camera_id, e))

    async def _authorize(self, camera_id, e, badge):
        e.state = "authorized"
        text = f"Routine authorized entry at {self.settings['checkpoint']} ({camera_id}), {badge}."
        e.notice = "pending" if self.telegram else "disabled"
        await self.rt.bus.publish("log", {"msg": text})
        if self.telegram:
            self._output(self._routine(e, text))

    async def _observe_printed_badge(self, camera_id, e, result, captured, jpeg):
        zone = result.drill.zone
        if not result.drill.prop_visible and e.badge_verdict != "authorized" and captured >= e.local_review_at:
            e.local_review_at = captured + .25
            if await self.badge_verifier.matches_printed_badge(jpeg, result.people[0].box):
                e.badge_verdict = "authorized"
                e.badge_error = None
                e.badge_source = "local"
        if result.drill.prop_visible:
            self._incident(camera_id, e, "marked_prop", zone, jpeg)
        elif e.badge_verdict == "authorized":
            await self._authorize(camera_id, e, "Team 38 badge")
        elif captured >= e.deadline and e.badge_verdict == "unauthorized" and not e.badge_review:
            self._incident(camera_id, e, "badge_timeout", zone, jpeg)
        else:
            e.reason = "no matching badge" if e.badge_verdict == "unauthorized" else "checking badge"
            if e.prompt is None:
                e.prompt = "pending"
                self._output(self._prompt(camera_id, e))
            if not e.badge_review and captured >= e.next_review_at:
                e.next_review_at = captured + 1.25
                e.badge_review = self._output(self._verify_badge(e, jpeg, result.people[0].box))

    async def _verify_badge(self, e, jpeg, box):
        try:
            verdict = await self.badge_verifier.verify(jpeg, box)
            if e.badge_verdict != "authorized":
                e.badge_verdict = verdict
                e.badge_error = None
                e.badge_source = "openai"
        except Exception:
            if e.badge_verdict != "authorized":
                e.badge_verdict = "unknown"
                e.badge_error = "OpenAI badge verification unavailable. Check API access."
                e.next_review_at = monotonic() + 5
        finally:
            e.badge_review = None

    async def _prompt(self, camera_id: str, e: Encounter):
        try:
            if self.prompt_output == "laptop":
                await asyncio.to_thread(play_laptop_clip, "badge")
            else:
                await self.cameras.speakers[camera_id].play("badge", e.id)
            e.prompt = "played"
        except Exception:
            log.exception("Doorway badge prompt failed on %s output", self.prompt_output)
            e.prompt = "failed"

    async def _routine(self, e: Encounter, text: str):
        try:
            sent = await self.telegram.send_message(text)
            e.notice = "sent" if sent else "failed"
        except Exception:
            e.notice = "failed"

    def _incident(self, camera_id, e, reason, zone, jpeg):
        manager = self.rt.agent.incidents
        incident_id = f"DOOR-{e.id.hex}"
        evidence = manager.evidence_dir / f"{incident_id}.jpg"
        evidence.write_bytes(jpeg)
        alarm = next((n for n in manager.notifiers if n.name == "alarm"), None)
        channels = {"alarm": alarm, "telegram": self.telegram}
        detail = ("Designated prop marker seen. Authority escalation is simulated."
                  if reason == "marked_prop" else "The badge verification deadline expired.")
        inc = Incident(id=incident_id, mission_id="fixed-camera", camera_id=camera_id, encounter_id=str(e.id),
                       created_at=time.time(), checkpoint_id=self.settings["checkpoint"], zone=zone,
                       type=reason, severity=Severity.INCIDENT, score=100, track_ids=[],
                       explanation=detail, recommended_action="Review the doorway evidence.",
                       evidence_path=evidence.name,
                       delivery={name: "pending" if channel else "disabled" for name, channel in channels.items()})
        self.rt.store.save_incident(inc)
        e.state, e.incident_id = reason, incident_id
        self._output(self._deliver(inc, channels, evidence))

    async def _deliver(self, inc, channels, evidence):
        await self.rt.bus.publish("incident", inc.model_dump(mode="json"))
        for name, notifier in channels.items():
            if notifier is None:
                continue
            try:
                if name == "alarm" and inc.type == "badge_timeout":
                    await asyncio.to_thread(play_laptop_clip, "siren")
                    sent = True
                else:
                    sent = await notifier.send(inc, evidence)
            except Exception:
                if name == "alarm":
                    log.exception("Doorway alarm failed for %s", inc.id)
                sent = False
            # Feedback can arrive while a channel is in flight.
            current = self.rt.store.incident(inc.id)
            current.delivery[name] = "sent" if sent else "failed"
            if sent:
                current.notified.append(name)
            self.rt.store.save_incident(current)
        await self.rt.bus.publish("log", {"msg": f"{inc.id} delivery complete."})


def play_laptop_clip(cue: str):
    import winsound

    winsound.PlaySound(str(CLIP_DIR / f"{cue}.wav"), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
