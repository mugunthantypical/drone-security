# KY UFO flight test log

This log covers the original KY UFO, `FLOW-UFO-303570`, using the standalone Windows keyboard controller. Each entry pairs the operator's observation with the adjustment and its result. The [setup and key guide](ky-ufo.md) has the current controls.

## December 4, 2026 · From video to motor response

| Operator observation | Controller adjustment | Result |
| --- | --- | --- |
| The laptop had video and a GL 101 heartbeat, but the first motor checks produced no visible shaft movement. | Matched the phone's neutral packet format, including the fixed-height flag and checksum. Added a continuous stick stream and handed the video feed to the standalone controller during a session. | Packet format and connectivity verified. Motor response remained unverified at this stage. |
| A keyboard session ended with a neutral packet showing, making it hard to see what had been sent. | Kept the last command visible, reported why the session ended, and made the controller restartable from the same window. | The operator confirmed motor response using **G**, followed promptly by **T** after calibration. |
| Initial flight felt unstable. **L** responded and **Esc** cut motor power. A gradual descent control was missing. | Made each held stick input ramp up in four-unit steps. Added **V** as a hold-to-descend input with pitch, roll, and yaw centered. | A separate descent input was available. A soft touchdown remained unverified. |

## December 5, 2026 · Calibrating keyboard strength

| Operator observation | Controller adjustment | Result |
| --- | --- | --- |
| All four arrows moved the drone, with **↑/↓** moving it forward and backward. **W/S**, **A/D**, and **V** had no visible effect. The handheld controller could turn the drone in place. | Captured the iPhone app's joystick traffic over USB. The phone used the same throttle and yaw fields and flags as the laptop, but reached 0 and 255. Increased the laptop's throttle and yaw range from 109–146 to 89–164 around neutral 128. Kept the ramp. | The operator confirmed **W** climbs and **S** descends at the wider range. **A/D** at this setting still needs its own check. |
| **W/S** were much stronger, but the arrows felt weak. **V** was inconclusive. | Increased arrow pitch and roll from 109–146 to 97–156. Kept the throttle range unchanged and verified that holding **V** alone produces the same packets as holding **S** alone. | The operator described **W/S** as excellent and the arrow speed as good. Holding **V** now produces a slow descent. |
| After touching the floor during a **V** descent, the drone rose again. The operator reported two trials and suspected a downward sensor. | Reviewed the underside photo and the control path. The openings visible on the underside do not establish the sensor type or its role. **V** sends downward throttle while held and returns to neutral on release. It receives no touchdown feedback. An intermediate version allowed an explicit **L** request during a **V** descent. | The handoff was tested at packet level only. The cause of the rise is unverified. |
| The operator later reported that pressing **L** at low altitude was followed by a sudden climb, forward movement and a crash. | Withdrew the **L** landing guidance and disabled that action in the standalone controller. The key now displays a status message. **G** and **T** retain the ground startup sequence. | The earlier report that **L** responded does not verify a safe landing. The cause of the crash and a reliable laptop soft landing remain unresolved. |
| During a long **V** hold, the drone slowed, rose as it approached the floor, then descended fully. The operator identifies a downward sensor and attributes this first rise to its response near the floor. The drone started rising again when **V** was released after touchdown. | Confirmed that the laptop requests downward throttle throughout the hold. We are tracking the first rise as a possible onboard response to the downward sensor. The controller cannot read that sensor. The ground cutoff sequence addresses the later release: keep **V** held and press **Space** once the aircraft is visibly settled. | The first rise occurred with continued downward input. The second coincided with a return to neutral. The sensor's exact behavior and the ground cutoff sequence still need verification on the aircraft. |

## Next landing evidence

**Latest touchdown test, December 5, 2026.** The operator reported a shorter rise near the floor. After the aircraft was fully down, they released **V**. Three rotors spun lightly, the X-marked rotor at the top right of the supplied photo stayed still, and the aircraft stayed on the floor. **Space** stopped the three spinning rotors. This confirms the cutoff after release in this trial. It leaves the held-V cutoff sequence untested on the aircraft.

The stopped rotor was observed at low throttle on the floor. Its cause is open. With power off and the battery disconnected, check that the marked propeller clears its guard and turns freely compared with the other three. Resolve any binding or damage and verify that all four motors respond before another takeoff.

Keep the aircraft powered off and inspect it for crash damage before any further flight. For the next comparison, establish how the stock KY UFO app requests a landing independently of the laptop controller. Record the selected app control and its transmitted packets separately from any observed touchdown and motor stop. [GL control format and shared action](https://github.com/marshallrichards/turbodrone/blob/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83/docs/research/cooingdv.md#gl--extended-flight-packet)
