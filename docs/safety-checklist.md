# Flight safety checklist

Print this. One person reads, one person does. Abort on any "no".

## Area
- [ ] Indoor, enclosed, at least 4 × 4 m, ceiling ≥ 2.5 m, no ceiling fans running
- [ ] Floor is matte and patterned (Tello VPS needs texture + light). Use a mat if needed
- [ ] Landing pad marked at base. Spectators behind a taped line ≥ 2 m from the route
- [ ] Actors know: walk in, stand, walk out. Never approach or touch the drone

## Drone
- [ ] Prop guards on, props undamaged, battery ≥ 40% (software enforces this too)
- [ ] Spare charged batteries ready (≥ 3)
- [ ] Bench test after any code change to the adapter: props OFF, connect, telemetry, `emergency`

## Software
- [ ] `pytest` green on this laptop
- [ ] Laptop on TELLO Wi-Fi; internet via second interface; Telegram test message received
- [ ] Mission file is the reviewed one (`config/missions/demo_patrol.yaml`), moves ≤ 100 cm
- [ ] Dashboard open, **E-STOP button visible**, operator's hand near it

## Roles
- **Pilot / safety officer**: owns E-STOP and the Tello app on a phone for manual takeover. Says "abort" and everyone stops.
- **Operator**: dashboard, acknowledges and gives feedback
- **Presenter**: talks, never touches the laptop

## In flight
- E-STOP cuts motors (drone drops). Only use if it's about to hit someone or something.
- "Return to base" for anything else.
- Drone does not respond within 2 s → E-STOP.
- Tello auto-lands if it gets no command for ~15 s.

## Never
- Pursue, follow or approach a person with the drone
- Fly over people
- Loosen `safety:` limits on the day
