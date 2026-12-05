# Codex usage log

"Use of Codex" is one of the six judging criteria. Log real contributions as they happen;
it becomes a slide.

| Date | Who | Task given to Codex | What it produced / fixed | Kept? |
|---|---|---|---|---|
| 2026-12-04 | Arvind | Prepare TT router setup before losing Wi-Fi | Added offline ESP32 switch and charging instructions plus a grounded SDK battery and router setup utility | Yes |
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

Recorded the December 4 Tello hardware results and the outstanding router-mode check in [the setup log](hardware/tello.md#results-log).

Added a [Windows camera viewer for the KY UFO mini drone](hardware/ky-ufo.md). The laptop decoded a frame during a physical connection test and returned to its waiting state when Windows rejoined the home Wi-Fi.

Added browser-only keyboard and on-screen input checks to the KY UFO viewer. Documented the three-laptop LAN layout and the proposed two-camera positioning setup in the README.

Added read-only KY UFO controller identification using status replies to the existing video keepalive.

Added an operator-triggered propeller-free KY UFO motor check and verified the GL encoder and cutoff sequence offline.

After the operator observed no motor movement, updated the GL 101 bench check to pause the camera client and use the upstream control cadence. Verified that the running viewer pauses and resumes. The operator observed no shaft movement on this second one-key check either.

Compared the failed laptop check with the working iPhone gesture and added a propeller-free, press-and-hold Up-arrow throttle check. The operator reported that switching on the handheld radio prevented phone control and that the half-second laptop test produced no movement.

Added continuous manual stick input to the KY UFO localhost viewer. Verified sustained holds, combined axes, release, and connection loss with a simulated drone link. The viewer retains the sender’s frame count and last movement keys so the next physical test can be diagnosed.

The Windows viewer received video and GL ID 101 but recorded no browser manual session during the reported attempt. Added a read-only browser connection check and made the preview and active control states visible above the video. Verified the connection check and preview button feedback in the operator’s actual viewer tab.

Traced 299 movement packets from the real keyboard session. Matched the GL fixed-height flag and checksum to the published FLOW-UFO client and added byte-for-byte tests. On the secured aircraft, the repeated ten-packet low-throttle test produced no visible shaft movement. The camera resumed after the check.

Saved the KY UFO handoff after the final iPhone trace. USB was still connected, the drone Wi-Fi was absent from the Windows scan, and the trace captured no stick changes after the restart.

Added a standalone KY UFO keyboard controller with a GL packet encoder, a 20 Hz neutral and stick loop, an adapter and heartbeat check, and the existing RTSP feed. Compared both proposed protocols with the phone trace. Tests verify the observed neutral packet and checksum, key mappings, cutoff, and shared camera lease.

The operator confirmed a motor response from the standalone KY UFO keyboard controller by pressing G, then T promptly after the gyro sequence. Recorded the working sequence in the hardware guide.

After the operator reported abrupt KY UFO stick response, added a short input ramp and a hold-to-descend key that centers pitch, roll and yaw. Packet tests cover the ramp, reversal, release and descent axis values.

On December 5, a USB trace of the KY UFO iPhone app showed throttle and yaw reaching 0 and 255 with neutral at 128. Pitch and roll stayed centered during the isolated left-stick samples, and the GL flags stayed at `00 02`. The standalone laptop controller now uses 89–164 for throttle and yaw, including the descent key. The operator confirmed that W climbs and S descends. The response to V and to A/D at this range remains unconfirmed.

The operator reported weak arrow-key movement at 109–146. Increased the standalone controller's pitch and roll range to 97–156. The existing ramp reaches the new arrow limits within eight frames. Physical response at the new arrow range is unverified.

The operator confirmed the revised W/S and arrow speed and observed slow V descent followed by a rise after floor contact. An intermediate controller version supported an explicit L request during V descent. Packet tests verified the requested command. The cause of the rise remains unverified. [Flight test log](hardware/ky-ufo-flight-log.md)

The operator later reported a sudden climb, forward movement and a crash after pressing L at low altitude. Disabled the standalone L action and withdrew the previous landing instructions. V continues to request manual descent. The next steps are a powered-off crash inspection and independent evidence of how the stock app handles landing. A reliable soft landing from the laptop remains unverified.

Recorded two distinct rises during manual descent. The first occurred near the floor with V still held. The operator identifies a downward sensor and attributes the first rise to it. The second began on release after the aircraft had descended fully. Keeping V held and pressing Space once the aircraft is visibly settled addresses the second rise by ending the session before the throttle returns to neutral. The grounded cutoff sequence remains unverified on the aircraft.

Recorded a trial in which the aircraft stayed on the floor after V was released and Space stopped the three lightly spinning rotors. The marked fourth rotor stayed still at idle. Its startup response and cause remain unverified.

The operator later confirmed all four motors spin and that **Space** stops the motors cleanly after touchdown while **V** is held. The earlier stopped rotor was seen at floor idle only.

Updated standalone steering to 78–174 for A/D yaw and 82 for V descent. Added Q/E timed turns using independently measured A/D hold durations. A manual direction cancels the turn. The new settings await an aircraft check, and the controller receives no heading measurements. [Keyboard controls and timing instructions](hardware/ky-ufo.md#standalone-keyboard-controller-with-camera)

The operator reported that the timed-turn test felt good and that backward flight responded well. Forward pitch at 156 felt weak. Raised the forward target to 168, reached in ten 50 ms frames from neutral. The new forward response awaits a flight check. No per-direction angular error was measured.

The operator deferred the tape-measure trials and requested single-key manual descent. Added a displayed **Y** latch for the same downward input as held **V**, with **Space** ending the session after the operator observes the aircraft settled on the floor. The operator subsequently confirmed **Y** worked well on the aircraft.

Added **Start camera** and **Stop camera** to the standalone KY UFO window so operators can use the camera with motor controls inactive. The optional **YOLO people** checkbox uses the Tapo detector on the newest frame and displays boxes alongside the live video. Verified both panes on the live camera and confirmed that stopping returned the stream to the browser. The model detected three people in a sample image. [YOLO preview setup](hardware/ky-ufo.md#showing-people-in-the-camera-preview)

Added **Rotate view** to turn the standalone live and YOLO pictures together in quarter turns. The operator's sideways-camera screenshot informed the 90° clockwise default in `ky_ufo_camera.rotation_degrees`. Confirmed the default on both panes using the live camera and checked all four orientations in the controller tests.

After the laptop restarted, the replacement KY UFO joined as `FLOW-UFO-d4791c`. Added it alongside the original in `ky_ufo_camera.wifi_ssids` so the viewer and controller can use either configured drone. On the replacement, localhost decoded live video and the connection check received GL 101. The operator reported completing the keyboard and camera feed tests.

Good Codex tasks for this repo (each has a test to verify it):
- Implement `/api/video.mjpg` from `perception.snapshot()` and a `<VideoPanel>` component
- Telegram inline Confirm/False-alarm buttons + `getUpdates` polling → `Adapter.apply`
- Replay-mode test using a short recorded clip
- ESP32 adapter once `docs/hardware/esp32.md` is filled in
- Seed script for a week of incident history
