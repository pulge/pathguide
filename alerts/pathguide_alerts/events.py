"""In-memory event log for the guardian app (docs/PROTOCOL.md section 6.3). No database."""

import time
from collections import deque

SEVERITY = {
    "sos": "critical",
    "sos_ack": "info",
    "offline": "warning",
    "online": "info",
    "low_battery": "warning",
    "hazard": "warning",
    "route_departure": "warning",
}


class EventLog:
    """Keeps the newest `limit` events. Not thread-safe: the bot calls it under its own lock."""

    def __init__(self, limit=200):
        self.items = deque(maxlen=limit)
        self.seq = 0

    def add(self, etype, lat, lon, battery, detail=None):
        self.seq += 1
        ts = int(time.time() * 1000)
        # Zero-padded so ids sort as text, and still increase after a bot restart (time first).
        event = {"v": 1, "id": f"{ts:013d}-{self.seq:06d}", "ts": ts, "type": etype,
                 "severity": SEVERITY[etype], "lat": lat, "lon": lon, "battery": battery,
                 "detail": detail or {}, "ack": None}
        self.items.append(event)
        return event

    def get(self, event_id):
        return next((e for e in self.items if e["id"] == event_id), None)

    def since(self, since_id, limit=50):
        """Events newer than since_id, oldest first. With no id: the latest `limit` events."""
        if not since_id:
            return list(self.items)[-limit:]
        return [e for e in self.items if e["id"] > since_id][:limit]
