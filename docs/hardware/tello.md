# DJI Tello notes (primary platform)

## Facts we rely on (Tello SDK 2.0)
- Laptop joins the `TELLO-XXXXXX` Wi-Fi (2.4 GHz). Commands UDP 8889, state UDP 8890, video UDP 11111.
- `command` enters SDK mode. Moves 20-500 cm, rotation 1-360°. We cap at 100 cm / 180° in `SafetyGuard`.
- `emergency` stops motors immediately. `land` lands in place.
- VPS (downward camera + ToF) holds position. Weak on dark, glossy or plain floors.
- No GPS, no absolute position: we dead-reckon and return by inverting our moves.
- Video 720p H.264 → `djitellopy.get_frame_read()`. Expect ~200-400 ms latency.
- Auto-lands after ~15 s without a command. Battery ~10-13 min flight.

## Bring-up order
1. Props off: `python -c "from djitellopy import Tello; t=Tello(); t.connect(); print(t.get_battery())"`
2. Video: `streamon`, show frames with OpenCV, check colour order (RGB vs BGR)
3. Props on, guards on: takeoff → hover 30 s → land. Note drift.
4. Each mission leg alone, then the full `demo_patrol` with vision off
5. Vision on. Measure processed FPS.

## Results log
| Date | Test | Result | Notes |
|---|---|---|---|
| | | | |

## Internet while on Tello Wi-Fi
The Tello Wi-Fi has no internet. Options: phone USB tethering (simplest), USB Wi-Fi
dongle, or Ethernet. Make sure the default route goes via the internet interface while
192.168.10.0/24 goes via the Tello interface.
