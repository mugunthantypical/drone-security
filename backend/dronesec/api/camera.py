"""Loopback API for configuring and viewing a Tapo camera."""
import asyncio
import logging
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from ..storage.camera_secrets import CameraSecretsUnavailable
from ..doorway import Doorway
from ..models import CameraAppearance, CameraDetections, CameraMove, CameraPosition, CameraSceneReview, CameraVoiceStatus, VoiceCue
from ..notify.camera_voice import CLIP_DIR, SpeakerBusy, SpeakerUnavailable
from ..vision.camera_appearance import CameraAppearanceCheck
from ..vision.camera_detection import CameraDetector
from ..vision.camera_drill import CameraDrill, MarkerRole
from ..vision.camera_discovery import discover_cameras
from ..vision.cameras import CameraManager, CameraSettings
from ..vision.scene_review import SceneReviewer
from ..vision.tapo_ptz import PanTiltBusy, PanTiltUnavailable, TapoPanTilt


log = logging.getLogger(__name__)


def require_local_dashboard(request: Request) -> None:
    host = request.headers.get("host", "").lower()
    origin = request.headers.get("origin")
    site = request.headers.get("sec-fetch-site")
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or not re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?", host)
            or (origin is not None and origin != f"{request.url.scheme}://{host}")
            or site not in (None, "same-origin", "none")):
        raise HTTPException(403, "Open the dashboard on localhost to access the camera.")


def camera_router(manager: CameraManager, detector: CameraDetector, camera_drill: CameraDrill | None,
                  appearance: CameraAppearanceCheck | None, scene_review: SceneReviewer | None,
                  doorway: Doorway) -> APIRouter:
    router = APIRouter(prefix="/api/cameras", dependencies=[Depends(require_local_dashboard)])

    @router.get("")
    async def cameras():
        return manager.list()

    @router.get("/{camera_id}/doorway")
    async def doorway_status(camera_id: str):
        if camera_id not in manager.feeds:
            raise HTTPException(404, "Unknown camera.")
        return doorway.status(camera_id)

    @router.put("/{camera_id}/doorway")
    async def arm_doorway(camera_id: str):
        async with doorway.lock:
            if camera_id not in manager.feeds:
                raise HTTPException(404, "Unknown camera.")
            if not camera_drill or not doorway.settings:
                raise HTTPException(503, "Configure the doorway and camera drill first.")
            try:
                doorway.arm(camera_id)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            return doorway.status(camera_id)

    @router.delete("/{camera_id}/doorway")
    async def disarm_doorway(camera_id: str):
        async with doorway.lock:
            if doorway.camera_id == camera_id:
                await doorway.stop()
            return doorway.status(camera_id)

    @router.get("/voice/clips/{cue}", response_class=FileResponse)
    async def voice_clip(cue: VoiceCue):
        return FileResponse(CLIP_DIR / f"{cue}.mp3", media_type="audio/mpeg",
                            headers={"Cross-Origin-Resource-Policy": "same-origin"})

    def speaker(camera_id: str):
        if camera_id not in manager.speakers:
            raise HTTPException(404, "Unknown camera.")
        return manager.speakers[camera_id]

    @router.get("/{camera_id}/speaker")
    async def voice_status(camera_id: str) -> CameraVoiceStatus:
        try:
            linked = await speaker(camera_id).linked()
        except CameraSecretsUnavailable:
            linked = False
        return CameraVoiceStatus(linked=linked, window_s=manager.voice_window_s)

    @router.post("/{camera_id}/speaker/link", status_code=204)
    async def link_speaker(camera_id: str, request: Request):
        device = speaker(camera_id)
        try:
            body = await request.json()
            password = body.get("password") if isinstance(body, dict) else None
            if not isinstance(password, str) or not 1 <= len(password) <= 256:
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Enter your TP-Link ID password.") from None
        try:
            await device.link(password)
        except SpeakerBusy as exc:
            raise HTTPException(409, str(exc)) from None
        except (SpeakerUnavailable, CameraSecretsUnavailable) as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/{camera_id}/speaker/play/{cue}", status_code=204)
    async def play_announcement(camera_id: str, cue: VoiceCue, session: UUID):
        try:
            await speaker(camera_id).play(cue, session)
        except SpeakerBusy as exc:
            raise HTTPException(409, str(exc)) from None
        except (SpeakerUnavailable, CameraSecretsUnavailable) as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/{camera_id}/speaker/stop", status_code=204)
    async def stop_announcement(camera_id: str, session: UUID):
        await speaker(camera_id).stop(session)

    @router.get("/nearby")
    async def nearby():
        try:
            return await asyncio.to_thread(discover_cameras, manager.discovery_s)
        except OSError:
            raise HTTPException(503, "Local discovery is unavailable. Enter the camera IP from the Tapo app.") from None

    @router.get("/drill/markers/{role}.png", response_class=Response)
    async def drill_marker(role: MarkerRole):
        if camera_drill is None:
            raise HTTPException(503, "Configure room access in settings.yaml.")
        try:
            png = await asyncio.to_thread(camera_drill.marker_png, role)
        except (ImportError, AttributeError):
            raise HTTPException(503, "Install the camera dependencies for OpenCV ArUco markers.") from None
        return Response(png, media_type="image/png", headers={"Cross-Origin-Resource-Policy": "same-origin"})

    async def save(request: Request, camera_id: str | None = None):
        try:
            settings = CameraSettings.model_validate(await request.json())
        except ValueError:
            raise HTTPException(422, "Enter a camera name, private IPv4 address, and valid Camera Account details.") from None
        try:
            return await manager.save(settings, camera_id)
        except KeyError:
            raise HTTPException(404, "Unknown camera.") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except CameraSecretsUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("", status_code=201)
    async def add(request: Request):
        return await save(request)

    @router.put("/{camera_id}")
    async def edit(camera_id: str, request: Request):
        return await save(request, camera_id)

    @router.delete("/{camera_id}", status_code=204)
    async def remove(camera_id: str):
        try:
            await manager.remove(camera_id)
        except KeyError:
            raise HTTPException(404, "Unknown camera.") from None
        except CameraSecretsUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/{camera_id}/reconnect")
    async def reconnect(camera_id: str):
        try:
            return await manager.reconnect(camera_id)
        except KeyError:
            raise HTTPException(404, "Unknown camera.") from None

    def pan_tilt(camera_id: str) -> TapoPanTilt:
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if feed.state != "live" or camera_id not in manager.controls:
            raise HTTPException(503, "Camera movement is unavailable while the camera is offline.")
        return manager.controls[camera_id]

    @router.get("/{camera_id}/pan-tilt", operation_id="get_camera_position")
    async def camera_position(camera_id: str) -> CameraPosition:
        try:
            return await pan_tilt(camera_id).position()
        except PanTiltUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/{camera_id}/pan-tilt", operation_id="move_camera_view")
    async def move_camera_view(camera_id: str, command: CameraMove) -> CameraPosition:
        """Move the selected fixed camera one step in the requested direction. Returns the accepted position."""
        try:
            return await pan_tilt(camera_id).move(command.direction)
        except PanTiltBusy as exc:
            raise HTTPException(409, str(exc)) from None
        except PanTiltUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.get("/{camera_id}/video.mjpg")
    async def video(camera_id: str):
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if feed.state != "live":
            raise HTTPException(503, "Camera is offline.")
        return StreamingResponse(feed.mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"})

    @router.get("/{camera_id}/detections", response_model_exclude_unset=True)
    async def detections(camera_id: str, drill: bool = False, activity: bool = False) -> CameraDetections | None:
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if drill and camera_drill is None:
            raise HTTPException(503, "Configure room access in settings.yaml.")
        if doorway.camera_id == camera_id:
            result = doorway.latest
            if result is None or feed.state != "live" or result.stream_id != feed.stream_id:
                return None
            exclude = set()
            if not drill:
                exclude.add("drill")
            if not activity:
                exclude.add("arrival")
            return CameraDetections(**result.model_dump(exclude=exclude, exclude_unset=True))
        try:
            return await detector.detect(feed, drill=drill, activity=activity)
        except ImportError:
            raise HTTPException(503, "Install the backend dependencies in requirements-detection.txt.") from None
        except Exception:
            log.exception("Camera YOLO inference failed")
            raise HTTPException(503, "Could not run YOLO. Check the backend log and model weights.") from None

    @router.get("/{camera_id}/appearance")
    async def check_appearance(camera_id: str, response: Response) -> CameraAppearance | None:
        response.headers["Cache-Control"] = "no-store"
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if appearance is None:
            raise HTTPException(503, "Enable camera_appearance in settings.yaml.")
        try:
            return await appearance.check(feed)
        except FileNotFoundError:
            raise HTTPException(503, "Install the local appearance model using the README setup command.") from None
        except Exception:
            log.exception("Local camera appearance check failed")
            raise HTTPException(503, "Could not run the local appearance model.") from None

    @router.get("/{camera_id}/appearance/events")
    async def appearance_events(camera_id: str):
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if appearance is None or feed.state != "live":
            raise HTTPException(503, "Local appearance check is unavailable.")
        return StreamingResponse(appearance.events(feed), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @router.post("/scene-review/key", status_code=204)
    async def save_review_key(request: Request):
        if scene_review is None:
            raise HTTPException(503, "Enable scene_review in settings.yaml.")
        try:
            body = await request.json()
            key = body.get("api_key") if isinstance(body, dict) else None
            if not isinstance(key, str) or not 12 <= len(key.strip()) <= 512 or any(c.isspace() for c in key.strip()):
                raise ValueError
            await scene_review.set_key(key.strip())
        except ValueError:
            raise HTTPException(422, "Enter a valid OpenAI API key.") from None
        except CameraSecretsUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/{camera_id}/scene-review")
    async def check_scene(camera_id: str, response: Response, now: bool = False,
                          object_event: bool = False, pulse: bool = False, session: UUID | None = None) -> CameraSceneReview | None:
        response.headers["Cache-Control"] = "no-store"
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if scene_review is None:
            raise HTTPException(503, "Enable scene_review in settings.yaml.")
        try:
            return await scene_review.poll(feed, check_now=now, object_event=object_event, pulse=pulse, session=session)
        except Exception:
            log.warning("Could not prepare the local scene review")
            raise HTTPException(503, "Camera review is unavailable. Check the local camera and YOLO setup.") from None

    return router
