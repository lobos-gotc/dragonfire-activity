"""python -m capture <command>

    nightly [--close-after]     MuMu -> Dragonfire -> Member List -> snapshot -> encrypted site data
    read --port 26944 [--top]   read a Member List that is already open
    publish                     re-encrypt local/snapshots.json into data.json and push
"""

import argparse
import sys
from datetime import datetime


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="capture")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("nightly")
    p.add_argument("--instance", type=int, default=10, help="MuMu instance (10 = 6 Lobos Tablet)")
    p.add_argument("--alliance", default="MUTINEERS")
    p.add_argument("--notes", default="")
    p.add_argument("--close-after", action="store_true", help="close the instance if it was closed before")
    p.add_argument("--no-push", action="store_true")
    p = sub.add_parser("read")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--alliance", default="MUTINEERS")
    p.add_argument("--top", action="store_true", help="scroll the list to the top first")
    p = sub.add_parser("publish")
    p.add_argument("--no-push", action="store_true")
    args = ap.parse_args(argv)

    from .publish import publish
    try:
        if args.cmd == "nightly":
            from .nightly import nightly
            nightly(args.instance, args.alliance, args.notes, args.close_after, log)
        elif args.cmd == "read":
            from .device import Device, Ocr
            from .roster import capture, save_snapshot, scroll_to_top
            device = Device(args.port)
            if not device.connect():
                log(f"could not connect to port {args.port}")
                return 2
            device.screenshot()
            if args.top:
                scroll_to_top(device)
            snap = save_snapshot(capture(device, Ocr(), log=log), args.alliance)
            log(f"saved {snap['date']}: {len(snap['players'])} members")
        if args.cmd != "read":
            publish(push=not args.no_push, log=log)
        return 0
    except Exception as e:
        log(f"{args.cmd} failed: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
