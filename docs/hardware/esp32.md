# ESP32 DIY drone: capability sheet (fill from the manual before writing code)

Do not implement `Esp32Drone` beyond the stub until every row is answered.

| Question | Answer | Source (manual page / test) |
|---|---|---|
| Kit name / vendor / board revision | | |
| ESP32 variant (ESP32, S2, S3) | | |
| Firmware (ESP-Drone, custom, MultiWii, Betaflight-like) | | |
| Can we reflash it? Toolchain? | | |
| Control link (Wi-Fi AP / STA, BLE, serial) | | |
| Protocol (CRTP over UDP 2390, MSP, custom app protocol) | | |
| IMU model | | |
| Barometer / ToF / optical flow present? | | |
| Position hold or only attitude stabilisation? | | |
| Camera? Streaming over what? | | |
| Telemetry available (battery, attitude, height) | | |
| Arm / disarm / emergency stop mechanism | | |
| Battery, flight time | | |
| Official phone app? (shows protocol is usable) | | |

## Decision guide
- **ESP-Drone + CRTP**: use `cflib`-style UDP client. Implement connect/telemetry/takeoff/land via
  the high-level commander *only if* the firmware supports it; otherwise thrust setpoints = manual-pilot territory.
- **No position hold**: no autonomous translation. Max scope: takeoff → hover (pilot-assisted) → land,
  or a tethered bench demo of telemetry + E-STOP through the same `DroneAdapter`.
- **No camera**: patrol vision comes from a fixed webcam or the Tello; the ESP32 shows adapter portability only.

Timebox: 2 hours on Thu 3 Dec. Record the go/no-go in ROADMAP.md.
