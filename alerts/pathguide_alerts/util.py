"""Small helpers: logging, time and map formatting."""

import time
from datetime import datetime
from pathlib import Path

# The alerts/ folder (one level above this package): default home of caregivers.json.
HERE = Path(__file__).resolve().parent.parent


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def now_str(ts=None):
    return datetime.fromtimestamp(ts or time.time()).strftime("%I:%M %p").lstrip("0")


def ago(ts):
    s = int(time.time() - ts)
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60} min ago"
    return f"{s // 3600} h {s % 3600 // 60} min ago"


def maps_link(lat, lon):
    return f"https://maps.google.com/?q={lat:.6f},{lon:.6f}"
