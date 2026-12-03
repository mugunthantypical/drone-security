"""Loopback API for configuring and viewing a Tapo camera."""
import asyncio
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..storage.camera_secrets import CameraSecretsUnavailable
from ..models import CameraDetections
from ..vision.camera_detection import CameraDetector
from ..vision.camera_discovery import discover_cameras
from ..vision.cameras import CameraManager, CameraSettings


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


def camera_router(manager: CameraManager, detector: CameraDetector) -> APIRouter:
    router = APIRouter(prefix="/api/cameras", dependencies=[Depends(require_local_dashboard)])

    @router.get("")
    async def cameras():
        return manager.list()

    @router.get("/nearby")
    async def nearby():
        try:
            return await asyncio.to_thread(discover_cameras, manager.discovery_s)
        except OSError:
            raise HTTPException(503, "Local discovery is unavailable. Enter the camera IP from the Tapo app.") from None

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

    @router.get("/{camera_id}/video.mjpg")
    async def video(camera_id: str):
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        if feed.state != "live":
            raise HTTPException(503, "Camera is offline.")
        return StreamingResponse(feed.mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"})

    @router.get("/{camera_id}/detections")
    async def detections(camera_id: str) -> CameraDetections | None:
        feed = manager.feeds.get(camera_id)
        if feed is None:
            raise HTTPException(404, "Unknown camera.")
        try:
            return await detector.detect(feed)
        except ImportError:
            raise HTTPException(503, "Install the backend dependencies in requirements-detection.txt.") from None
        except Exception:
            log.exception("Camera YOLO inference failed")
            raise HTTPException(503, "Could not run YOLO. Check the backend log and model weights.") from None

    return router
