# KY UFO camera on Windows

The phone app showed video while connected to `FLOW-UFO-303570`. The iPhone reported its address as `192.168.1.100` and the drone gateway as `192.168.1.1`. On December 4, the Windows viewer decoded video from this aircraft at `rtsp://192.168.1.1:7070/webcam`. Returning to the home network put the viewer back into its waiting state. [OpenIPC camera compatibility notes](https://github.com/OpenIPC/decoder/blob/v2/docs/toys.md#ky-ufo-rtsp-toys)

1. While online, start the viewer from the repository root in PowerShell. It uses the project backend environment with the camera dependencies installed.

   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m scripts.ky_ufo_viewer
   ```

2. Open [the laptop camera viewer](http://127.0.0.1:5174). Close KY UFO on the phone and disconnect the phone from the drone so it releases the stream.
3. Keep the powered drone on a stable surface and join `FLOW-UFO-303570` from Windows. With a single Wi-Fi adapter, internet access through the home Wi-Fi pauses. The viewer runs locally. An active Ethernet internet connection lets the laptop stay online during the test.
4. The page updates automatically. If it displays a picture, move an object in front of the camera to verify live video. If it reports a stream error, note the message. Reconnect Windows to the original Wi-Fi when finished. Ctrl+C in the viewer terminal stops the server.

The viewer reads camera video and sends the camera keepalive. Flight controls remain in the vendor app or physical controller. The Tello and Tapo use separate connections.

### Laptop controller

Open **Flight controls** below the video to check keyboard or on-screen inputs. WASD controls forward, back and sideways input. The up and down arrows control throttle, and the left and right arrows control yaw. Release the controls to return them to neutral. This input test works offline with the aircraft powered off.

Laptop video has been verified on this aircraft. The viewer listens for controller status replies on its existing camera keepalive socket. With the aircraft on the ground, connect Windows to the drone Wi-Fi and leave it there for 20 seconds. The controller result appears below the controls and remains available at `/status` after returning to the usual Wi-Fi, until the viewer process restarts. A reported family narrows the choice of protocol. Actual landing and link-loss behavior still require separate verification. [TurboDrone variant identification](https://github.com/marshallrichards/turbodrone/blob/master/docs/research/cooingdv.md#variant-detection)

On December 4, this aircraft repeatedly reported **GL, ID 101** during video. The Windows keyboard client from TurboDrone commit `2c09cf864e7c26d2f5e674a11d3d87cc308c3a83` passed its CLI startup/help check. An offline check with sockets mocked confirmed that its GL encoder emits the same command for Takeoff and Land, and a distinct command for Emergency Stop. The upstream CLI exposes no emergency-stop key. In the first propeller-free hardware check the terminal completed the start/cutoff sequence and the operator observed no shaft movement. Two fresh ID 101 replies confirmed communication before the start packet. There was no acknowledgement of motor execution. That first test sent one start and waited silently before cutoff. The operator confirmed that the phone's on-screen Flight mode moved the aircraft and reported that the picture appeared in Camera mode. [Tested upstream revision](https://github.com/marshallrichards/turbodrone/tree/2c09cf864e7c26d2f5e674a11d3d87cc308c3a83)

### Propeller-free motor check

Use the pinned TurboDrone checkout above in a sibling directory named `turbodrone`. With all four propellers removed, power the aircraft on and join its Wi-Fi. From the `backend` directory run `.\.venv\Scripts\python.exe -m scripts.ky_ufo_bench`. The interactive terminal waits for the operator to type `PULSE`. It checks the Wi-Fi route, temporarily releases the laptop camera connection, and checks for fresh controller ID 101. Using the upstream 20 Hz cadence, it sends centered controls for half a second, one start frame, and centered controls until the cutoff a quarter second later. The viewer resumes after the check. UDP delivery and the physical response require visual verification. Switch off the drone if a shaft keeps spinning. Power off before refitting propellers.
