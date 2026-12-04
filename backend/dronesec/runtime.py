"""Wires all modules together from settings. One place to see the whole system."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .adapt.feedback import Adapter
from .agent.agent import SecurityAgent
from .auth.registry import BadgeRegistry
from .bus import EventBus
from .clock import Clock
from .config import load_mission, load_settings, load_yaml, resolve_path
from .drone import make_drone
from .incidents.manager import IncidentManager
from .mission.planner import MissionPlanner
from .models import CaptureSource, Severity
from .notify.base import AlarmNotifier, ConsoleNotifier, Notifier
from .risk.engine import RiskEngine
from .safety.guard import SafetyGuard
from .storage.db import Store
from .vision.perception import Perception, ScriptedPerception

if TYPE_CHECKING:
    from .notify.telegram import TelegramNotifier


log = logging.getLogger("dronesec")


@dataclass
class Runtime:
    settings: dict[str, Any]
    agent: SecurityAgent
    adapter: Adapter
    store: Store
    bus: EventBus

    def mission(self, name: str | None = None):
        return load_mission(name or self.settings["mission"])


def build(overrides: dict[str, Any] | None = None, *, scenario: str | None = None,
          video: str | None = None) -> Runtime:
    s = load_settings()
    for k, v in (overrides or {}).items():
        s[k] = v
    mode = s["mode"]
    clock = Clock(s["clock"]["sim_time_scale"] if mode == "sim" else 1.0)
    if overrides and "time_scale" in overrides:
        clock = Clock(overrides["time_scale"])

    db_url = s["storage"]["db_url"]
    if db_url.startswith("sqlite:///") and not db_url.startswith("sqlite:////"):
        db_url = f"sqlite:///{resolve_path(db_url.removeprefix('sqlite:///'))}"  # relative to repo root
    store = Store(db_url)
    bus = EventBus()
    drone = make_drone(mode, s, clock)

    perception: Perception
    capture_source: CaptureSource
    if mode == "sim":
        scenarios = load_yaml("scenarios.yaml")["scenarios"]
        name = scenario or s["scenario"]
        perception = ScriptedPerception(scenarios[name], clock)
        capture_source = "scripted_sim"
    else:
        from .vision.pipeline import VisionPerception
        from .vision.sources import DroneSource, VideoSource
        if mode == "replay" and not video:
            raise ValueError("replay mode needs --video <file.mp4 | 0 for webcam>")
        source = VideoSource(video) if video else DroneSource(drone)
        capture_source = "video_input" if video else "drone_camera"
        perception = VisionPerception(source, s["vision"])

    notifiers: list[Notifier] = []
    camera_notifiers: list[TelegramNotifier] = []
    n = s["notify"]
    if n.get("console"):
        notifiers.append(ConsoleNotifier())
    if n.get("alarm"):
        notifiers.append(AlarmNotifier())
    if n.get("telegram"):
        from .notify.telegram import TelegramNotifier
        camera_notifiers.extend(TelegramNotifier.camera_targets_from_env())
        tg = TelegramNotifier.from_env()
        if tg:
            notifiers.append(tg)
    summarizer = None
    if s["llm"].get("enabled"):
        from .notify.llm_summary import LlmSummarizer
        summarizer = LlmSummarizer.from_env(s["llm"]["model_env"])

    incidents = IncidentManager(store, resolve_path(s["storage"]["evidence_dir"]), notifiers,
                                Severity(n.get("min_severity", "warning")), summarizer,
                                camera_notifiers=camera_notifiers, camera_telegram_enabled=bool(n.get("telegram")),
                                patrol_capture_source=capture_source)
    agent = SecurityAgent(drone=drone, perception=perception, guard=SafetyGuard(s["safety"]),
                          risk=RiskEngine(s["risk"], BadgeRegistry(load_yaml("authorized_registry.yaml"))),
                          incidents=incidents, planner=MissionPlanner(s["adapt"], store), store=store,
                          bus=bus, clock=clock, settings=s, mode=mode)
    return Runtime(settings=s, agent=agent, adapter=Adapter(s["adapt"], store), store=store, bus=bus)
