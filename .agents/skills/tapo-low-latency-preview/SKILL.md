---
name: tapo-low-latency-preview
description: Integrate an RTSP-capable Tapo camera with the Drone Security dashboard, preserve the low-latency live preview when changing the camera interface, or troubleshoot a Tapo feed that is offline or delayed.
---

# Tapo low-latency preview

## Connect a camera

- Use **Cameras → Add camera** at `http://localhost:5173/`. Install `backend/requirements-camera.txt` in the backend virtual environment. The video service runs alongside `sim` patrols.
- Choose a nearby camera from local ONVIF discovery or get its private LAN IPv4 address from **Device Info** in Tapo. The local **Camera Account** is under the camera's **Advanced Settings** and its credentials are separate from the TP-Link cloud login. Match capitalization exactly. Enter credentials in the dashboard when possible. Keep credentials and authenticated RTSP URLs out of source files, logs, and responses. [Tapo RTSP setup](https://www.tp-link.com/us/support/faq/2680/)
- Reuse the OS credential store via `storage/camera_secrets.py`. SQLite holds camera names, IPs and usernames. A camera can reconnect after a power cycle or app restart. If its LAN address changes, edit the IP and leave the password blank to retain the login.
- Use the authenticated `rtsp://<user>:<password>@<private-ip>:554/stream2` substream. The adapter encodes each credential as URL user info. If the camera returns `401 Unauthorized`, it is reachable and the login was rejected. Verify that the owner saved the Camera Account and check the username's case before retrying.

## Reuse the preview interface

- `backend/dronesec/vision/tapo.py` provides `TapoCameraAccount` and `TapoCameraSource`. Reuse this adapter across Tapo models that expose the local RTSP substream. The TC41 is the verified hardware example.
- `backend/dronesec/vision/camera.py` defines the blocking `CameraSource` protocol with `open()`, `read_jpeg()`, and `close()`. `CameraFeed.connect(source)` runs those methods sequentially off the event loop. A source returns a fresh JPEG per read and releases its capture on close. Keep OpenCV imports lazy so the simulator starts without camera packages.
- Keep one capture per camera for all connected browser viewers. Keep `camera.decoder_threads` at `1` in `config/settings.yaml` for the low-latency default. Deliver the latest JPEG immediately through `/api/cameras/{id}/video.mjpg`. Slow viewers can skip older frames. Return a new `stream_id` on each reconnect so the browser starts a new stream. Preserve loopback camera access and same-origin Vite proxying.

## Verify a change

- Run `python -m pytest -q` from `backend/`. The simulated tests exercise the adapter options, multiple frame deliveries, disconnect, and loopback restrictions. Run `npm run build` from `frontend/` if the panel or proxy changes.
- With owner-authorized hardware, check `/api/cameras` reports the device as `live` and confirm `/api/cameras/{id}/video.mjpg` delivers complete JPEG frames through localhost. The TC41 tuning improved the median interval between delivered frames from 109 ms to 62 ms in one local check. For motion-to-screen latency, compare a physical movement or visible clock to the browser preview.
