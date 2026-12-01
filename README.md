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
pytest                                               # 28 tests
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
