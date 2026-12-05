# KY UFO camera on Windows

See the [flight test log](ky-ufo-flight-log.md) for the operator's observations, the changes made after each test, and the results.

## Standalone keyboard controller with camera

**After the crash, keep the drone powered off for inspection.** The operator reported that pressing **L** at low altitude was followed by a sudden climb, forward movement and a crash. An earlier report that **L** worked did not establish a reliable landing. The standalone controller now displays a status message when **L** is pressed and sends no landing action. The cause of the crash and a reliable soft landing remain unverified. Inspect the aircraft before any further flight. The next landing evidence should come from the stock KY UFO app independently of the laptop controller.

On December 4, 2026, the operator got a motor response from the laptop by pressing **G**, then **T** promptly after calibration on the ground. In flight, all four arrow keys produced movement, with **↑/↓** moving the aircraft forward and backward. **Esc** cut motor power.

**Throttle and yaw, December 5, 2026.** The operator previously saw no response to **W/S**, **A/D**, or **V** at laptop stick values of 109–146. A USB recording of the KY UFO iPhone app showed both throttle and yaw reaching 0 and 255 during left-stick input. Neutral was 128. Pitch and roll stayed centered during those samples, and the two GL flag bytes were `00 02`. The operator used both sticks to stabilize the aircraft. The trace also showed separate pitch and roll corrections later in the flight.

The operator confirmed that **W** climbs and **S** descends at the laptop's 89–164 throttle range. A later directional check found that **↓** moved backward as expected, while **↑** felt weak at its target of 156. At the revised target of 168, the operator saw good initial forward speed and then a slowdown while the displayed **TX pitch** held at 168. During a long **V** hold at its earlier setting, the aircraft rose briefly as it approached the floor, then descended fully. The operator identifies a downward sensor and suspects its response near the floor overrode the descent. A second rise began when **V** was released and the laptop returned the throttle to neutral. The laptop cannot read the downward sensor.

Keep one Windows Wi-Fi adapter on `pops` and join the drone on the other. This setup uses **Wi-Fi 2 (Realtek USB)** for `pops` and **Wi-Fi (Intel)** for the drone. The original `FLOW-UFO-303570` and replacement `FLOW-UFO-d4791c` are listed in `ky_ufo_camera.wifi_ssids` in the [camera settings](../../config/settings.yaml). Connect to one configured drone at a time. From the repository root in PowerShell, run:

```powershell
.\backend\.venv\Scripts\python.exe backend/scripts/ky_ufo_controller.py --check
.\backend\.venv\Scripts\python.exe backend/scripts/ky_ufo_controller.py
```

The first command checks the adapter, the Windows route and the GL 101 heartbeat. The second opens the standalone window. Click **Start camera** to view the drone with motor controls inactive. The browser viewer pauses while the standalone window uses its stream. **Stop camera** releases the stream back to the browser.

For a powered bench test with the propellers removed, launch the script with `--live`. Close the iPhone app and switch off the handheld radio. If the camera-only view is running, click **Stop camera**, then **Enable bench controls**. The control session has its own embedded preview and releases the stream when it ends. Add `--no-video` to isolate the control link.

| Key | Standalone controller |
| --- | --- |
| W / S | Throttle up to 164 / down to 89 |
| A / D | Yaw left to 78 / right to 174 |
| Q / E | Replay a measured left / right turn after the G/T startup sequence |
| ↑ / ↓ | Pitch forward to 168 / back to 97 |
| M while holding ↑ | Mark the first visible slowdown for the forward-hold timer |
| ← / → | Roll left to 97 / right to 156 |
| Hold V | Request downward throttle to 82 with pitch, roll and yaw centered |
| Y | Keep the same manual descent active after the key is released |
| G | Request gyro correction on the ground |
| T | Ground startup only. Request takeoff after the gyro sequence finishes |
| L | Disabled. Displays a status message |
| Space / Esc | Request motor cutoff and end the session |

Held inputs move up to four stick units per 50 ms frame. From center, **↑** reaches 168 in ten frames. **↓**, **←**, and **→** reach their limits within eight frames, **W/S** within ten, **V** within twelve and **A/D** within thirteen. **A/D** use 65% of the configured yaw travel. **V** uses 60% of the downward throttle travel. Releasing a manually held input centers its axis on the next frame. The controller has no altitude or touchdown feedback. Physical response at the stronger **V** setting still needs verification.

### Showing people in the camera preview

Click **Start camera**, then select **YOLO people**. The same checkbox works with the embedded camera preview during a control session. It starts off. The live picture stays visible and a second pane shows sampled images with a box around each detected person. Both views use the same drone stream. Detection runs locally on the laptop, independently of the keyboard controls.

If the picture appears sideways, click **Rotate view**. Each click turns the standalone live picture and the YOLO sample by another 90° clockwise. Both panes use the new orientation as their next frames arrive. The keyboard stays available for flight input. The default is 90° clockwise, selected from the operator's screenshot. To change the startup orientation, set `ky_ufo_camera.rotation_degrees` in the [camera settings](../../config/settings.yaml).

The detector uses the Tapo camera's YOLO model and detection settings. This laptop already has the configured weights at `backend/yolo11n.pt`. On another laptop, make the configured weights available locally and use this command from the repository root to install the optional detector dependencies.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-detection.txt
```

The detector samples the newest frame up to about twice per second. A busy detector skips intervening frames, so the boxed image can update more slowly than the live picture. Detection can increase laptop CPU use and battery drain. The laptop rendered both panes from the live drone camera and returned the stream to the browser on stop. The local model detected three people in a sample image. Flight performance and battery runtime with detection enabled remain unmeasured. [Camera detection settings](../../config/settings.yaml)

### Measuring forward distance

1. Lay a tape measure flat along the floor beside a clear, straight flight path. Point the drone parallel to the tape in the direction of increasing readings. Choose one reference point on the drone, such as its nose or center. Use the same point for both readings.
2. Begin in a settled hover. Read the tape position directly below your reference point as you press **↑**. Hold **↑** alone. If you first notice a slowdown, tap **M** while still holding **↑**. **M** records an observation and leaves the flight input unchanged.
3. As you release **↑**, read the tape position directly below the same reference point. The window reports the full forward hold in seconds and the elapsed time to the optional **M** mark. Enter the floor readings in centimeters and subtract the start reading from the end reading to get the forward distance during the hold. If no slowdown was observed, leave the mark time blank.

For repeat trials, use the same lane, heading, approximate hover height and battery condition. The laptop times the forward command and the operator's mark. Judging the slowdown and reading the floor positions both depend on the observer. [Forward-distance trial log](ky-ufo-flight-log.md#forward-distance-trials)

### Measuring left and right turns

Use the window's timing for a manual turn with the current **A/D** settings. If the goal is a quarter turn, compare the aircraft's starting and ending direction against two fixed references at right angles. After releasing **A**, record `Last A hold: … ms` for the observed left turn. Repeat with **D** for the right turn. Each direction accepts its own measured duration from 100 to 5000 ms. A direction with no supplied duration has no timed turn.

Use the recorded timings the next time you launch the controller from PowerShell.

```powershell
$leftTurnMs = Read-Host 'Measured left turn (ms)'
$rightTurnMs = Read-Host 'Measured right turn (ms)'
.\backend\.venv\Scripts\python.exe backend/scripts/ky_ufo_controller.py --live --left-turn-ms $leftTurnMs --right-turn-ms $rightTurnMs
```

After the ground startup sequence, **Q** replays the measured **A** hold and **E** replays the measured **D** hold. Any manual direction input cancels a timed turn. The aircraft supplies no heading feedback, so the same timing can produce a different angle on a later turn.

The operator reported that the timed-turn test felt good. No angle error was recorded for either direction. [Turn timings and observations](ky-ufo-flight-log.md#december-5-2026--measuring-approximate-quarter-turns)

### Motor cutoff after a manual descent

For a hold-to-descend input, hold **V**. For continuous manual descent after the ground startup sequence, tap **Y** once. The window indicates that descent is latched. Downward throttle ramps to 82 and pitch, roll and yaw stay centered, even if another movement key is pressed. Releasing **Y** leaves descent active. The controller has no touchdown sensor reading, altitude target or descent timer.

Keep the aircraft in view. For routine cutoff, wait until you can see it fully resting on the floor and settled, then press **Space** to cut motor power and end the session. When using **V**, keep **V** held through cutoff. **Esc** also requests immediate cutoff in an emergency. Loss of window focus or of the control link still ends the session. Starting a new session clears the descent latch.

The operator confirmed a clean motor stop using held **V** and **Space** after touchdown and later reported that **Y** worked well on the aircraft.

The control thread sends 20 frames per second, including neutral frames between keypresses, plus a separate one-second heartbeat. The console and controller window display a representative packet in hex once per second. A focus loss or stale heartbeat ends the bench session. Successful sends and GL 101 replies establish communication. The operator must verify actual gyro and motor response on the aircraft.

The iPhone and pyDroneWire both show the extended GL packet and heartbeat at `192.168.1.1:7099`, with RTSP at `192.168.1.1:7070/webcam`. The phone's `192.168.169.1:8800` traffic was a native discovery message. A route for that native protocol is detected and reported before the controller sends any GL commands. The LukasMaly example uses a separate `192.168.0.1:40000` format. For gyro correction, this tool uses the documented Android **GL** bit `0x04`. The pyDroneWire example uses `0x80` for its gyro shortcut, so the physical gyro response of this aircraft still needs checking. [pyDroneWire source](https://github.com/hakimjanov/pyDroneWire/blob/main/drone_controller.py) · [KY UFO GL packet research](https://github.com/marshallrichards/turbodrone/blob/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83/docs/research/cooingdv.md#gl--extended-flight-packet) · [LukasMaly controller](https://github.com/LukasMaly/wifi-ufo-drone)

## Paused on December 4, 2026

The Windows viewer had working video before the last restart. The laptop's corrected stick packets still produced no visible shaft movement. The iPhone moved the motors in an earlier test, then stopped responding to stick input before the final restart. After that restart, the iPhone was still connected to Windows over USB, but Windows could no longer see `FLOW-UFO-303570`. The app trace captured no stick changes and has ended.

At that point the trace had only matched the laptop's centered packet. The December 5 trace described above captured the app's left-stick inputs.

The phone app showed video while connected to `FLOW-UFO-303570`. The iPhone reported its address as `192.168.1.100` and the drone gateway as `192.168.1.1`. On December 4, the Windows viewer decoded video from this aircraft at `rtsp://192.168.1.1:7070/webcam`. Returning to the home network put the viewer back into its waiting state. [OpenIPC camera compatibility notes](https://github.com/OpenIPC/decoder/blob/v2/docs/toys.md#ky-ufo-rtsp-toys)

1. While online, start the viewer from the repository root in PowerShell. It uses the project backend environment with the camera dependencies installed.

   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m scripts.ky_ufo_viewer
   ```

2. Open [the laptop camera viewer](http://127.0.0.1:5174). Close KY UFO on the phone and disconnect the phone from the drone so it releases the stream.
3. Keep the powered drone on a stable surface and join its configured Wi-Fi from Windows. With a single Wi-Fi adapter, internet access through the home Wi-Fi pauses. The viewer runs locally. A second adapter or Ethernet internet connection lets the laptop stay online during the test.
4. The page updates automatically. If it displays a picture, move an object in front of the camera to verify live video. If it reports a stream error, note the message. Reconnect Windows to the original Wi-Fi when finished. Ctrl+C in the viewer terminal stops the server.

The viewer reads camera video and sends the camera keepalive. During a manual bench session it pauses video and uses the same Wi-Fi adapter for stick input.

### Browser bench controls

The **Keyboard controls** panel opens above the video in **Preview only**. You can try the key mappings with the aircraft powered off. **Browser connected to laptop controls** verifies the local browser connection using a read-only check. The drone connection is checked separately when you select **Enable manual controls**.

For a physical motor check, power off and remove all four propellers. Place the drone on a table, leave the handheld radio off, close KY UFO on the phone, then power the drone on and connect Windows to `FLOW-UFO-303570`. Tick **Propellers removed · handheld radio off** and click **Enable manual controls**. Wait for **Manual controls active**.

| Hold these keys | Stick input |
|---|---|
| ↑ / ↓ | Throttle up / down |
| W / S | Pitch forward / back |
| A / D | Roll left / right |
| ← / → | Yaw left / right |

Keys and on-screen buttons work individually or together. Each fresh sample is sent at up to 20 Hz while the key is held. Stick travel starts at 25% of the library’s center-to-edge range and can be selected before enabling controls. Releasing all keys sends the bench motor cutoff. Esc, a focus change, or a lost input or drone connection ends the session. Switch off the aircraft if a shaft keeps spinning. This cutoff behavior is for tests with the propellers removed.

**Stick frames sent** counts movement packets sent by Windows. It does not confirm motor execution. After reconnecting to the usual Wi-Fi, `/status` retains the last session’s count, highest throttle value, last movement keys and exit reason until the viewer restarts.

Laptop video has been verified on this aircraft. The viewer listens for controller status replies on its existing camera keepalive socket. With the aircraft on the ground, connect Windows to the drone Wi-Fi and leave it there for 20 seconds. The controller result appears below the controls and remains available at `/status` after returning to the usual Wi-Fi, until the viewer process restarts. A reported family narrows the choice of protocol. Actual landing and link-loss behavior still require separate verification. [TurboDrone variant identification](https://github.com/marshallrichards/turbodrone/blob/master/docs/research/cooingdv.md#variant-detection)

On December 4, this aircraft repeatedly reported **GL, ID 101** during video. The Windows keyboard client from TurboDrone commit `2c09cf864e7c26d2f5e674a11d3d87cc308c3a83` passed its CLI startup/help check. An offline check with sockets mocked confirmed that its GL encoder emits the same command for Takeoff and Land, and a distinct command for Emergency Stop. The upstream CLI exposes no emergency-stop key. In the first propeller-free hardware check the terminal completed the start/cutoff sequence and the operator observed no shaft movement. Two fresh ID 101 replies confirmed communication before the start packet. There was no acknowledgement of motor execution. That first test sent one start and waited silently before cutoff. The operator confirmed that the phone's on-screen Flight mode moved the aircraft and reported that the picture appeared in Camera mode. [Tested upstream revision](https://github.com/marshallrichards/turbodrone/tree/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83)

The second laptop check paused the viewer, received fresh GL 101 replies and sent the one-key command at the normal control cadence. The operator again observed no motor movement. On the iPhone, the working sequence was **Start → Flight mode → move the stick up**. The operator also reported that phone control stopped working when the handheld radio was switched on. The two laptop checks kept throttle centered. The effect of the handheld radio on the laptop has yet to be verified.

### Earlier half-second terminal check

1. With the drone powered off, remove all four propellers. Leave the handheld radio off, close KY UFO on the phone, set the drone on a table and power it on.
2. Join `FLOW-UFO-303570` from Windows. From the `backend` directory run `.\.venv\Scripts\python.exe -m scripts.ky_ufo_bench`.
3. Type `READY` in the terminal. When it reports **GL 101 replied**, briefly hold **↑** in that window and release. The script requests one quarter of the library’s above-center throttle range while the key is held, for at most half a second. The other three axes stay centered. Release, focus loss, or timeout during throttle ends the upward input and triggers cutoff.
4. Watch the shafts and note the terminal's upward-stick frame count. A positive count records what Windows sent. Only visible shaft movement verifies a physical response. If any shaft keeps spinning, switch the drone off. Power off before refitting propellers.

The operator observed no movement during the half-second terminal test. In a subsequent browser test, Windows recorded 299 movement packets across the keys pressed, including an up-arrow throttle value of 146 (center 128). The operator saw no shaft movement. The reported GL 101 heartbeat confirms that the aircraft answered a status request. It provides no acknowledgement for a stick command.

If video and the controller heartbeat both disappear while Wi-Fi still reaches the drone, power the aircraft off for ten seconds and restart it. In the observed session this restored both live video and replies to the controller check. Windows used Wi-Fi for the aircraft and Ethernet for internet throughout.

The laptop encoder now sets the fixed-height flag used in the published FLOW-UFO controller. A propeller-free repeat with this setting sent ten upward-stick packets over half a second at throttle 146, followed by cutoff. The operator still saw no movement. The next comparison is the destination, packet format and timing from the working iPhone **Start → Flight mode → stick up** sequence. [FLOW-UFO control packet reference](https://github.com/hakimjanov/pyDroneWire/blob/main/drone_controller.py) · [TurboDrone GL mode flags](https://github.com/marshallrichards/turbodrone/blob/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83/docs/research/cooingdv.md#implementation-gaps-and-risks)

The iPhone operator confirmed the motors still responded to KY UFO. A USB trace filtered to that app captured ten centered GL stick packets sent to `192.168.1.1:7099`, with a median interval of 99.9 ms. All ten matched the updated laptop neutral packet, including its checksum. The app also repeatedly sent a four-byte discovery message to `192.168.169.1:8800`. These observations establish the neutral format only. The motor-start gesture needs its own sample.
