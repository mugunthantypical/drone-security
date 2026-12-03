# DJI Tello notes (primary platform)

## RoboMaster TT with the ESP32 expansion kit

Charge with the aircraft powered off. Unplug the expansion cable from the aircraft and connect a Micro USB charger to the aircraft port. A full charge takes about 90 minutes. For networking, disconnect the charger, reconnect the expansion cable to the aircraft, and run on battery. DJI rates flight time at about 8 minutes with the kit and 13 minutes without. Ground setup time depends on temperature and battery condition. If the aircraft gets hot or shuts down while idle, power off and let it cool. The controller can be powered separately for programming. [DJI user manual, battery and expansion kit sections](https://dl.djicdn.com/downloads/RoboMaster%20TT/RoboMaster_TT_Tello_Talent_User_Manual_en.pdf)

### One-time setup on the ground

These steps assume the stock TT expansion firmware. Keep this file open offline. Use the same router LAN as the laptop and Tapo camera. If possible, connect the laptop to a LAN port on that router by Ethernet before changing Wi-Fi. Internet and chat can then continue over Ethernet if that router has internet. With one wireless connection, expect chat to pause until step 4.

1. From the repository root, run `python backend/scripts/tt_network.py --help` before disconnecting. On macOS use `python3` for each command. The script needs no packages. Have the router's Wi-Fi name and password ready. A regular 2.4 GHz WPA2-Personal network with client isolation off is a straightforward choice.
2. With the expansion cable attached, put the ESP32 slide switch in **direct connection** mode, power on the grounded TT and join **RMTT-xxxxxx** from the laptop. Accept the no-internet connection. If unsure of the switch orientation, use the mode diagram on printed page 15 of the DJI manual. The appearance of the RMTT network identifies direct mode.
3. Run `python backend/scripts/tt_network.py --join-router`. It checks the SDK connection, prints the battery percentage, then prompts privately for the router password. Add `--show-password` to see and edit the password as you type or paste it. DJI's `ap` command normally acknowledges and reboots the drone. If the command times out after entering credentials, continue to step 4 and check the client list first.
4. Move the ESP32 slide switch to **router/station** mode and leave it there. Reconnect the laptop to the original router Wi-Fi or Ethernet. Look in the router's connected devices or DHCP leases for the TT's assigned IPv4 address. Compare the client list with the drone off and on if its name is unclear.
5. Run `python backend/scripts/tt_network.py --host 192.168.0.123`, replacing the example with that assigned address. A battery percentage confirms SDK communication over the shared LAN. Reserve the address in DHCP if you want it stable. If the TT never appears, return the switch to direct mode, reconnect to RMTT and repeat from step 3.

Use the standalone battery check for this first session. The current dashboard Tello adapter still constructs its client with the default direct-mode address. Editing the YAML host alone does not enable router-mode patrols. [DJI SDK 3.0 networking commands](https://dl.djicdn.com/downloads/RoboMaster%20TT/Tello_SDK_3.0_User_Guide_en.pdf)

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
| 2026-12-04 | Direct Wi-Fi (Mobile switch) | Confirmed | With the extension cable unplugged, the aircraft advertised a TELLO network. With it attached, the RMTT network appeared. The laptop read 52% battery at 192.168.10.1. The phone later showed live video, IMU normal and aircraft firmware 02.05.01.06. The phone's 192.168.10.2 address belonged to the phone. |
| 2026-12-04 | Router setup | Command accepted, LAN connection unverified | Earlier entries were declined without a specific cause. Visible password entry helped check the input. After switching to Router, the direct SSID disappeared. The laptop on 2.4 GHz WPA2-Personal Wi-Fi received neither a battery reply nor telemetry. Router admin access was unavailable. |
| 2026-12-04 | Paused for charging | App reported low battery | Resume with the charged battery, extension cable connected, switch on Router and laptop on the same router Wi-Fi. Check for a LAN battery reply first. Direct communication and video have already been verified. |

## Internet while on Tello Wi-Fi
The Tello Wi-Fi has no internet. Options: phone USB tethering (simplest), USB Wi-Fi
dongle, or Ethernet. Make sure the default route goes via the internet interface while
192.168.10.0/24 goes via the Tello interface.
