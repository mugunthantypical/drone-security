# Sea X Codex demo checklist · 5 December 2026

The current demo brief starts with the fixed IP camera. The branch already has a camera dashboard, person and ArUco badge detection, a marked-prop drill, Tapo voice clips, incident storage, Telegram support and an adaptive patrol simulator. The patrol-first rehearsal script predates the brief. This checklist is based on source and flight-log review. Test results, venue connectivity and phone delivery still need a fresh run.

## P0 · Get one complete incident working

- [ ] **Establish a baseline on the presentation laptop.** From backend run `pytest -q` and `python -m dronesec sim --scenario full_demo`. From frontend run `npm ci` and `npm run build`. Start the API and dashboard. Record actual passes and blockers.
- [ ] **Set up the fixed-camera station.** Connect the Tapo feed, print the configured staff and prop markers, and check the preview, speaker and marker visibility from the actor's position. Save a short replay in the same lighting.
- [ ] **Rehearse an authorized entry.** Have the actor present a registered badge. Verify the dashboard logs the entry and the operator receives the routine notice once.
- [ ] **Close the missing-badge loop.** Keep the status *unverified*. Prompt once, show the 20-second countdown and cancel it when a valid badge appears. Run a second trial with the actor remaining unverified through timeout. Expect one alarm, one incident and one test notification to the designated person in charge. Verify the policy for an actor leaving during the countdown.
- [ ] **Exercise the staged prop alert.** Show the designated marked toy prop during the countdown. Verify immediate escalation and suppression of the later timeout alert. Use team-controlled recipients and simulate any authority notification. Check which channels actually delivered before marking this done.

## P1 · Show camera coverage and adaptation

- [ ] **Rehearse camera tampering.** Cover the lens, uncover it, then disconnect the stream in a separate run. Show whether the camera is obscured, offline or restored. Repeated frames from one outage should produce one incident.
- [ ] **Demonstrate the second viewpoint.** Let the operator start the existing simulated inspection of the fixed camera area and switch the dashboard to the secondary feed or labelled replay. Re-run the badge check there. Keep aircraft movement independent of detections. The KY UFO flight log documents manual trials and unresolved forward-motion variability. Select live hardware only after a repeatable rehearsal.
- [ ] **Make the adaptive result visible.** Record checkpoint scan time before feedback, confirm an incident, then show the next patrol's changed scan time and matching adaptation log. Use the existing simulator so this demonstration works independently of aircraft availability.

## P2 · Rehearse and submit

- [ ] **Timebox Scenario 3 as an observation-only stretch goal.** Use recorded drone footage and an on-screen incident for operator acknowledgement. Keep it separate from aircraft control.
- [ ] **Update the four-minute demo script.** Lead with the fixed camera, run the missing-badge case, show feedback changing the next patrol, then use the remaining time for the secondary viewpoint. Label live, replay and simulated segments.
- [ ] **Rehearse on the venue network.** Verify the camera, dashboard, speaker and recipient phone together. Record one complete run and keep a local replay ready if the network drops.
- [ ] **Prepare the submission.** Update the Codex contribution log with a concrete build or debugging example. Verify the repository link, demo recording and short description. The team roadmap targets 4:15 pm MYT for the official 4:30 pm submission. Round-one judging starts at 4:35 pm.

## Implementation order for the camera-first demo

Start with tickets 1–4. They produce a complete demo even with the aircraft on the table. The simulator's `full_demo` exercises a different path, so a green simulator run is only the baseline.

| Order | Work in the repo | Acceptance check |
| --- | --- | --- |
| 1 · Camera and fixtures | Use `frontend/public/camera-markers.html` for staff badge 8, visitor badge 9 and the separate prop marker. Load the person detector on the presentation laptop before rehearsal. Record short doorway clips with the actors' consent. | With the patrol idle, the Cameras panel shows a fresh frame and distinguishes staff, wrong-zone visitor and missing badge. An empty room produces no entry. |
| 2 · Doorway session | Build on `vision/camera_drill.py` and `api/camera.py`. The current results describe individual frames, and the speaker test starts on a button press. Give the backend one active session per doorway encounter and a 20-second deadline. Start with one actor at a time. Publish session changes to the dashboard and play the badge prompt once. | Badge 8 clears only its wearer. Badge 9 cannot clear the server room. Showing badge 8 at 19 seconds cancels the alarm. Leaving closes the encounter after a short absence tolerance. Refreshing the tab or opening a second tab leaves the same deadline in force. |
| 3 · Incident and delivery | Connect timeout and designated prop events to the existing incident store, evidence and notifiers in `incidents/manager.py` and `runtime.py`. Give fixed-camera events a source independent of an active patrol. Route routine authorized-entry notices separately from alarms. Use a team test chat for the security/PIC roles and label the authority escalation as simulated. | At timeout, the operator sees one incident with camera, time, reason and evidence, hears one alarm and receives one test message. A prop marker shown before timeout triggers the staged alert immediately and suppresses the pending alarm. Loss of internet leaves a local record and a visible delivery result. |
| 4 · Prove the complete path | Add instant-clock tests beside `backend/tests/test_camera_drill.py` for cancellation, timeout and prop precedence, including repeated detections. Then run the same cases through the dashboard with the camera, speaker and phone. | Record test results and one uninterrupted run. A second actor can trigger a new incident. The previous actor’s countdown and acknowledgement do not carry over. |
| 5 · Tamper and second viewpoint | Distinguish persistent lens cover from a disconnected feed. Add a dashboard action to inspect the affected location with a labelled secondary feed or replay. The only checked-in mission is `config/missions/demo_patrol.yaml`; a camera-area simulation needs its own configured inspection or explicit replay handoff. | Cover, uncover and disconnect the camera in separate trials. Each outage opens once and shows recovery. After the operator selects the second viewpoint, a new badge event records that source. |
| 6 · Adaptation and stretch footage | Use the patrol simulator’s existing feedback path to show a checkpoint’s scan duration before confirmation and on the next plan. If time remains, stage Scenario 3 with recorded footage, an on-screen sighting and operator acknowledgement. | Judges can identify the checkpoint, the operator decision and the resulting duration. Label the recorded sighting and simulated response on screen. |

**Demo cut line.** If tickets 1–4 pass, lead with an actor approaching the camera, the spoken request, the countdown and the incident reaching the operator. Run an authorized entry immediately afterward to show that the system resets. If ticket 5 is unfinished at feature freeze, show the recorded secondary view as a replay. Keep the existing patrol simulator ready for the adaptation segment. Rehearse twice from a fresh dashboard and time both runs against the four-minute team script.
