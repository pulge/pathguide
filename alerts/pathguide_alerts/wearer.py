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
        self.phone_battery = None
        self.phone_charging = None
        self.phone_battery_at = 0

    def restore(self, identity):
        if not isinstance(identity, dict):
            return
        cid = str(identity.get("chat_id", ""))
        valid_id = cid.isdigit() or (cid == "app" and isinstance(identity.get("token_hash"), str) and len(identity["token_hash"]) == 64)
        if valid_id and isinstance(identity.get("name"), str) and isinstance(identity.get("paired_at"), (int, float)):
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

    def pair_app(self, code, name, save):
        """Pair the native wearer app with the same 6-digit code. Returns a secret Bearer token, or None."""
        pending = self.pending
        if not pending or time.time() >= pending["expires"]:
            self.pending = None
            return None
        pending["tries"] -= 1
        clean = "".join(ch for ch in str(code) if ch.isdigit())
        if len(clean) != 6 or not hmac.compare_digest(hashlib.sha256(clean.encode()).digest(), pending["hash"]):
            if pending["tries"] <= 0:
                self.pending = None
            return None
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        clean_name = (str(name).strip() if name else "")[:80] or "Wearer phone"
        identity = {"chat_id": "app", "name": clean_name, "paired_at": int(time.time()), "token_hash": token_hash}
        if not save("the wearer pairing", wearer=identity):
            raise OSError("could not save wearer pairing")
        self.identity = identity
        self.pending = None
        self.message_id = self.last_update = self.expires = 0
        self.stopped = False
        return token

    def check_app_token(self, token):
        if not token or not self.identity or self.identity.get("chat_id") != "app":
            return False
        stored = self.identity.get("token_hash")
        if not isinstance(stored, str) or len(stored) != 64:
            return False
        return hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), stored)

    def update_battery(self, battery, charging=None):
        """Record the paired wearer's phone battery (0-100). Never touches band battery or band online."""
        if not self.identity or self.identity.get("chat_id") != "app":
            return False
        if type(battery) not in (int, float) or not math.isfinite(battery) or not 0 <= battery <= 100:
            return False
        if charging is not None and not isinstance(charging, bool):
            return False
        self.phone_battery = int(round(battery))
        self.phone_charging = charging
        self.phone_battery_at = time.time()
        return True

    def app_location(self, lat, lon, accuracy_m=None, battery=None, charging=None):
        """Validate a live GPS fix from the paired native wearer app. Returns fix dict or None."""
        if not self.identity or self.identity.get("chat_id") != "app":
            return None
        if (not all(type(v) in (float, int) and math.isfinite(v) for v in (lat, lon))
                or not -90 <= lat <= 90 or not -180 <= lon <= 180 or (lat == 0 and lon == 0)):
            return None
        if accuracy_m is not None and (type(accuracy_m) not in (float, int) or not math.isfinite(accuracy_m) or not 0 <= accuracy_m <= 1500):
            return None
        if battery is not None:
            self.update_battery(battery, charging)
        now = time.time()
        self.last_update = now
        self.expires = now + 300
        self.stopped = False
        return {"lat": float(lat), "lon": float(lon), "ts": now, "accuracy_m": float(accuracy_m) if accuracy_m is not None else None}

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
                "last_location_ago": max(0, int(time.time() - self.last_update)) if self.last_update else None,
                "battery": self.phone_battery,
                "charging": self.phone_charging}
