# Roadmap

**Event:** Sat 5 Dec 2026. Hacking 10:00 → submission 16:30 → round one judging 16:35 →
top-5 finals 19:00. That is **6.5 hours of build time**, so the risky work (hardware
bring-up, model downloads, Wi-Fi setup) has to be de-risked before the day.

**Judging:** problem/solution fit · build quality ("we judge the product, not the pitch") ·
originality · real-world value · alignment with *Autonomous & Adaptive AI* · depth of Codex use.

> ⚠️ **Confirm with the organisers first:** the participant pack doesn't say whether code
> written before 10:00 on the day is allowed. If it isn't, treat this repo as the
> spec + plan, and rebuild it with Codex on the day (AGENTS.md and the docs are written
> so Codex can do that quickly). Either way, hardware tests and recorded footage are prep.

## Status today (Tue 1 Dec)

Done in this scaffold:
- ✅ Full sim pipeline: patrol → detect → verify badge → score → warn/incident → evidence → notify → operator wait → return → land
- ✅ Adaptive loop: feedback changes next mission's plan (bounded and logged)
- ✅ SafetyGuard + watchdog (battery RTB/land, link loss, path budget, altitude, E-STOP)
- ✅ FastAPI REST + WebSocket, SQLite, Telegram notifier, optional LLM summary
- ✅ Dashboard skeleton (status, controls, adaptive plan, incidents with Confirm / False alarm, live log)
- ✅ 28 pytest tests, all green
- 🟡 Vision pipeline (YOLO + ByteTrack + ArUco) and Tello adapter written but **not yet run on hardware**
- ⬜ ESP32 adapter: stub only, waiting on the manual

## Phases

Each phase has an exit test. Don't start the next phase on hardware until the exit test passes.

### Phase 1: Software simulation (done; harden Tue 1 Dec)
- [x] Sim drone, scripted scenarios, risk engine, incidents, adaptation, API, dashboard
- [ ] Everyone runs `pytest` and `python -m dronesec adapt-demo` on their own laptop
- [ ] Create Telegram bot, put token + chat id in `.env`, see a real alert on a phone
- **Exit:** sim mission from the dashboard → Telegram alert → Confirm → next plan shows CP-B longer

### Phase 1b: Real perception on recorded video (Wed 2 Dec)
- [ ] `pip install -r requirements-hw.txt`; pre-download `yolo11n.pt` (no venue downloads)
- [ ] Print badges 7, 8, 13 and checkpoints 40-42 (`python -m dronesec markers --ids 7 8 13 40 41 42`), A5 size or bigger
- [ ] Record 3-4 clips with a phone *and* the Tello camera: walk in with/without badge, linger
- [ ] Run `serve --mode replay` on clips; tune `vision.confidence`, badge-in-bbox association
- [ ] Add `/api/video.mjpg` with annotated frames, show it in the dashboard video panel
- **Exit:** replay of a clip produces the same incident types as the sim scenarios

### Phase 2: DJI Tello integration (Wed 2 → Thu 3 Dec)
- [ ] Bench (props off): connect, battery, state stream, video, `emergency` command
- [ ] Wi-Fi plan: laptop on Tello AP + second interface for internet (phone USB tether)
- [ ] Hover test with prop guards: takeoff → hover 30s → land; measure drift on the venue-like floor
- [ ] Fly `demo_patrol.yaml` with vision off; measure return-to-base error; shorten moves if needed
- [ ] Turn vision on during scans; check frame rate with YOLO on the laptop (target ≥8 FPS processed)
- [ ] Test watchdog for real: unplug Wi-Fi mid-hover (Tello auto-lands after ~15s with no commands), low battery RTB
- **Exit:** 3 consecutive clean patrols with an actor triggering scenario 1

### Phase 3: ESP32 drone (timeboxed: 2 hours on Thu 3 Dec, then go/no-go)
- [ ] Fill in `docs/hardware/esp32.md` from the kit manual: firmware, protocol, camera, sensors, position hold
- [ ] If it's ESP-Drone/CRTP: bench telemetry over UDP; takeoff → hover → land only
- **Go:** it hovers stably → show it as "second adapter, same agent" (takeoff/hover/land) in the pitch
- **No-go:** keep it on the table as hardware-agnostic evidence; Tello flies the demo. Most likely outcome without optical flow / position hold.

### Phase 4: Autonomous agent hardening (Thu 3 Dec, finish on the day)
- [x] State machine, planner, risk engine, incident handling, safety conditions
- [ ] Telegram inline **Confirm / False alarm** buttons (feedback from the guard's phone)
- [ ] Optional: enable LLM incident summary (`llm.enabled`) if internet is reliable
- [ ] Optional: Twilio voice call for `incident` severity (only if everything else is done)
- **Exit:** a full patrol needs zero laptop clicks after "Start patrol" except feedback

### Phase 5: Adaptive intelligence (mostly done; polish Fri 4 Dec)
- [x] Feedback storage, bounded priority / threshold changes, adaptation log, plan view
- [ ] Dashboard: highlight what changed between mission N and N+1 (before/after column)
- [ ] Seed script: a "week of history" so the demo can show a learned map without 20 flights
- **Exit:** in front of a stranger, mission 2 visibly behaves differently because of feedback on mission 1

### Phase 6: Demo preparation (Fri 4 Dec)
- [ ] Full dress rehearsal ×3 using `docs/demo-script.md`, timed
- [ ] Record a backup video of a perfect live run
- [ ] Battery plan: ≥3 charged Tello batteries, one per rehearsal + demo + spare
- [ ] Slides: problem, architecture diagram, safety layering, adaptation before/after, Codex usage
- [ ] Codex log: keep a running list in `docs/codex-log.md` of what Codex built/debugged (judged!)

## Event day plan (Sat 5 Dec)

| Time | Goal |
|---|---|
| 07:45-10:00 | Set up, Wi-Fi + Codex activation, tape out demo area, charge batteries, sim smoke test |
| 10:00-12:00 | Venue bring-up: Tello patrol in the real space, retune move lengths and vision threshold for venue lighting |
| 12:00-14:00 | Highest-value open item from Phase 4/5 (Telegram buttons, before/after view) |
| 14:00-15:30 | Integration runs, fix only what breaks. **Feature freeze 15:30.** |
| 15:30-16:15 | Two rehearsals, prepare submission (repo, video, description) |
| 16:15 | **Submit** (15 min buffer before 16:30) |
| 16:35 | Round one: live demo, sim fallback ready in a second browser tab |
| 19:00 | Finals (if top 5): same demo, fresh battery |

## Fallback ladder (decide in seconds, not minutes)

1. Live Tello patrol + live vision
2. Tello on the table, `replay` mode on a recorded clip (real CV, no flight)
3. `sim` mode on the dashboard (full agent + adaptation, scripted perception)
4. Backup video

## Risks

| Risk | Mitigation |
|---|---|
| Pre-built code not allowed | Ask organisers now; repo doubles as spec for a Codex rebuild |
| Crowded 2.4 GHz at the venue (Tello video lag, dropped commands) | Laptop within 3 m of the area, short moves, test in the room at 10:00 |
| No internet while on Tello Wi-Fi | Second interface (phone USB tether); console + alarm still work offline |
| Tello drift / poor VPS (dark or shiny floor) | Bring a patterned mat; fly at 80 cm; short legs |
| YOLO too slow on laptop CPU | `yolo11n`, `imgsz 416`, process every 3rd frame |
| Badge not detected at distance | Large A5 badges, matte paper, fly closer at scans |
| ESP32 eats time | Hard 2-hour timebox, Tello is the demo platform |
| Battery | 3+ batteries, preflight refuses <40% |
