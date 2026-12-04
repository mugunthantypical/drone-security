"""Run from the backend directory with python -m scripts.ky_ufo_viewer."""
import asyncio
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from dronesec.vision.camera import CameraFeed
from scripts.ky_ufo_manual import ManualLink, VALID_KEYS
from scripts.ky_ufo_source import KyUfoCameraSource


BENCH_LEASE_SECONDS = 30
SAMPLE_INTERVAL = 0.05
INPUT_TIMEOUT = 0.35


def require_bench_client(request: Request):
    if (not request.client or request.client.host not in {"127.0.0.1", "::1"}
            or "origin" in request.headers or request.headers.get("x-ky-bench") != "1"):
        raise HTTPException(403, "A local bench client is required.")


async def read_sticks(ws, seq):
    text = await ws.receive_text()
    if len(text) > 512:
        raise ValueError("Manual input was too large.")
    sample = json.loads(text)
    if not isinstance(sample, dict) or type(sample.get("seq")) is not int or sample["seq"] != seq:
        raise ValueError("Manual input was out of sequence.")
    keys, travel = sample.get("keys"), sample.get("travel")
    if (not isinstance(keys, list) or len(keys) > len(VALID_KEYS)
            or any(not isinstance(key, str) or key not in VALID_KEYS for key in keys)
            or type(travel) is not int or travel not in (25, 50, 100)):
        raise ValueError("Unsupported manual input.")
    return keys, travel


def create_app(source, *, manual_factory=ManualLink):
    feed = CameraFeed(retry_s=2, max_retry_s=4)
    lock = asyncio.Lock()
    token = None
    expiry = None
    last_manual = None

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
        return FileResponse(Path(__file__).with_name("ky_ufo_viewer.html"), headers={"Cache-Control": "no-store"})

    @app.get("/status")
    async def status():
        message = "Camera paused for the motor bench check." if token else source.message
        if last_manual and last_manual["active"]:
            message = "Camera paused for manual controls."
        return {"live": feed.state == "live", "session": feed.stream_id, "message": message,
                "received_video": feed.frame_time > 0, "controller": source.controller_profile(),
                "manual": last_manual, "manual_check_available": True}

    @app.post("/bench/pause", dependencies=[Depends(require_bench_client)])
    async def pause(request: Request):
        nonlocal token, expiry
        async with lock:
            requested = request.headers.get("x-ky-lease")
            if requested is not None:
                if requested != token:
                    raise HTTPException(409, "No matching bench check.")
                expiry.cancel()
                expiry = asyncio.create_task(expire(token))
                return {"token": token, "expires_in_s": BENCH_LEASE_SECONDS}
            if token or (last_manual and last_manual["active"]):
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

    @asynccontextmanager
    async def manual_session(record):
        nonlocal last_manual
        async with lock:
            if token or (last_manual and last_manual["active"]):
                raise ValueError("Another motor check is already active.")
            last_manual = record
        link = None
        try:
            await feed.disconnect()
            link = manual_factory()
            # Opening checks the Windows Wi-Fi route and needs two fresh drone
            # replies. Join the worker before closing its socket on cancellation.
            opening = asyncio.create_task(asyncio.to_thread(link.open))
            try:
                await asyncio.shield(opening)
            except asyncio.CancelledError:
                await opening
                raise
            yield link
        finally:
            try:
                if link is not None:
                    link.close()
            finally:
                async with lock:
                    record["active"] = False
                    await feed.connect(source)

    @app.websocket("/manual")
    async def manual(ws: WebSocket):
        host = ws.headers.get("host")
        if (not ws.client or ws.client.host not in {"127.0.0.1", "::1"}
                or host not in {"localhost:5174", "127.0.0.1:5174"}
                or ws.headers.get("origin") != f"http://{host}"):
            await ws.close(code=1008)
            return
        await ws.accept()
        if "check" in ws.query_params:
            if ws.query_params.getlist("check") != ["1"]:
                await ws.close(code=1008)
                return
            await ws.send_json({"type": "check", "ok": True})
            await ws.close()
            return
        record = {"active": True, "frames": 0, "peak_throttle": 128, "last_motion_keys": [],
                  "reason": "Manual session opened."}
        report = {"frames": 0, "axes": dict.fromkeys(("throttle", "pitch", "roll", "yaw"), 128)}
        seq = 1
        clock = asyncio.get_running_loop().time
        try:
            async with manual_session(record) as link:
                last_step = clock()
                while True:
                    begin = clock()
                    if begin - last_step >= INPUT_TIMEOUT:
                        raise TimeoutError
                    await asyncio.wait_for(ws.send_json({"type": "tick", "seq": seq, **report}), INPUT_TIMEOUT)
                    keys, travel = await asyncio.wait_for(read_sticks(ws, seq), INPUT_TIMEOUT)
                    if clock() - last_step >= INPUT_TIMEOUT:
                        raise TimeoutError
                    report = link.step(keys, travel)
                    last_step = clock()
                    if report["frames"] > record["frames"]:
                        record["last_motion_keys"] = keys
                    record["frames"] = report["frames"]
                    record["peak_throttle"] = max(record["peak_throttle"], report["axes"]["throttle"])
                    # A stale or queued input cannot answer a later challenge.
                    seq += 1 + secrets.randbelow(1 << 20)
                    await asyncio.sleep(max(0, SAMPLE_INTERVAL - (clock() - begin)))
        except WebSocketDisconnect:
            record["reason"] = "Manual controls disconnected."
            return
        except (asyncio.TimeoutError, OSError, ValueError, RuntimeError, KeyError) as exc:
            record["reason"] = ("Keyboard updates timed out." if isinstance(exc, (asyncio.TimeoutError, TimeoutError))
                                else str(exc) or "Manual connection ended.")
            try:
                await ws.send_json({"type": "error", "message": record["reason"]})
                await ws.close(code=1008)
            except (OSError, RuntimeError, WebSocketDisconnect):
                pass

    @app.get("/video")
    async def video():
        if feed.state != "live":
            raise HTTPException(503, "Waiting for video")
        return StreamingResponse(feed.mjpeg(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"})

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(KyUfoCameraSource()), host="127.0.0.1", port=5174, access_log=False, ws_max_size=2048)
