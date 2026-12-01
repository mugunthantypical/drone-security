"""CLI.

  python -m dronesec sim --scenario intrusion        headless sim mission, prints events
  python -m dronesec adapt-demo                      two missions with feedback in between
  python -m dronesec serve [--mode sim|tello|replay] API + WebSocket for the dashboard
  python -m dronesec markers --ids 7 8 13 40 41 42   printable ArUco badges/checkpoints
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from .models import Feedback, FeedbackVerdict


def _print_event(e) -> None:
    d = e.data
    if e.type == "state":
        print(f"  [state] {d['from']:>20} -> {d['to']:<20} {d['reason']}")
    elif e.type == "incident":
        print(f"  [INCIDENT] {d['id']} {d['severity'].upper()} {d['type']} score={d['score']} -> {d['notified']}")
    elif e.type == "adaptation":
        print(f"  [adapt] {d['checkpoint_id']}.{d['field']}: {d['old']} -> {d['new']} ({d['reason']})")
    elif e.type == "log":
        print(f"  [log] {d['msg']}")


async def _run(args, scenario: str) -> dict:
    from .runtime import build
    rt = build({"mode": "sim", "time_scale": args.speed}, scenario=scenario)
    rt.bus.subscribe(_print_event)
    print(f"\n=== mission '{rt.settings['mission']}' / scenario '{scenario}' ===")
    for p in rt.agent.planner.plan(rt.mission()):
        print(f"  plan {p.cp.id}: {p.why}")
    summary = await rt.agent.run_mission(rt.mission())
    print(f"=== outcome: {summary['outcome']}; incidents: {summary['incidents']}; "
          f"observations: {summary['observations']} ===")
    return {"rt": rt, "summary": summary}


async def _adapt_demo(args) -> None:
    first = await _run(args, "intrusion")
    rt = first["rt"]
    print("\n--- operator confirms every incident from mission 1 ---")
    for inc_id in first["summary"]["incidents"]:
        for c in rt.adapter.apply(Feedback(incident_id=inc_id, verdict=FeedbackVerdict.CONFIRMED)):
            print(f"  [adapt] {c.checkpoint_id}.{c.field}: {c.old} -> {c.new} ({c.reason})")
    await _run(args, "quiet")
    print("\nNote how CP-B's scan time grew in the second plan. Reset with: rm data/dronesec.db")


def main() -> None:
    ap = argparse.ArgumentParser(prog="dronesec")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sim")
    p.add_argument("--scenario", default="full_demo")
    p.add_argument("--speed", type=float, default=0, help="0 = instant, 1 = real time")
    p = sub.add_parser("adapt-demo")
    p.add_argument("--speed", type=float, default=0)
    p = sub.add_parser("serve")
    p.add_argument("--mode", default=None)
    p.add_argument("--scenario", default=None)
    p.add_argument("--video", default=None, help="replay: path to .mp4, or 0 for webcam")
    p = sub.add_parser("markers")
    p.add_argument("--ids", type=int, nargs="+", required=True)
    p.add_argument("--out", default="data/markers")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    if args.cmd == "sim":
        asyncio.run(_run(args, args.scenario))
    elif args.cmd == "adapt-demo":
        asyncio.run(_adapt_demo(args))
    elif args.cmd == "serve":
        import os

        import uvicorn
        if args.mode:
            os.environ["DRONESEC_MODE"] = args.mode
        if args.scenario:
            os.environ["DRONESEC_SCENARIO"] = args.scenario
        if args.video:
            os.environ["DRONESEC_VIDEO"] = args.video
        from .api.app import create_app
        from .config import load_settings
        api = load_settings()["api"]
        logging.getLogger("dronesec").setLevel(logging.INFO)
        uvicorn.run(create_app(), host=api["host"], port=api["port"])
    elif args.cmd == "markers":
        from .config import resolve_path
        from .vision.markers import generate
        for path in generate(args.ids, resolve_path(args.out)):
            print(path)


if __name__ == "__main__":
    main()
