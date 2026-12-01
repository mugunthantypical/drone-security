# Demo script (target: 4 minutes)

**0:00 Problem (20 s).** Guards can't watch every corner; CCTV is fixed; patrols are
repetitive and don't learn. We built a patrol agent that runs on its own, within hard
safety limits, and gets better with feedback.

**0:20 Start (10 s).** Operator presses *Start patrol*. From here, no laptop clicks until feedback.

**0:30 Lobby, CP-A (30 s).** Actor without a badge stands in the lobby. Dashboard: observation
only. Line: "Being a person isn't suspicious. It logs it and moves on."

**1:00 Server room, CP-B (60 s).** Staff actor with badge #8 passes, no alert (show the
-45 "authorized" factor). Second actor with no badge walks in. Warning → incident.
Alarm sounds, phone buzzes with Telegram, drone hovers in WAIT_FOR_OPERATOR.
Show the explanation: every point of the score has a reason.

**2:00 Loading bay, CP-C (40 s).** Actor lingers. Observation becomes a warning after
about 9 seconds of dwell, and the agent extends its own scan time.

**2:40 Return + land (15 s).** Automatic.

**2:55 Adapt (45 s).** Operator presses Confirm on the CP-B incident and False alarm on
CP-C. The "Next patrol plan" table changes: CP-B scans longer, CP-C threshold raised.
Line: "That's the adaptive part. Bounded, logged, explainable. No retraining needed."

**3:40 Safety + Codex (20 s).** One slide: the AI never touches the motors; SafetyGuard
validates every command; E-STOP. And what Codex built.

Fallbacks: see ROADMAP.md "Fallback ladder". Keep a sim-mode tab ready.
