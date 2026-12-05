"""FastAPI backend: REST for control/incidents/feedback, WebSocket for live events.

Run:  python -m dronesec serve      (then open the dashboard on :5173)
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..config import resolve_path
from ..doorway import Doorway
from ..models import Feedback, FeedbackVerdict
from ..runtime import Runtime, build
from ..vision.bubble_reference import BubbleReference
from ..vision.camera_appearance import CameraAppearanceCheck
from ..vision.camera_detection import CameraDetector
from ..vision.camera_drill import CameraDrill
from ..vision.cameras import CameraManager
from ..vision.prop_appearance import PropAppearance
from ..vision.scene_review import SceneReviewer
from .camera import camera_router


class StartRequest(BaseModel):
    mission: str | None = None


class FeedbackRequest(BaseModel):
    verdict: FeedbackVerdict
    note: str = ""
    operator: str = "operator"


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
    doorway = Doorway(rt, cameras, camera_detector)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            await cameras.start()
            yield
        finally:
            await doorway.close()
            if scene_review:
                await scene_review.close()
            if appearance:
                await appearance.close()
            await cameras.close()

    app = FastAPI(title="Drone Security Agent", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=rt.settings["api"]["cors_origins"],
                       allow_methods=["*"], allow_headers=["*"])
    app.state.rt = rt
    app.include_router(camera_router(cameras, camera_detector, drill, appearance, scene_review, doorway))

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
    async def incidents():
        return rt.store.incidents()

    @app.post("/api/incidents/{incident_id}/ack")
    async def ack(incident_id: str):
        rt.agent.acknowledge(incident_id)
        inc = rt.store.incident(incident_id)
        if inc and inc.status == "open":
            inc.status = "acknowledged"
            rt.store.save_incident(inc)
        return {"ok": True}

    @app.post("/api/incidents/{incident_id}/feedback")
    async def feedback(incident_id: str, req: FeedbackRequest):
        inc = rt.store.incident(incident_id)

        def scan_seconds():
            return next((p.scan_s for p in rt.agent.planner.plan(rt.mission())
                         if p.cp.id == inc.checkpoint_id), None)

        before = scan_seconds() if inc and inc.camera_id else None
        try:
            changes = rt.adapter.apply(Feedback(incident_id=incident_id, **req.model_dump()))
        except KeyError:
            raise HTTPException(404, "unknown incident")
        if inc and inc.camera_id:
            if before is not None and inc.status not in ("confirmed", "dismissed"):
                decided = rt.store.incident(incident_id)
                decided.scan_before_s, decided.scan_after_s = before, scan_seconds()
                rt.store.save_incident(decided)
        else:
            rt.agent.acknowledge(incident_id)
        for c in changes:
            await rt.bus.publish("adaptation", c.model_dump())
        return {"adaptations": changes}

    @app.get("/api/adaptations")
    async def adaptations():
        return rt.store.adaptations()

    @app.get("/api/evidence/{name}")
    async def evidence(name: str):
        base = rt.agent.incidents.evidence_dir.resolve()
        path = (base / name).resolve()
        if base not in path.parents or not path.exists():
            raise HTTPException(404)
        return FileResponse(path)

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
