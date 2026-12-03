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

## Fixed camera doorway check

Aim the Tapo at the entrance so a person can be seen from the head to below the waist. The whole view represents the restricted server room. In **Cameras**, select the Tapo, open **Camera settings**, turn **YOLO on**, enable **Room access**, then open **Print badges and tag**. Two participants can swap roles using the same badges.

| What to show | What the operator should see |
| --- | --- |
| Enter wearing staff badge **8** at chest height. | With **Aesthetic overlay** on, an arrival cue fades and the view stays clear. Switch on **Development overlay** to inspect the cleared badge. |
| Have the next participant enter with lobby-only badge **9**. | The view shows **No room clearance**. An operator can check whether this visit was expected. |
| Cover the visitor badge so the marker cannot be read. | The normal view clears. With **Development overlay** on, the badge reads **Unverified · no badge**. If the badge overlaps two person boxes, the label reads **Unverified · badge unclear**. |
| With **Weapon check on**, place the untagged toy on the table, then remove it. Repeat with a phone or a hair dryer. | Look for **Possible weapon · review** while the toy is visible. Check whether the same cue appears for the everyday object and whether it clears when the table is empty. |
| Hold up the optional printed prop tag. | In **Development overlay**, **Prop tag visible** confirms that the camera can read the tag. Cover it to clear the cue. |
| Enable **Send snapshots to OpenAI** and introduce a bubble gun, badge, or Squid Game-style mask. For an object already in view, select **Check this frame**. | Watch the timestamped **OpenAI** row inside **Camera settings** and compare the reported objects with the reviewed scene. Select **Stop OpenAI snapshots** when finished. |

Run these checks from the live camera panel with the patrol idle. The badge, prop-tag, and weapon-appearance checks run locally.
