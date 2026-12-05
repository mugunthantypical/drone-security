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

**Touchdown test, December 5, 2026.** The operator reported a shorter rise near the floor. After the aircraft was fully down, they released **V**. Three rotors spun lightly, the X-marked rotor at the top right of the supplied photo stayed still, and the aircraft stayed on the floor. **Space** stopped the three spinning rotors.

**Follow-up.** The operator confirmed that all four motors spin. Why one was stationary at floor idle is still open. The operator also confirmed that pressing **Space** while still holding **V** stopped the motors cleanly when the aircraft was down.

**Full-battery repeat.** With **V** held, the aircraft rose twice near the floor before settling. All four rotors turned slowly on the floor. After **V** was released, all four continued turning for a few seconds before the same marked rotor gradually stopped. This reproduced the idle asymmetry with a full battery and confirmed that the marked motor can turn at floor idle before slowing to a stop. Releasing **V** sends centered sticks with fixed-height mode still set. The laptop sends gyro correction only on **G** and receives no individual motor speeds or height readings. Neither the flight controller's exact corrections nor the cause of the repeated idle asymmetry is established.

The held-V cutoff completes this manual descent sequence. Automatic touchdown detection and a dedicated laptop landing command remain unverified. [GL control format and shared action](https://github.com/marshallrichards/turbodrone/blob/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83/docs/research/cooingdv.md#gl--extended-flight-packet)

## Initial steering settings for testing

At the start of these tests, the standalone controller sent 78–174 for manual yaw (**A/D**) and 82 for centered descent (**V**). Ordinary throttle (**W/S**) reached 164/89, and the arrows reached 97–156. Inputs ramp by four units per 50 ms frame. **Q/E** replay independently measured left and right yaw durations, which the operator reads from the window after an **A** or **D** hold. There is no heading feedback. For cutoff after a manual descent, keep **V** held and press **Space** only once the aircraft is visibly down and settled. [Measuring and using timed turns](ky-ufo.md#measuring-left-and-right-turns)

## December 5, 2026 · Measuring approximate quarter turns

| Trial | Battery condition | A, left | D, right |
| --- | --- | ---: | ---: |
| 1 | Unrecorded | 1,454 ms | 1,844 ms |
| 2 | Fully charged, reported by operator | 1,750 ms | 1,906 ms |

The operator judged 1,750 ms a good starting estimate at full charge and reported weaker flight behavior as the battery runs down. The screenshots show hold durations. The angle in each trial was judged by the operator rather than measured by the controller. Set the provisional full-battery replay values to **Q = 1,750 ms** and **E = 1,906 ms** for the local session. These are the second trial's readings. The first trial has no recorded battery condition.

The operator reported that the subsequent timed-turn test felt good. No separate left or right angle errors were measured. During directional testing, forward movement with **↑** felt weak and backward movement with **↓** was satisfactory. Increased forward pitch from 156 to 168 at the existing four-unit ramp. Backward pitch targets 97, and roll spans 97–156. The aircraft's forward response at 168 still needs a flight check.

Repeat left and right turns from the same heading at a steady hover. Record short, about 90°, or too far for each replay. For a refined timing estimate, collect independent A and D holds that each reached about 90°, group them by battery condition, then average each direction separately. The laptop has no battery or heading telemetry for this aircraft, so it cannot compensate automatically as charge falls.

## December 5, 2026 · Sustained forward input

The operator reported good initial forward speed at the new **↑** setting. While still holding the key, the aircraft then seemed to resist forward movement. After release, it appeared to adjust itself.

An offline 201-frame replay reached pitch 168 on frame ten and held it until key release, which sent neutral 128. Added a **TX pitch** readout showing the last pitch value the laptop sent successfully. This exposes the input without increasing pitch or changing the flight controls. The aircraft's response during the reported slowdown and whether it received every frame remain unverified.

The operator repeated the test and saw **TX pitch** start at 128, reach 168, and stay at 168 while the aircraft slowed. This verifies the laptop's command output during the symptom. The next comparison is to hold **↑** in opposite headings over the same clear area, at a similar height and charge, and see whether the slowdown follows time from keypress or the aircraft's location. No further pitch increase was made.

**Quick reversals in a clear path.** The operator repeated the sequence about three times. The initial forward motion slowed partway, the first backward motion went farther, and after a quick switch back to forward, the aircraft went farther forward but slowed partway on the next backward pass. An offline reversal replay always targeted 168 forward and 97 backward, with one centered frame at the direction change, then the normal ramp. It showed no history-dependent change in the commanded limits. Compare equal holds beginning from a settled hover before attempting another change in pitch strength.

## Forward-distance trials

Record one row per **↑** hold, starting from a settled hover at a similar height and charge. Take the start and end readings directly below the same point on the aircraft at keypress and release. The optional **M** mark is the time when the operator first noticed a slowdown. Leave that cell blank for an unmarked trial. Forward distance is the end tape reading minus the start reading. [Tape setup and timing instructions](ky-ufo.md#measuring-forward-distance)

| Trial | Battery condition | Time to slowdown mark (s) | Full ↑ hold (s) | Start (cm) | End (cm) | Forward distance (cm) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Unknown | | 6.26 | | | About 100, operator estimate |
| 2 | | | | | | |
| 3 | | | | | | |

In trial 1 the operator reported difficulty controlling the drone and poor forward response while holding **↑**. The controller showed a 6.26-second hold. The Tapo live view was checked afterward, so the flight path and displacement could not be measured from it. The run is excluded from the 2 m calibration.

## Latched manual descent

The operator requested a descent that continues after releasing the key. Tapping **Y** latches the same downward input as held **V** and overrides other motion. The window displays the active latch. Once the aircraft is visibly settled on the floor, **Space** requests motor cutoff and ends the session. The operator judges touchdown. The controller uses neither a preset height nor a timer for this descent. A fresh session begins with the latch cleared. The operator confirmed **Y** worked well on the aircraft on December 5. Descent timing by height remains deferred. [Descent and cutoff controls](ky-ufo.md#motor-cutoff-after-a-manual-descent)
