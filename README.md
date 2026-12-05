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

Open **Drone operations** and click **Start patrol** to watch the simulator. Use `python -m dronesec adapt-demo` to see how feedback changes the next patrol plan.

Scenarios (`config/scenarios.yaml`): `intrusion`, `unverified`, `loitering`,
`unregistered`, `authorized`, `full_demo`, `quiet`. Pick one with
`python -m dronesec serve --scenario intrusion`.

## Low-latency Tapo camera preview

The **Cameras** panel works with Tapo models that offer the local RTSP substream. The TC41 was used for live verification. Each saved camera has a connection indicator. Select a camera to see its live feed while the patrol runs in `sim`.

1. From `backend/`, install `python -m pip install -r requirements-camera.txt` in the backend virtual environment.
2. Use the existing Camera Account for a shared camera. For a new camera, open its settings in the Tapo app and create a streaming login under **Advanced Settings → Camera Account**. Find the camera's LAN IP under **Device Info**. [Tapo setup instructions](https://www.tp-link.com/us/support/faq/2680/)
3. On the same LAN, open the [local dashboard](http://localhost:5173/) and select **Add camera**. Choose a nearby camera or enter its IP. Enter that device's Camera Account login, matching the username's capitalization, then select **Save & connect**.

By default, the backend remembers logins in memory until it exits. The camera reconnects after a power cycle and the browser can be refreshed. To remember logins across backend restarts, set `DRONESEC_VAULT_PASSPHRASE` to a strong personal passphrase before starting the backend and use the same value on each launch. This opts into encrypted storage in `~/.dronesec/encrypted.sqlite3` on Windows, macOS and Linux. If upgrading from the OS keyring, open **Edit camera** and enter the existing password once. If the camera's IP changes, select **Edit camera** and enter or discover the new address. Leave the password blank to reuse the saved login. **Remove** deletes the saved camera and its credential from the laptop.

[`TapoCameraSource`](backend/dronesec/vision/tapo.py) opens `/stream2` with a single FFmpeg decoder thread. It implements the [`CameraSource`](backend/dronesec/vision/camera.py) interface used by `CameraFeed`. Each camera has one capture shared by all dashboard viewers. The feed holds only the newest JPEG and wakes viewers as soon as it arrives. Camera and retry settings are in [`config/settings.yaml`](config/settings.yaml). See the [Tapo preview agent skill](.agents/skills/tapo-low-latency-preview/SKILL.md) for reuse, verification, and troubleshooting.

### Camera preview and controls

**Aesthetic overlay** shows a brief label when the local person count increases. It also labels a bubble-gun match, a possible weapon, or a badge access alert at the lower edge of the video. The arrival label fades after 2.4 seconds. The browser remembers this switch. **Development overlay** independently shows YOLO boxes, confidence and diagnostic badge labels. Both switches control the display. The monitoring controls are inside **Camera settings**.

The four **Pan / tilt** arrows move a compatible camera one step. A local agent can use the same `move_camera_view` operation. Get the saved camera ID from `GET /api/cameras`, read its normalized position with `GET /api/cameras/{id}/pan-tilt`, and send a direction with `POST /api/cameras/{id}/pan-tilt` and JSON such as `{"direction":"left"}`. Supported directions are `left`, `right`, `up` and `down`. The response is the accepted destination. Read the position again after the camera settles to verify movement. The TC41 uses its saved Camera Account and local ONVIF port 2020. [Tapo ONVIF setup](https://www.tp-link.com/us/support/faq/2680/)

### Operations dashboard

**Surveillance** places the controller on the left and the selected feed on the right. With **Camera position** selected, the pad reads the live camera's pan and tilt once per second by default. The arrows highlight changes between readings, including moves made in the camera's own app. A dash means the dashboard has no fresh position. Press an arrow to move the camera one step.

To see a physical controller, connect it to the computer, select **Physical remote**, then choose **Read controller** and move a stick or press a button. Choose the left or right stick on a standard gamepad. For a remote with unassigned axes, open **Raw axis values**, move one stick at a time, then assign the horizontal and vertical axes. The indicator displays input from controllers the browser can read. Confirming aircraft motion requires telemetry from the aircraft. [Browser Gamepad API](https://www.w3.org/TR/gamepad/)

The controller also holds the preview overlay switches. **Hide controller** expands the picture, and **Open controller** restores the split view. **Camera status** and **Incident queue** open inside the picture. **Full screen** expands the workspace with its current layout.

An offline feed shows its connection status on a black panel. Select a queued incident to open its report in **Agent decisions**, where the dashboard shows live feed, monitoring and open incident counts. **Drone operations** shows the patrol plan, simulator or hardware mode, telemetry when available and flight controls. The drone route schematic uses the ordered checkpoints in the current patrol plan.

### Live camera incident reports

Each connected fixed camera checks for a person and a gun-shaped object in the same frame. When observations persist for the configured interval, the agent creates a timestamped incident, saves the triggering frame locally and routes a text alert to configured staff. Continuous sightings produce one report until the scene clears. Recognized reference bubble guns are excluded. Everyday objects and unrecognized toys may trigger a report. Monitoring runs while the backend is active, including when the dashboard is closed. The thresholds and timing are in `config/settings.yaml`.

**Agent decisions** lists reports from saved live cameras and verified onboard drone capture. Each report shows the evidence and decision details recorded for that incident. Simulation, video replay and older patrols with unknown capture sources stay in the incident history available through `GET /api/incidents`. Use **Acknowledge**, **Confirm** or **False alarm** to record the review. **Download report** exports a text copy. A staff member who has independently verified gunfire can record that fact. **Open police dialer** hands the site's configured number to the device's calling app. **Record police contact** records the operator's separate confirmation of an actual call.

Enter these settings in the project's private `.env` and restart the backend to apply them.

| Local setting | Purpose |
| --- | --- |
| `TELEGRAM_CAMERA_BOT_TOKEN` | Bot used by the local preview for fixed-camera alerts |
| `TELEGRAM_SUPERVISOR_CHAT_ID` | Supervisor destination |
| `TELEGRAM_MANAGER_CHAT_ID` | Manager destination |
| `TELEGRAM_SECURITY_CHAT_ID` | Security desk destination |
| `DRONESEC_POLICE_PHONE` | Verified site emergency number for the operator's dialer. Leave empty to keep the dialer unconfigured. |

Each chat must be able to receive messages from the bot. Roles sharing one chat receive one message per incident. The report tracks which sends Telegram accepted. In standard backend launches the camera notifier can also reuse `TELEGRAM_BOT_TOKEN`. The emergency number can alternatively be set under `response.police_phone` in `config/settings.yaml`.

### Camera voice test

Open **Camera settings → Voice test**, choose **Laptop speaker** or **Camera speaker**, and select **Start voice test**. The entry warning plays immediately. Show the blue bubble gun within 60 seconds for one spoken exercise response. A match during the entry line is remembered. **Play bubble-gun line** previews the second line directly. **Stop test** ends the session. If the camera is offline, **Play entry line** and **Play bubble-gun line** are available on the laptop. The two bundled OpenAI-generated recordings play locally. Replaying them costs zero tokens.

For the TC41 speaker, install `python -m pip install -r requirements-speaker.txt` in the backend environment. Choose **Camera speaker**, enter the TP-Link ID password used to sign into the Tapo app, and select **Connect speaker**. The backend verifies the talk channel over the LAN and remembers the password using the selected storage mode. The camera’s RTSP Camera Account continues to handle video. If the device declines the talk channel, check third-party compatibility in the Tapo app and close any active Talk session. [PyTapo speaker playback](https://github.com/JurajNyiri/pytapo#two-way-audio-and-native-webrtc)

The second recording opens with “This is a drill.” Both outputs play recordings only. Emergency services receive no notification.

### Local person detection

Install `python -m pip install -r requirements-detection.txt` in the backend virtual environment. Open a live camera in the dashboard. Enable **Development overlay** to inspect person detections. **Room access** can read badges while the overlay is off. The first run downloads the `yolo11n.pt` weights. Run it once with internet before using the dashboard offline. [Ultralytics prediction guide](https://docs.ultralytics.com/modes/predict/)

The preview samples the selected camera's latest frame locally. Video keeps playing while YOLO works. By default, YOLO uses a 512-pixel input and needs 45% confidence to show a new person. For up to 0.85 seconds after a strong detection, a box that overlaps the previous one can stay visible at 30% confidence. The diagnostic box clears when YOLO loses the person. Adjust these thresholds under `camera_detection` in [settings.yaml](config/settings.yaml).

For a doorway test, frame the head and torso of someone standing at the entrance. Try a side turn, then step completely out of view. These two checks exercise partial views and confirm that the box clears on exit. Frigate also uses recent scores to judge weak detections in video. [Frigate object score filters](https://docs.frigate.video/configuration/object_filters/)

### Untagged toy-gun check

In the backend virtual environment, run `python scripts/setup_prop_appearance.py` from `backend/` once with internet access. The script downloads the ONNX weights, checks their SHA-256 digest, and writes them to `data/models/` under the repository root. The CPU ONNX Runtime in `requirements-detection.txt` runs inference locally. Older installations can use the OpenCV fallback. The model card lists Apache-2.0 and the exported model metadata lists AGPL-3.0. The setup script fetches the weights separately. [Pinned model release](https://huggingface.co/ECE-Software/t1-weapon-fp32/tree/c7a093b53e59ce25abac9d35aa4fc1122915832f)

Open a live Tapo camera with **Weapon check on**. Place the untagged toy in view. When the model finds a gun-shaped object, the preview shows **Possible weapon · review**. The cue applies to the whole scene, including objects on a table. It works with person labels and room access checks switched off.

For the specific bubble gun, place reference photos in the optional `bubble toy/` folder at the repository root. The camera compares the current view with those photos locally. The more specific **Bubble gun · Photo match** takes precedence when both checks match. Each new local reading streams directly to the dashboard. On the supplied photos, the general detector flagged the two side views and missed the front and top views.

The reference matcher recognized all four enrolled views and 16 resized, rotated test images placed on another background. It also rejected the 22 control images tested. With each angle withheld in turn, it recognized two of the four at 1280 pixels. Include reference photos from the front, top and both sides. In a live TC41 test, the local match was intermittent. OpenAI identified the bubble gun in one snapshot and returned broader toy or gun-shaped labels in others.

The local model flagged two cap-pistol photos in a small test. It missed the colorful water and foam blasters and produced no cue for a power drill or hair dryer. Appearance alone can match a toy replica, a real firearm, or a similar-looking object. Try the actual toy at the intended camera distance and compare it with an empty table and everyday lookalikes. Click **Weapon check on** to pause this check.

### OpenAI snapshot review

Install `python -m pip install -r requirements-scene-review.txt` in the backend environment. In **Camera settings**, select **Send snapshots to OpenAI** for the chosen camera. If prompted, enter your OpenAI API key on localhost and select **Save API key**. The backend uses the same session or encrypted storage as the camera. You can also configure `OPENAI_API_KEY` in the project’s `.env` file.

The camera sends one snapshot when the person count increases, a new gun-like shape appears, or a change in the scene settles. An unchanged view sends no further images. The default eight-second interval limits routine and repeated object uploads. A newly detected object can capture its original frame immediately after a routine snapshot. If a review is in flight, the backend retains one priority snapshot. An explicit operator capture has first priority. A weaker local match can trigger snapshot review without displaying a weapon cue. In a test, both a bubble gun and a household drill fell into that range. These thresholds are in `config/settings.yaml`. Use `OPENAI_SCENE_MODEL` to override the cloud model.

The timestamped **OpenAI** row in **Camera settings** lists reported items such as a Squid Game-style mask, badge, bubble gun, toy-like gun, or gun-shaped object. These labels describe the reviewed image. If an object was already on the table when you enabled review, select **Check this frame**. The button captures the current frame immediately and shows its timestamp while the cloud review runs. Select **Stop OpenAI snapshots** to stop sending new images. The dashboard starts in local-only mode. Changing cameras or reloading the page clears cloud opt-in.

**Pulse** in **Camera settings** opts the selected camera into faster review with one switch. It captures the first changed frame, uses a two-second interval for routine scene changes and requests priority processing for the configured model. A steady scene generates no additional uploads. If the provider explicitly rejects the tier parameter, the client uses standard processing. Turning Pulse off restores the previous review setting. **Stop OpenAI snapshots** returns to local-only operation. A submitted request may finish. The backend can submit a queued browser snapshot only while its original opt-in session is polling. [OpenAI processing tiers](https://openai.com/api-fast-mode/)

### Room access and optional prop tag

In **Camera settings**, enable **YOLO** and **Room access** for the camera pointed at the entrance. The browser remembers which cameras use room access. Its entire view represents the restricted room. **Print badges and tag** opens a printable sheet. Wear one badge at chest height and face it toward the camera. [Open the marker sheet on localhost](http://localhost:5173/camera-markers.html)

Staff badge **8** is cleared for this room. Visitor badge **9** has lobby clearance only. A missing badge or one that could belong to either of two people leaves access **unverified**. The normal view shows **No room clearance** for a wrong-zone badge and **Unregistered badge** for an unknown badge. Cleared, missing and ambiguous badges produce no access alert. **Development overlay** also shows the separate printed prop tag. [Doorway camera walkthrough](docs/demo-script.md#fixed-camera-doorway-check)

### Taking the cameras out

The laptop and cameras need to reach each other on a local network. They can use different Wi-Fi bands on the same LAN. A phone hotspot works if both the laptop and cameras join it and it allows devices to talk to each other. The TC41 needs 2.4 GHz. Switch the camera's network in the Tapo app if **Network Connection → Switch Wi-Fi** is available on its firmware. After moving, edit the saved IP if it changed. [Tapo Wi-Fi switching guide](https://tapo.com/en/faqs/how-to-switch-wi-fi-for-tapo-camera-in-the-tapo-app) · [TC41 specifications](https://static.tp-link.com/upload/product-overview/2024/202405/20240522/TC41%201.0_Datasheet.pdf#page=5)

For repeated trips, put the laptop and cameras on a travel router's Wi-Fi. Set up its 2.4 GHz network and reserve an IP for each camera once. The cameras can use the same Wi-Fi and IPs at each venue, with the phone hotspot supplying internet to the router if needed. Local video can run on the router's LAN without internet.

For three drone laptops, connect each laptop's built-in Wi-Fi or Ethernet to that router and use one USB Wi-Fi adapter per laptop for its assigned drone. In direct mode, the Tello uses its RMTT network; each mini drone has its own Wi-Fi network. Keep the router LAN on a separate subnet from all drone networks. Give the two fixed cameras access to the router LAN and run their video processing on one laptop. This topology also works with USB Ethernet adapters: cable those to LAN ports and use built-in Wi-Fi for the drones.

Local RTSP video and installed local models work with the router WAN unplugged. A phone USB internet tether to the laptop making cloud requests can supply internet for that laptop. For internet on all three laptops, give the router a supported internet uplink. The KY UFO viewer runs on localhost on its assigned laptop. One dashboard for all three laptops would need a separate network service.

For positioning, mount both cameras with overlapping views from different angles. Keep pan, tilt and zoom fixed after calibration. Give each drone a distinct visible marker, calibrate both cameras against the same measured reference, and check estimates against known positions and timestamp differences before using them. A lost marker or excessive timing difference should yield an unknown position.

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
