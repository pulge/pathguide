#!/usr/bin/env python3
"""
Fake PathGuide device for demos and testing (no hardware needed).

Walks a short route, sends a heartbeat with GPS + battery every few seconds,
and lets you trigger events from the keyboard:

    s + Enter   press the SOS button
    o + Enter   go offline / come back online (stops heartbeats)
    b + Enter   drop the battery to 15%
    h + Enter   send an obstacle-close hazard (90 cm)
    q + Enter   quit

Usage:
    python fake_device.py --key YOUR_DEVICE_KEY
    python fake_device.py --url http://127.0.0.1:8787/event --key KEY --interval 5
"""

import argparse
import json
import math
import threading
from pathlib import Path
import time
import urllib.error
import urllib.request

# A walking loop that follows real streets (lat, lon). Shared with the guardian app; regenerate it
# with tools/mock-route/fetch_route.py.
ROUTE_FILE = Path(__file__).resolve().parents[1] / "tools" / "mock-route" / "route.json"
ROUTE = [tuple(p) for p in json.loads(ROUTE_FILE.read_text(encoding="utf-8"))["points"]]
WALK_SPEED_MPS = 1.2


def post(url, key, event):
    req = urllib.request.Request(
        url, data=json.dumps(event).encode(),
        headers={"Content-Type": "application/json", "X-Device-Key": key},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except OSError as e:
        return None, {"error": str(e)}


def distance_m(a, b):
    dlat = (b[0] - a[0]) * 111_320
    dlon = (b[1] - a[1]) * 111_320 * math.cos(math.radians(a[0]))
    return math.hypot(dlat, dlon)


class Walker:
    def __init__(self, route):
        self.route, self.seg, self.t = route, 0, 0.0

    def step(self, seconds):
        a, b = self.route[self.seg], self.route[self.seg + 1]
        seg_len = max(distance_m(a, b), 0.1)
        self.t += WALK_SPEED_MPS * seconds / seg_len
        while self.t >= 1:
            self.t -= 1
            self.seg = (self.seg + 1) % (len(self.route) - 1)
        a, b = self.route[self.seg], self.route[self.seg + 1]
        return (a[0] + (b[0] - a[0]) * self.t, a[1] + (b[1] - a[1]) * self.t)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:8787/event")
    p.add_argument("--key", default="", help="must match PATHGUIDE_DEVICE_KEY in .env")
    p.add_argument("--interval", type=float, default=5, help="seconds between heartbeats")
    args = p.parse_args()

    state = {"online": True, "battery": 100.0, "quit": False}
    walker = Walker(ROUTE)
    pos = ROUTE[0]

    def keyboard():
        while not state["quit"]:
            try:
                cmd = input().strip().lower()
            except EOFError:
                return
            if cmd == "s":
                code, body = post(args.url, args.key, {"type": "sos", "lat": pos[0], "lon": pos[1],
                                                       "battery": int(state["battery"]), "source": "mock"})
                print(f"[MOCK MODE] SOS sent -> {code} {body}")
            elif cmd == "h":
                code, body = post(args.url, args.key, {"type": "hazard", "hazard": "obstacle_close",
                                                       "distance_cm": 90, "lat": pos[0], "lon": pos[1],
                                                       "battery": int(state["battery"]), "source": "mock"})
                print(f"[MOCK MODE] hazard sent -> {code} {body}")
            elif cmd == "o":
                state["online"] = not state["online"]
                print("  device is now", "ONLINE" if state["online"] else "OFFLINE (no heartbeats)")
            elif cmd == "b":
                state["battery"] = 15
                print("  battery set to 15%")
            elif cmd == "q":
                state["quit"] = True

    print(f"[MOCK MODE] Fake PathGuide -> {args.url}")
    print("Location source: simulated walking route. Telegram alerts go to paired caregivers.")
    print("Keys: s=SOS  o=toggle offline  b=low battery  h=hazard  q=quit\n")
    threading.Thread(target=keyboard, daemon=True).start()

    while not state["quit"]:
        pos = walker.step(args.interval)
        state["battery"] = max(state["battery"] - 0.05, 1)
        if state["online"]:
            code, body = post(args.url, args.key, {"type": "heartbeat", "lat": round(pos[0], 6),
                                                   "lon": round(pos[1], 6),
                                                   "battery": int(state["battery"]), "source": "mock"})
            mark = "ok" if code == 200 else f"FAILED {code} {body}"
            print(f"[MOCK MODE] heartbeat {pos[0]:.5f},{pos[1]:.5f} batt {int(state['battery'])}% {mark}")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
