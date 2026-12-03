# Drone Security Agent

Autonomous & adaptive AI security patrol drone for the Sea x OpenAI Codex Hackathon Malaysia.
It flies a predefined patrol, detects and tracks people, checks visible badges, scores risk
with explainable rules, raises incidents with evidence, alerts the operator (alarm +
Telegram), and adapts the next patrol from operator feedback. Safety limits sit
underneath all of it.

- **[ARCHITECTURE.md](ARCHITECTURE.md)**: design, defaults chosen, module map, state machine, scoring, API
- **[ROADMAP.md](ROADMAP.md)**: phased plan to the 5 Dec event, event-day timeline, risks
- **[AGENTS.md](AGENTS.md)**: conventions for Codex (and humans)
- `docs/`: [safety checklist](docs/safety-checklist.md), [demo script](docs/demo-script.md), [Tello](docs/hardware/tello.md), [ESP32](docs/hardware/esp32.md), [Codex log](docs/codex-log.md)

## Quick start (sim mode, no hardware)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest                                               # backend tests
python -m dronesec sim --scenario full_demo          # one headless patrol, events printed
python -m dronesec adapt-demo                        # mission → feedback → mission: watch CP-B adapt
python -m dronesec serve                             # API on :8000, docs at /docs
```

Dashboard (second terminal):

```bash
cd frontend
npm install
npm run dev                                          # http://localhost:5173
```

Click **Start patrol**, watch the incidents arrive, press **Confirm** or **False alarm**,
and the "Next patrol plan" table updates. `rm data/dronesec.db` resets learned state.

Scenarios (`config/scenarios.yaml`): `intrusion`, `unverified`, `loitering`,
`unregistered`, `authorized`, `full_demo`, `quiet`. Pick one with
`python -m dronesec serve --scenario intrusion`.

## Low-latency Tapo camera preview

The **Cameras** panel works with Tapo models that offer the local RTSP substream. The TC41 was used for live verification. Each saved camera has a connection indicator. Select a camera to see its live feed while the patrol runs in `sim`.

1. From `backend/`, install `python -m pip install -r requirements-camera.txt` in the backend virtual environment.
2. In the Tapo app, open the camera's settings and create a streaming login under **Advanced Settings → Camera Account**. Find the camera's LAN IP under **Device Info**. [Tapo setup instructions](https://www.tp-link.com/us/support/faq/2680/)
3. On the same LAN, open the [local dashboard](http://localhost:5173/) and select **Add camera**. Choose a nearby camera or enter its IP. Enter that device's Camera Account login, matching the username's capitalization, then select **Save & connect**.

Camera passwords are saved in Windows Credential Manager, macOS Keychain, or the Linux Secret Service. Saved cameras reconnect after a power cycle, network interruption, or dashboard restart. If the camera's IP changes, select **Edit camera** and enter or discover the new address. Leave the password blank to reuse the saved login. **Remove** deletes the saved camera and its credential from the laptop.

[`TapoCameraSource`](backend/dronesec/vision/tapo.py) opens `/stream2` with a single FFmpeg decoder thread. It implements the [`CameraSource`](backend/dronesec/vision/camera.py) interface used by `CameraFeed`. Each camera has one capture shared by all dashboard viewers. The feed holds only the newest JPEG and wakes viewers as soon as it arrives. Camera and retry settings are in [`config/settings.yaml`](config/settings.yaml). See the [Tapo preview agent skill](.agents/skills/tapo-low-latency-preview/SKILL.md) for reuse, verification, and troubleshooting.

### YOLO person labels

Install `python -m pip install -r requirements-detection.txt` in the backend virtual environment. Open a live camera in the dashboard. **YOLO on** shows person boxes and confidence scores. Click it to pause labels while the video keeps playing. The first run downloads the `yolo11n.pt` weights. Run it once with internet before using the dashboard offline. [Ultralytics prediction guide](https://docs.ultralytics.com/modes/predict/)

The preview samples the selected camera's latest frame locally. Video keeps playing while YOLO works. By default, YOLO uses a 512-pixel input and needs 45% confidence to show a new person. For up to 0.85 seconds after a strong detection, a box that overlaps the previous one can stay visible at 30% confidence. If YOLO finds no box, the overlay clears and can briefly show **Person seen just now · rechecking**. Adjust these thresholds under `camera_detection` in [settings.yaml](config/settings.yaml).

For a doorway test, frame the head and torso of someone standing at the entrance. Try a side turn, then step completely out of view. These two checks exercise partial views and confirm that the box clears on exit. Frigate also uses recent scores to judge weak detections in video. [Frigate object score filters](https://docs.frigate.video/configuration/object_filters/)

### Server room drill

With **YOLO on**, select **Server room drill** for the camera pointed at your demo entrance. Its entire view represents the restricted room. **Print drill markers** opens a printable sheet with two badges and a separate toy-prop tag. Wear one badge at chest height and face the tag toward the camera. [Open the marker sheet on localhost](http://localhost:5173/tapo-drill.html)

The person box shows the badge's access to this room. Staff badge **8** is cleared. Visitor badge **9** has lobby clearance only. A missing badge or one that could belong to either of two people leaves access **unverified**. Showing the prop tag displays **Armed-threat drill · toy prop tag visible** anywhere in the scene. This cue reads the printed tag. Use the fixed-camera drill for local operator review. [Walk through the demo](docs/demo-script.md#fixed-camera-doorway-drill)

### Taking the cameras out

The laptop and cameras need to reach each other on a local network. They can use different Wi-Fi bands on the same LAN. A phone hotspot works if both the laptop and cameras join it and it allows devices to talk to each other. The TC41 needs 2.4 GHz. Switch the camera's network in the Tapo app if **Network Connection → Switch Wi-Fi** is available on its firmware. After moving, edit the saved IP if it changed. [Tapo Wi-Fi switching guide](https://tapo.com/en/faqs/how-to-switch-wi-fi-for-tapo-camera-in-the-tapo-app) · [TC41 specifications](https://static.tp-link.com/upload/product-overview/2024/202405/20240522/TC41%201.0_Datasheet.pdf#page=5)

For repeated trips, put the laptop and cameras on a travel router's Wi-Fi. Set up its 2.4 GHz network and reserve an IP for each camera once. The cameras can use the same Wi-Fi and IPs at each venue, with the phone hotspot supplying internet to the router if needed. Local video can run on the router's LAN without internet.

## Real hardware

```bash
pip install -r requirements-hw.txt                   # opencv-contrib, ultralytics, djitellopy
cp ../.env.example ../.env                           # Telegram token + chat id
python -m dronesec markers --ids 7 8 13 40 41 42     # print badges + checkpoint markers
python -m dronesec serve --mode replay --video ../data/videos/clip1.mp4   # real CV, no flight (0 = webcam)
python -m dronesec serve --mode tello                # laptop joined to the TELLO-xxxx Wi-Fi
```

Read [docs/safety-checklist.md](docs/safety-checklist.md) before any flight.

## Layout

```
config/            settings.yaml, missions/, scenarios.yaml (sim), authorized_registry.yaml
backend/dronesec/  agent, drone adapters, safety, vision, risk, incidents, notify, adapt, api, storage
backend/tests/     pytest suite (sim, no hardware)
frontend/          React + Vite + Tailwind dashboard
firmware/esp32/    notes for the ESP32 kit (Phase 3)
docs/              hardware notes, safety checklist, demo script, Codex log
data/              SQLite DB, evidence snapshots, recorded videos (git-ignored)
```
