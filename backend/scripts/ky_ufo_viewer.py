"""Run from the backend directory with python -m scripts.ky_ufo_viewer."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dronesec.vision.camera import CameraFeed
from scripts.ky_ufo_source import KyUfoCameraSource


def create_app(source):
    feed = CameraFeed(retry_s=2, max_retry_s=4)

    @asynccontextmanager
    async def lifespan(app):
        await feed.connect(source)
        try:
            yield
        finally:
            await feed.disconnect()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get("/")
    def index():
        return FileResponse(Path(__file__).with_name("ky_ufo_viewer.html"))

    @app.get("/status")
    def status():
        return {"live": feed.state == "live", "session": feed.stream_id, "message": source.message,
                "received_video": feed.frame_time > 0, "controller": source.controller_profile()}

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
