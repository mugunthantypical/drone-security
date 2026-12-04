"""FastAPI backend: REST for control/incidents/feedback, WebSocket for live events.

Run:  python -m dronesec serve      (then open the dashboard on :5173)
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import os
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from ..config import resolve_path
from ..incidents.camera_monitor import CameraIncidentMonitor
from ..models import (CameraDecisionTrace, CameraIncidentMonitorStatus, Feedback, FeedbackVerdict, Incident,
                      PoliceContactReason, ResponseSettings, SavedCamera)
from ..runtime import Runtime, build
from ..vision.bubble_reference import BubbleReference
from ..vision.camera_appearance import CameraAppearanceCheck
from ..vision.camera_detection import CameraDetector
from ..vision.camera_drill import CameraDrill
from ..vision.cameras import CameraManager
from ..vision.prop_appearance import PropAppearance
from ..vision.scene_review import SceneReviewer
from .camera import camera_router, require_local_dashboard


class StartRequest(BaseModel):
    mission: str | None = None


class FeedbackRequest(BaseModel):
    verdict: FeedbackVerdict
    note: str = ""
    operator: str = "operator"


class GunfireReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: StrictBool


class PoliceContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contacted: StrictBool
    reason: PoliceContactReason | None = None


def _police_phone(settings: dict) -> str | None:
    number = os.environ.get("DRONESEC_POLICE_PHONE", "").strip()
    if not number:
        number = str((settings.get("response") or {}).get("police_phone")).strip()
    return number if re.fullmatch(r"\+?[0-9]{2,15}", number) else None


def create_app(rt: Runtime | None = None) -> FastAPI:
    rt = rt or build(scenario=os.environ.get("DRONESEC_SCENARIO"), video=os.environ.get("DRONESEC_VIDEO"))
    cameras = CameraManager(rt.store, **rt.settings.get("camera", {}))
    drill_settings = rt.settings.get("camera_drill")
    drill = (CameraDrill(rt.agent.risk.registry, rt.settings["vision"]["aruco_dict"], **drill_settings)
             if drill_settings else None)
    camera_detector = CameraDetector(model=rt.settings["vision"]["model"], drill=drill,
                                     **rt.settings.get("camera_detection", {}))
    appearance = None
    if cfg := rt.settings.get("camera_appearance"):
        reference = BubbleReference(resolve_path(cfg["reference_dir"])) if cfg.get("reference_dir") else None
        appearance = CameraAppearanceCheck(PropAppearance(resolve_path(cfg["model"]), cfg.get("cpu_threads", 4)),
                                           cfg["confidence"], cfg["sample_s"], reference)
    scene_review = (SceneReviewer(camera_detector, appearance, **rt.settings["scene_review"])
                    if rt.settings.get("scene_review") else None)
    monitor = None
    monitor_settings = dict(rt.settings.get("camera_incident") or {})
    monitor_enabled = bool(monitor_settings) and monitor_settings.pop("enabled", True)
    if appearance is not None and monitor_enabled:
        async def report_camera(camera: SavedCamera, jpeg: bytes, trace: CameraDecisionTrace) -> None:
            await rt.agent.incidents.report_camera_incident(camera, jpeg, trace.people_in_trigger_frame, rt.bus,
                                                            decision_trace=trace)

        monitor = CameraIncidentMonitor(cameras, appearance, camera_detector, report_camera, **monitor_settings)

    def incident_status(camera_id: str) -> CameraIncidentMonitorStatus:
        if monitor is not None:
            return monitor.status(camera_id)
        return CameraIncidentMonitorStatus(state="unavailable" if monitor_enabled else "disabled")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            await cameras.start()
            if monitor is not None:
                monitor.start()
            yield
        finally:
            if monitor is not None:
                await monitor.close()
            if scene_review:
                await scene_review.close()
            if appearance:
                await appearance.close()
            await cameras.close()

    app = FastAPI(title="Drone Security Agent", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=rt.settings["api"]["cors_origins"],
                       allow_methods=["*"], allow_headers=["*"])
    app.state.rt = rt
    app.include_router(camera_router(cameras, camera_detector, drill, appearance, scene_review,
                                     incident_status=incident_status))

    @app.get("/api/status")
    async def status():
        a = rt.agent
        return {"mode": rt.settings["mode"], "state": a.sm.state.value, "busy": a.busy,
                "mission_id": a.mission_id, "checkpoint": a.current_cp,
                "telemetry": a.telemetry.model_dump() if a.telemetry else None,
                "estop_latched": a.guard.estop, "summary": a.summary}

    @app.post("/api/missions/start")
    async def start(req: StartRequest):
        if rt.agent.busy:
            raise HTTPException(409, "mission already running")
        if rt.agent.guard.estop:
            raise HTTPException(409, "emergency stop latched: POST /api/estop/reset first")
        mission = rt.mission(req.mission)
        rt.agent.start(mission)
        return {"started": mission.name}

    @app.post("/api/missions/return")
    async def return_home():
        rt.agent.request_return()
        return {"ok": True}

    @app.post("/api/estop")
    async def estop():
        await rt.agent.emergency_stop()
        return {"ok": True}

    @app.post("/api/estop/reset")
    async def estop_reset():
        if rt.agent.busy:
            raise HTTPException(409, "mission still running")
        rt.agent.guard.reset()
        return {"ok": True}

    @app.get("/api/missions")
    async def missions():
        return rt.store.missions()

    @app.get("/api/plan")
    async def plan():
        return [{"checkpoint": p.cp.id, "name": p.cp.name, "zone": p.cp.zone, "restricted": p.cp.restricted,
                 "scan_s": p.scan_s, "priority": p.priority, "threshold_offset": p.threshold_offset,
                 "why": p.why} for p in rt.agent.planner.plan(rt.mission())]

    @app.get("/api/incidents")
    async def incidents(live_only: bool = False):
        return rt.store.incidents(live_only=live_only)

    def reviewable_incident(incident_id: str, request: Request) -> Incident:
        incident = rt.store.incident(incident_id)
        if incident is None:
            raise HTTPException(404, "unknown incident")
        if incident.camera_id is not None:
            require_local_dashboard(request)
        return incident

    def camera_response_incident(incident_id: str) -> Incident:
        incident = rt.store.incident(incident_id)
        if incident is None:
            raise HTTPException(404, "unknown incident")
        if incident.camera_id is None or incident.type != "possible_firearm":
            raise HTTPException(409, "Open a fixed-camera possible firearm incident to record this action.")
        return incident

    @app.get("/api/response/settings", dependencies=[Depends(require_local_dashboard)])
    async def response_settings() -> ResponseSettings:
        return ResponseSettings(police_phone=_police_phone(rt.settings), staff=rt.agent.incidents.camera_staff_settings())

    @app.post("/api/incidents/{incident_id}/report-gunfire", dependencies=[Depends(require_local_dashboard)])
    async def report_gunfire(incident_id: str, req: GunfireReportRequest) -> Incident:
        incident = camera_response_incident(incident_id)
        if req.confirmed is not True:
            raise HTTPException(422, "Confirm the operator-reported gunfire to record it.")
        changed = rt.store.record_gunfire(incident_id)
        incident = camera_response_incident(incident_id)
        if changed:
            await rt.bus.publish("incident_updated", incident.model_dump())
        return incident

    @app.post("/api/incidents/{incident_id}/police-contact", dependencies=[Depends(require_local_dashboard)])
    async def police_contact(incident_id: str, req: PoliceContactRequest) -> Incident:
        incident = camera_response_incident(incident_id)
        if req.contacted is not True:
            raise HTTPException(422, "Confirm that an operator actually contacted police.")
        if incident.status != "confirmed" and incident.gunfire_reported_at is None:
            raise HTTPException(409, "Confirm the incident or record operator-reported gunfire first.")
        changed = rt.store.record_police_contact(incident_id, req.reason)
        incident = camera_response_incident(incident_id)
        if changed:
            await rt.bus.publish("incident_updated", incident.model_dump())
        return incident

    @app.post("/api/incidents/{incident_id}/ack")
    async def ack(incident_id: str, request: Request):
        inc = reviewable_incident(incident_id, request)
        if inc.camera_id is None:
            rt.agent.acknowledge(incident_id)
        rt.store.acknowledge_incident(incident_id)
        await rt.bus.publish("incident_updated", rt.store.incident(incident_id).model_dump())
        return {"ok": True}

    @app.post("/api/incidents/{incident_id}/feedback")
    async def feedback(incident_id: str, req: FeedbackRequest, request: Request):
        reviewable_incident(incident_id, request)
        changes = rt.adapter.apply(Feedback(incident_id=incident_id, **req.model_dump()))
        inc = rt.store.incident(incident_id)
        if inc.camera_id is None:
            rt.agent.acknowledge(incident_id)
        await rt.bus.publish("incident_updated", inc.model_dump())
        for c in changes:
            await rt.bus.publish("adaptation", c.model_dump())
        return {"adaptations": changes}

    @app.get("/api/adaptations")
    async def adaptations():
        return rt.store.adaptations()

    @app.get("/api/evidence/{name}")
    async def evidence(name: str, request: Request):
        camera_snapshot = name.casefold().startswith("cam-")
        if camera_snapshot:
            require_local_dashboard(request)
        base = resolve_path(rt.settings["storage"]["evidence_dir"]).resolve()
        path = (base / name).resolve()
        if base not in path.parents or not path.exists():
            raise HTTPException(404)
        headers = {"Cross-Origin-Resource-Policy": "same-origin", "Cache-Control": "no-store"} if camera_snapshot else None
        return FileResponse(path, headers=headers)

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        q = rt.bus.queue()
        try:
            for e in rt.bus.history[-50:]:
                await sock.send_text(e.model_dump_json())
            while True:
                e = await q.get()
                await sock.send_text(e.model_dump_json())
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        finally:
            rt.bus.drop(q)

    return app
