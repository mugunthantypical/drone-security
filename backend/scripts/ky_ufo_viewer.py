"""Run from the backend directory with python -m scripts.ky_ufo_viewer."""
import asyncio
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dronesec.vision.camera import CameraFeed
from scripts.ky_ufo_source import KyUfoCameraSource


BENCH_LEASE_SECONDS = 30


def require_bench_client(request: Request):
    if (not request.client or request.client.host not in {"127.0.0.1", "::1"}
            or "origin" in request.headers or request.headers.get("x-ky-bench") != "1"):
        raise HTTPException(403, "A local bench client is required.")


def create_app(source):
    feed = CameraFeed(retry_s=2, max_retry_s=4)
    lock = asyncio.Lock()
    token = None
    expiry = None

    async def expire(expected):
        nonlocal token
        await asyncio.sleep(BENCH_LEASE_SECONDS)
        async with lock:
            if token == expected:
                await feed.connect(source)
                token = None

    @asynccontextmanager
    async def lifespan(app):
        await feed.connect(source)
        try:
            yield
        finally:
            if expiry is not None:
                expiry.cancel()
                await asyncio.gather(expiry, return_exceptions=True)
            await feed.disconnect()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get("/")
    def index():
        return FileResponse(Path(__file__).with_name("ky_ufo_viewer.html"))

    @app.get("/status")
    def status():
        message = "Camera paused for the motor bench check." if token else source.message
        return {"live": feed.state == "live", "session": feed.stream_id, "message": message,
                "received_video": feed.frame_time > 0, "controller": source.controller_profile()}

    @app.post("/bench/pause", dependencies=[Depends(require_bench_client)])
    async def pause():
        nonlocal token, expiry
        async with lock:
            if token:
                raise HTTPException(409, "A bench check is already active.")
            try:
                await feed.disconnect()
            except asyncio.CancelledError:
                await feed.connect(source)
                raise
            token = secrets.token_urlsafe(32)
            expiry = asyncio.create_task(expire(token))
            return {"token": token, "expires_in_s": BENCH_LEASE_SECONDS}

    @app.post("/bench/resume", dependencies=[Depends(require_bench_client)])
    async def resume(request: Request):
        nonlocal token
        async with lock:
            if not token or token != request.headers.get("x-ky-lease"):
                raise HTTPException(409, "No matching bench check.")
            await feed.connect(source)
            token = None
            expiry.cancel()
            return {"resumed": True}

    @app.get("/video")
    async def video():
        if feed.state != "live":
            raise HTTPException(503, "Waiting for video")
        return StreamingResponse(feed.mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"})

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(KyUfoCameraSource()), host="127.0.0.1", port=5174, access_log=False)
