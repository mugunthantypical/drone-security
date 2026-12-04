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
| After touching the floor during a **V** descent, the drone rose again. The operator reported two trials and suspected a downward sensor. | Reviewed the underside photo and the control path. The photo shows small downward-facing openings that could be part of a sensor assembly. Its type and role are unconfirmed. **V** sends downward throttle while held and returns to neutral on release. It receives no touchdown feedback. Updated the controller so an explicit **L** press during a **V** descent sends the existing landing request and suppresses the held **V** until it is released. | The throttle and arrow tuning stay at the flight-tested settings. The new **V → L** handoff has packet-level coverage. Touchdown and whether the drone stays down still need a flight check. |

## Next touchdown check

From a low, clear hover, hold **V** briefly and press **L** once while the drone is still visibly airborne. Record whether **V** was still held, whether the controller showed the landing request, and whether the drone stayed down after touching the floor. That comparison can show how the aircraft handles its landing request. It cannot identify the sensor or establish why the earlier rise happened. [GL control format and shared action](https://github.com/marshallrichards/turbodrone/blob/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83/docs/research/cooingdv.md#gl--extended-flight-packet)
