# Codex usage log

"Use of Codex" is one of the six judging criteria. Log real contributions as they happen;
it becomes a slide.

| Date | Who | Task given to Codex | What it produced / fixed | Kept? |
|---|---|---|---|---|
| 2026-12-04 | Arvind | Simplify camera login across teammates’ laptops | Replaced OS keyring setup with session logins and optional passphrase-encrypted storage | Yes |
| 2026-12-03 | Arvind | Test spoken entry and bubble-gun warnings | Two prerecorded OpenAI announcements, a one-shot local toy trigger, laptop playback and an authenticated TC41 speaker option | Yes |
| 2026-12-03 | Arvind | View the Tapo TC41 on localhost | Local RTSP-to-MJPEG preview and Camera Account setup in the dashboard | Yes |
| 2026-12-03 | Arvind | Reduce preview latency | Single-threaded TC41 decoding and immediate delivery of fresh frames | Yes |
| 2026-12-03 | Arvind | Reuse the fast preview across Tapo cameras | Camera source interface, Tapo RTSP adapter, README setup, and agent skill | Yes |
| 2026-12-03 | Arvind | Set up and manage more Tapo cameras | Nearby discovery, camera status icons, saved credentials, reconnects, and portable Wi-Fi setup | Yes |
| 2026-12-03 | Arvind | Label people in live Tapo video with YOLO | Local YOLO inference and confidence boxes alongside the low-latency camera preview | Yes |
| 2026-12-03 | Arvind | Fix intermittent person labels and stage a restricted-room drill | Reproduced a missed close-up, tuned YOLO on both screenshots, and added same-frame badge checks and a tagged toy-prop cue to the fixed camera preview | Yes |
| 2026-12-03 | Arvind | Recognize untagged objects in the Tapo view | Compared local appearance models on toy and household photos, added a local review cue and optional event-triggered OpenAI snapshot labels | Yes |
| 2026-12-03 | Arvind | Recognize a particular bubble gun from different views | Matched four local reference photos, checked real OpenAI responses, and verified both recognition paths on the physical TC41 feed | Yes |
| 2026-12-03 | Arvind | Speed up camera alerts, simplify the live view and control the TC41 | Streamed local object cues, captured priority snapshots, added a development overlay and verified four local pan/tilt steps with position readback | Yes |
| 2026-12-03 | Arvind | Add an independent aesthetic overlay and an optional faster review switch | Local arrival labels, object and access cues, session-scoped Pulse processing and tests for timing, opt-in and provider fallback | Yes |
| 2026-12-04 | Codex | Report possible firearm sightings at an entrance and alert staff | Added same-frame local monitoring, snapshot reports, operator review and role-based Telegram delivery for security and the manager | Yes |
| 2026-12-04 | Bella | Separate surveillance, agent decisions and drone operations | Added three navigable dashboard views, equipment artwork, auditable detection rules and staff delivery, operator-reported gunfire and a site-configured police dialer | Yes |
| 2026-12-04 | Bella | Show actual camera and drone incidents in Agent decisions | Filtered the dashboard by recorded camera source, removed canned decision text and kept historical reports available through the API | Yes |
| 2026-12-04 | Bella | Apply the supplied DroneSec design to the live dashboard | Used the supplied logo and monochrome layouts for surveillance, incident review and the patrol route schematic | Yes |
| 2026-12-04 | Bella | Give the camera the Surveillance workspace | Moved the live counters to Agent decisions and added camera status and incident overlays to the fullscreen viewer | Yes |
| 2026-12-05 | Bella | Split the camera workspace into a controller and live view | Added a collapsible left-hand pan and tilt pad with preview switches beside the camera picture, including in fullscreen | Yes |
| 2026-12-05 | Bella | Lower the camera directional pad | Centered the pad in the left controller panel with a small downward offset | Yes |
| 2026-12-05 | Bella | Show live camera and physical controller feedback | Added measured camera pan and tilt, directional changes, and a read-only stick display for controllers connected to the computer. Covered camera readback and concurrent manual steps with backend tests. | Yes |

Good Codex tasks for this repo (each has a test to verify it):
- Implement `/api/video.mjpg` from `perception.snapshot()` and a `<VideoPanel>` component
- Telegram inline Confirm/False-alarm buttons + `getUpdates` polling → `Adapter.apply`
- Replay-mode test using a short recorded clip
- ESP32 adapter once `docs/hardware/esp32.md` is filled in
- Seed script for a week of incident history
