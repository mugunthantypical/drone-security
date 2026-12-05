# Camera-first demo integration plan

Reviewed the merged `trulysarvind` tree at `f9a5000` against [the demo checklist](../DEMO-TODO.md). The first milestone is a complete doorway encounter while the patrol is idle. A presenter should be able to show what the camera saw, why the system acted, and what reached the operator.

## Build the doorway sequence first

| Integration | Current implementation | Change and acceptance check |
| --- | --- | --- |
| Observe the doorway | [CameraPreview](../frontend/src/components/CameraPreview.tsx) polls the [detections route](../backend/dronesec/api/camera.py). [CameraDrill](../backend/dronesec/vision/camera_drill.py) associates badges with individual people in a frame and reports the staged prop marker. | Run one observation loop on the backend for the selected camera while the demo is armed. Share its results with every tab. Use fresh frame timestamps to distinguish a person leaving from a stalled stream. Verify the demo continues when the Cameras panel is closed. |
| Manage one encounter | The detector has arrival-count history. Badge results use a frame-local person index. The [voice rehearsal](../frontend/src/components/CameraVoice.tsx) starts in a browser and has its own playback window. | Start with one actor. Assign an encounter ID and a backend deadline. A valid staff badge gives one routine notice. A missing, ambiguous or wrong-zone badge keeps the encounter unverified and starts one badge request and a 20-second countdown. Check that the spoken cue actually asks for the badge. A brief missed frame retains the encounter. Sustained absence closes it. A second tab reads the same deadline. |
| Resolve competing outcomes | The drill exposes badge status and prop visibility. The voice rehearsal also has a separate appearance-based toy trigger. | Use the designated printed prop marker for the checklist trial. While the encounter is pending, a marked prop opens one staged alert immediately and consumes the deadline. With no prop, a valid badge before expiry clears the encounter. Otherwise expiry opens one incident. Define the tie rule for simultaneous inputs and test it. Repeated frames cannot replay a completed action. |
| Store the incident and report delivery | [IncidentManager](../backend/dronesec/incidents/manager.py) accepts a mission ID and risk assessment, sends notifications, then saves the incident. It records the names of successful channels. The [alarm](../backend/dronesec/notify/base.py) uses a terminal bell for incident severity. | Give camera incidents a camera ID, encounter ID, location, time, reason and evidence. Persist once before network delivery. Use the existing incident feed for dashboard updates. Record each channel’s outcome, including disabled or failed. Keep routine notices separate from alarms and route the rehearsal to the team test chat. Verify the alarm is audible on the presentation laptop and the message is visible on the recipient phone. Label any authority escalation as simulated. |
| Show the outcome and feedback | The dashboard already has incident cards, feedback and a [next-patrol plan](../frontend/src/components/PlanTable.tsx). The [adapter](../backend/dronesec/adapt/feedback.py) applies feedback using the incident’s checkpoint ID. | Show status, remaining seconds and final outcome beside the camera preview. If the fixed camera represents the server-room door, configure its location as CP-B and retain its separate camera ID. Capture CP-B scan seconds before confirming the incident, then show the new plan and feedback reason. With a fresh demo policy, CP-B should increase once and CP-A should stay unchanged. |

## Prove the sequence before rehearsal

Extend the [drill tests](../backend/tests/test_camera_drill.py) with a controllable clock and recorded or synthetic observations. Keep the existing [simulator feedback test](../backend/tests/test_mission_sim.py) as the reference for checkpoint adaptation.

| Trial | Expected visible outcome |
| --- | --- |
| Empty doorway, then staff badge 8 | No event while empty. One routine entry notice when the actor arrives. |
| Visitor badge 9, then staff badge 8 at second 19 | The visitor stays unverified in the server room. The valid badge clears its wearer. No timeout alarm. |
| Actor stays for 20 seconds | One incident, one alarm sequence and one test notification. Evidence opens from the incident card. |
| Designated prop during countdown | Immediate staged incident. Waiting past the original deadline produces no second alarm. |
| Actor leaves, next actor arrives | The first session closes after the absence tolerance. The next actor gets a fresh deadline. Refreshing or opening a second tab duplicates no actions. |
| Telegram unavailable | Local incident and evidence remain accessible. The dashboard shows the delivery outcome. Reconnecting cannot create another incident for the same encounter. |

## Complete the remaining demo segments

1. **Camera coverage.** Track sustained lens obstruction separately from loss of fresh frames. Show one incident per outage and a recovery event. Give the operator a secondary-view action with a clearly labelled replay or simulated inspection. Carry its source ID into a new badge check. The checked-in [mission](../config/missions/demo_patrol.yaml) already identifies the server-room door as CP-B.
2. **Four-minute rehearsal.** Update the [patrol-first script](demo-script.md) to lead with the fixed camera, timeout, phone delivery and confirmation. Show the resulting CP-B scan-time change and a routine authorized entry. Add the secondary view if time permits. Keep Scenario 3 as an operator-acknowledged recorded sighting.
3. **Venue and submission.** Print the [markers](../frontend/public/camera-markers.html), check the detector and speaker from the actor’s position, and rehearse twice on the venue network. Record one uninterrupted run and retain a labelled local replay. Verify the submission link and recording, then add the concrete integration or debugging result to the [contribution log](codex-log.md).
