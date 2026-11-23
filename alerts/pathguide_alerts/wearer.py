"""One explicitly paired wearer, receiving Telegram Live Location in a private chat.

No device heartbeat lives here. Telegram message timestamps describe the age of a
location update; receiving a delayed update must not make an old position fresh.
"""

import hashlib
import hmac
import math
import secrets
import time


class WearerPhone:
    def __init__(self):
        self.identity = None
        self.pending = None
        self.message_id = 0
        self.last_update = 0
        self.expires = 0
        self.stopped = False

    def restore(self, identity):
        if (isinstance(identity, dict) and str(identity.get("chat_id", "")).isdigit()
                and isinstance(identity.get("name"), str)
                and isinstance(identity.get("paired_at"), (int, float))):
            self.identity = identity

    def issue_code(self):
        code = f"{secrets.randbelow(10 ** 6):06d}"
        self.pending = {"hash": hashlib.sha256(code.encode()).digest(), "expires": time.time() + 600, "tries": 5}
        return code

    @staticmethod
    def private_sender(msg):
        chat, sender = msg.get("chat", {}), msg.get("from", {})
        return (chat.get("type") == "private" and isinstance(chat.get("id"), int)
                and chat["id"] > 0 and sender.get("id") == chat["id"] and not sender.get("is_bot")
                and not any(msg.get(k) for k in ("forward_origin", "forward_date", "via_bot")))

    def is_wearer(self, msg):
        return bool(self.identity and self.private_sender(msg)
                    and str(msg["chat"]["id"]) == self.identity["chat_id"])

    def pair(self, msg, code, save):
        if not self.private_sender(msg):
            return False
        pending = self.pending
        if not pending or time.time() >= pending["expires"]:
            self.pending = None
            return False
        pending["tries"] -= 1
        if not hmac.compare_digest(hashlib.sha256(code.encode()).digest(), pending["hash"]):
            if pending["tries"] <= 0:
                self.pending = None
            return False
        identity = {"chat_id": str(msg["chat"]["id"]),
                    "name": str(msg.get("from", {}).get("first_name") or "Wearer")[:80],
                    "paired_at": int(time.time())}
        if not save("the wearer pairing", wearer=identity):
            raise OSError("could not save wearer pairing")
        self.identity = identity
        self.pending = None
        self.message_id = self.last_update = self.expires = 0
        self.stopped = False
        return True

    def revoke(self, save):
        if not save("the wearer removal", wearer=None):
            raise OSError("could not save wearer removal")
        self.__init__()

    def stop(self):
        self.stopped = True
        self.expires = 0

    def location(self, msg):
        """Return a validated fix, or None for stopped/invalid/untrusted updates."""
        if not self.is_wearer(msg):
            return None
        loc = msg.get("location")
        if not isinstance(loc, dict):
            return None
        now = time.time()
        mid, sent, updated = msg.get("message_id"), msg.get("date"), msg.get("edit_date", msg.get("date"))
        if not all(type(n) is int and n > 0 for n in (mid, sent, updated)):
            return None
        if sent < self.identity["paired_at"] or updated < sent or updated > now + 30:
            return None
        if mid < self.message_id or (mid == self.message_id and (self.stopped or updated <= self.last_update)):
            return None
        period = loc.get("live_period")
        if period is None:
            if mid == self.message_id:
                self.stop()  # Telegram removes live_period when sharing is stopped.
            return None  # A one-time or manually chosen pin isn't live tracking.
        if type(period) is not int or period <= 0 or period > 2147483647 or sent + period <= now:
            return None
        lat, lon, accuracy = loc.get("latitude"), loc.get("longitude"), loc.get("horizontal_accuracy")
        if (not all(type(v) in (float, int) and math.isfinite(v) for v in (lat, lon))
                or not -90 <= lat <= 90 or not -180 <= lon <= 180 or (lat == 0 and lon == 0)):
            return None
        if accuracy is not None and (type(accuracy) not in (float, int) or not math.isfinite(accuracy) or not 0 <= accuracy <= 1500):
            return None
        self.message_id, self.last_update, self.expires = mid, updated, sent + period
        self.stopped = False
        return {"lat": lat, "lon": lon, "ts": min(updated, now), "accuracy_m": accuracy}

    def overview(self):
        return {"paired": self.identity is not None,
                "name": self.identity["name"] if self.identity else None,
                "sharing": bool(self.identity and not self.stopped and time.time() < self.expires),
                "last_location_ago": max(0, int(time.time() - self.last_update)) if self.last_update else None}
