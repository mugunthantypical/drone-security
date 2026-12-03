"""Loopback API for configuring and viewing a Tapo camera."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..vision.camera import CameraFeed
from ..vision.tapo import TapoCameraAccount, TapoCameraSource


def require_local_dashboard(request: Request) -> None:
    host = request.headers.get("host", "").lower()
    origin = request.headers.get("origin")
    site = request.headers.get("sec-fetch-site")
    if (not request.client or request.client.host not in ("127.0.0.1", "::1")
            or not re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?", host)
            or (origin is not None and origin != f"{request.url.scheme}://{host}")
            or site not in (None, "same-origin", "none")):
        raise HTTPException(403, "Open the dashboard on localhost to access the camera.")


def camera_router(feed: CameraFeed, tapo_settings: dict) -> APIRouter:
    router = APIRouter(prefix="/api/camera", dependencies=[Depends(require_local_dashboard)])

    @router.get("")
    async def status():
        return feed.status()

    @router.put("")
    async def connect(request: Request):
        try:
            account = TapoCameraAccount.model_validate(await request.json())
        except ValueError:
            raise HTTPException(422, "Enter a private IPv4 address and a valid Camera Account username and password.") from None
        await feed.connect(TapoCameraSource(account, **tapo_settings))
        return feed.status()

    @router.delete("")
    async def disconnect():
        await feed.disconnect()
        return feed.status()

    @router.get("/video.mjpg")
    async def video():
        if feed.state != "live":
            raise HTTPException(503, "Camera is offline.")
        return StreamingResponse(feed.mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"})

    return router
