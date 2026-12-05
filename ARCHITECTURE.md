# Architecture

An autonomous security patrol agent that flies a fixed route, looks for people, decides
whether what it sees matters, raises and escalates incidents, and learns per-checkpoint
priorities from operator feedback. Built to be safe first, explainable second, clever third.

## Defaults chosen (and why)

| Decision | Choice | Why |
|---|---|---|
| Demo platform | **DJI Tello** | Known SDK, built-in video + VPS hover, `djitellopy` works today. |
| ESP32 drone | Phase 3, **off the critical path** | Capabilities unverified (camera, position hold, protocol). Gets its own adapter only after the manual is checked. |
| Guaranteed fallback | **Sim mode** (and replay of recorded video) | The full pipeline runs with no hardware, so the demo cannot be zeroed by a flat battery or bad Wi-Fi. |
| Language | Python 3.10+ backend, TypeScript dashboard | As per the spec. |
| Perception | Ultralytics YOLO (`yolo11n.pt`) + built-in **ByteTrack** | One dependency gives detection *and* tracking; nano model runs on a laptop CPU. |
| Badges / checkpoints | **ArUco** `DICT_4X4_50` (badges 0-39, checkpoints 40-49) | More robust at distance and angle than QR, built into OpenCV contrib. |
| Decision logic | **Deterministic state machine + weighted rules** | Testable, explainable, safe. Judges can see why every alert happened. |
| Adaptation | Bounded per-checkpoint **priority** and **threshold offset** from feedback | Visible improvement across missions, no retraining, can't run away. |
| OpenAI | Optional incident summaries and opt-in fixed-camera snapshot review | The image reviewer returns object labels for the captured frame. Flight remains under the mission agent and its safety guard. |
| Notifications | Console + laptop alarm + **Telegram** | Telegram is free, instant and works on any phone. Twilio voice is a stretch goal. |
| Storage | SQLite + SQLAlchemy, evidence on disk | Zero setup. |

## Layers

```
                 Operator (dashboard / Telegram)
                 start · return · E-STOP · ack · confirm/dismiss
                                │  REST + WebSocket (FastAPI)
┌───────────────────────────────▼──────────────────────────────────────┐
│ SecurityAgent (agent/agent.py)                     deterministic FSM │
│   MissionPlanner ── learned policy ──► scan time, threshold / CP     │
│   Perception ──► TrackObservation ──► RiskEngine ──► RiskAssessment  │
│   IncidentManager ──► evidence, DB, notifiers (console/alarm/TG/LLM) │
│   Adapter (feedback) ──► bounded policy changes + Adaptation log     │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ only mission-file moves, return path, land
┌───────────────────────────────▼──────────────────────────────────────┐
│ SafetyGuard: per-command limits, path budget, altitude ceiling,      │
│ battery RTB / land-now, link timeout, mission timeout, E-STOP latch  │
└───────────────────────────────┬──────────────────────────────────────┘
┌───────────────────────────────▼──────────────────────────────────────┐
│ DroneAdapter: SimDrone │ TelloDrone │ Esp32Drone (stub)              │
└──────────────────────────────────────────────────────────────────────┘
```

**The key safety property:** perception, risk and the LLM produce *assessments*, never
commands. The only motor commands are (1) moves listed in the mission YAML, (2) the
inverse of moves already executed (return to base), (3) takeoff/land/emergency. Every
one passes `SafetyGuard`. No pursuit, ever.

The fixed-camera dashboard exposes `move_camera_view` in the localhost OpenAPI schema. It reads the saved Tapo's ONVIF position and moves one pan or tilt step. An operator can request the same movement through the dashboard or a local agent. [Fixed-camera setup and controls](README.md#camera-preview-and-controls)

## Module map (`backend/dronesec/`)

| Module | Responsibility | Spec section |
|---|---|---|
| `drone/` | `DroneAdapter` ABC, `Command` parsing/inversion, sim/Tello/ESP32 adapters | A |
| `vision/sources.py` | Frames from drone, webcam or recorded file | B |
| `vision/pipeline.py` | YOLO + ByteTrack + ArUco → `TrackObservation` | B, C, D |
| `vision/perception.py` | `Perception` interface + `ScriptedPerception` for sim | C |
| `auth/registry.py` | Badge registry → authorized / unregistered / unverified | D |
| `risk/engine.py` | Weighted scoring, severity, explanation, recommended action | E |
| `agent/state_machine.py` | Legal transitions (illegal ones raise) | F |
| `agent/agent.py` | Mission loop, incident response, operator wait, recovery | F |
| `mission/planner.py` | Applies learned policy to the fixed route | G, K |
| `incidents/manager.py` | Incident IDs, evidence, notify fan-out | H, I |
| `notify/` | Console, alarm, Telegram, optional LLM summary | I |
| `api/app.py` | REST + WebSocket for the dashboard | J |
| `adapt/feedback.py` | Feedback → bounded, logged policy changes | K |
| `safety/guard.py` | Hard limits + watchdog | §9 |
| `storage/db.py` | Missions, incidents, feedback, policies, adaptations | DB |
| `runtime.py` | Builds and wires everything from `config/` | |

## Mission state machine

```
IDLE → PRE_FLIGHT_CHECK ─(fail)→ ABORTED
            │
         TAKEOFF → PATROL ⇄ SCAN → INCIDENT_ASSESSMENT ─warning→ SCAN (scan extended 50%)
                      │       │              │
                      │       │        INCIDENT_RESPONSE → WAIT_FOR_OPERATOR ─ack/timeout→ SCAN
                      ▼       ▼
                RETURN_TO_BASE (patrol done, low battery, operator, mission timeout)
                      ▼
                   LANDING → COMPLETED
Any state ──E-STOP / watchdog──► EMERGENCY      Safety violation ──► LANDING → ABORTED
```

While in `WAIT_FOR_OPERATOR` the drone hovers in place (Tello VPS) for up to
`operator_ack_timeout_s`, then continues the patrol. The incident stays open.

## Risk scoring (defaults in `config/settings.yaml`)

| Factor | Points | Applies when |
|---|---|---|
| person_present | +15 | always |
| confidence | +10 × conf | always |
| restricted_zone | +30 | checkpoint is restricted |
| unverified | +15 | no badge, restricted zone only |
| unregistered_marker | +30 | badge unknown or not cleared for zone |
| authorized | −45 | registered badge cleared for zone |
| dwell | +2/s, cap 25 | not authorized |

Severity: ≥70 incident, ≥40 warning, ≥1 observation. Tracks seen in fewer than 3 frames
are ignored (flicker filter). Per-checkpoint learned `threshold_offset` raises the
incident threshold where the operator keeps dismissing alerts.

Outcomes for the demo scenarios (all covered by tests):

| Scenario | Result |
|---|---|
| No badge, restricted zone (CP-B) | warning → incident in ~1s, alarm, Telegram, hover for ack |
| No badge, lobby (CP-A) | observation only (a person is not a threat) |
| Lingers in watch area (CP-C) | observation → warning after ~9s dwell, scan extended |
| Unregistered badge #13, CP-B | incident `unregistered_badge` |
| Registered staff #8, CP-B | observation, no alert |

## Adaptation

| Feedback | Change (per checkpoint, bounded) |
|---|---|
| Confirmed | priority +0.25 (max 2.0) → scan time = base × priority |
| Dismissed (false alarm) | priority −0.15 (min 0.5), incident threshold +5 (max +15) |

Every change is stored as an `Adaptation` with old/new values and a reason, shown on the
dashboard under "Next patrol plan". One verdict per incident (no double counting).
Policies live in SQLite, so learning survives restarts. `rm data/dronesec.db` resets.

## Run modes

| Mode | Drone | Perception | Use |
|---|---|---|---|
| `sim` | SimDrone | ScriptedPerception (`config/scenarios.yaml`) | dev, tests, guaranteed demo fallback |
| `replay` | SimDrone | Vision pipeline on a recorded `.mp4` / webcam | test real CV without flying |
| `tello` | TelloDrone | Vision pipeline on Tello video | the live demo |
| `esp32` | Esp32Drone (stub) | none yet | Phase 3 |

## API contract

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/status` | state, mode, telemetry, current checkpoint, E-STOP latch |
| POST | `/api/missions/start` | start configured mission |
| POST | `/api/missions/return` | return to base now |
| POST | `/api/estop` / `/api/estop/reset` | cut motors and latch / unlatch |
| GET | `/api/plan` | next mission plan with learned priorities |
| GET | `/api/incidents` | incidents, newest first |
| POST | `/api/incidents/{id}/ack` | acknowledge (releases WAIT_FOR_OPERATOR) |
| POST | `/api/incidents/{id}/feedback` | `{"verdict": "confirmed" \| "dismissed"}` → adaptations |
| GET | `/api/adaptations` | adaptation log |
| GET | `/api/missions` | mission history |
| GET | `/api/evidence/{file}` | snapshot / JSON evidence |
| WS | `/ws` | events: `state`, `telemetry`, `assessment`, `incident`, `adaptation`, `log`, `mission` |

Types are defined once in `backend/dronesec/models.py` and mirrored in
`frontend/src/lib/types.ts`.

## Known limits (be upfront with judges)

* Tello has no absolute position. Return to base = inverse of executed moves; expect
  10-30 cm drift per leg. The demo area should have a landing pad, not a precise spot.
* A blocking Tello move can't be interrupted by `land`; it lands after the move finishes.
  The `emergency` command (motor cut) is immediate.
* Laptop must stay on Tello's Wi-Fi for control, so internet (Telegram, OpenAI) needs a
  second interface: USB Wi-Fi dongle, phone USB tethering, or Ethernet.
