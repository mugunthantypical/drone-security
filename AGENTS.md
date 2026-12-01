# AGENTS.md: working rules for Codex and humans

Codex reads this file. Keep it short and true.

## Project
Autonomous security patrol drone. Python backend in `backend/dronesec`, React dashboard in
`frontend/`, all tunables in `config/`. Read `ARCHITECTURE.md` before structural changes.

## Commands
- Tests: `cd backend && pytest -q` (must stay green, no hardware needed)
- Sim run: `cd backend && python -m dronesec sim --scenario full_demo`
- API: `cd backend && python -m dronesec serve`
- Dashboard: `cd frontend && npm run dev` / type-check + build: `npm run build`

## Hard rules (safety)
1. Perception, risk, incidents, notifications and any LLM code must **never** call
   `DroneAdapter` methods. Only `agent/agent.py` flies, and only via `_fly()` which goes
   through `SafetyGuard`.
2. Never add a motor command derived from a detection (no following, no pursuit).
3. Don't loosen limits in `config/settings.yaml -> safety` without a team decision.
4. Hardware imports (`cv2`, `ultralytics`, `djitellopy`, `openai`) stay lazy, inside the
   function or class that needs them, so sim mode and tests run without them.
5. A missing badge is `unverified`, never "unauthorized" or "threat". No face recognition.

## Conventions
- Shared types live in `backend/dronesec/models.py`; mirror changes in `frontend/src/lib/types.ts`.
- New tunable → `config/settings.yaml`, not a constant in code.
- New behaviour → a test in `backend/tests/` using the `make_rt` fixture (instant clock).
- Adaptation changes must be bounded (see `adapt:` config) and logged as `Adaptation`.
- Async everywhere in the agent; wrap blocking SDK calls with `asyncio.to_thread`.
- Log any meaningful Codex contribution in `docs/codex-log.md` (it is a judging criterion).
