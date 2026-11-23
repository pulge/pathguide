#!/usr/bin/env python3
"""
PathGuide caregiver alert bot (Telegram).

Runs on the same Windows PC as the PathGuide C# server. The server (or the
ESP32 directly) POSTs device events here; the bot forwards them to paired
caregivers on Telegram.

    POST /event   (header X-Device-Key)  {"type": "heartbeat"|"location"|"sos",
                                          "lat": 14.6, "lon": 121.0, "battery": 80}
    GET  /health

Caregiver commands: /start <pairing code>, /where, /track, /stoptrack,
/status, /unpair, /help

Standard library only: needs Python 3.9+, no pip installs.
"""

import hmac
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent

DEFAULTS = {
    "bot_token": "",            # from @BotFather
    "pair_code": "",            # caregivers send /start <pair_code>
    "device_key": "",           # shared secret the server/ESP32 sends as X-Device-Key
    "listen_host": "127.0.0.1", # use 0.0.0.0 only if the ESP32 posts directly
    "listen_port": 8787,
    "telegram_api": "https://api.telegram.org",
    "poll_timeout_sec": 25,
    "offline_after_sec": 90,    # no event for this long -> "device offline" alert
    "sos_repeat_sec": 120,      # re-send an unacknowledged SOS this often
    "sos_max_repeats": 5,
    "live_period_sec": 3600,    # /track live-location duration
    "low_battery_pct": 20,
    "data_file": "caregivers.json",
}

# All caregiver-facing text in one place so it can be translated to Filipino.
TEXT = {
    "need_code": "Hi! To receive PathGuide alerts, send:\n/start <pairing code>",
    "bad_code": "That pairing code is incorrect.",
    "paired": ("You're now paired with PathGuide, {name}. You'll get SOS, "
               "offline and low-battery alerts here.\n\n{help}"),
    "already": "You're already paired.",
    "joined": "{name} is now receiving PathGuide alerts.",
    "not_paired": "You're not paired yet. Send /start <pairing code>.",
    "unpaired": "You've been unpaired and won't receive alerts anymore.",
    "help": ("Commands:\n/where - last known location\n/track - live location "
             "on a map\n/stoptrack - stop live location\n/status - device "
             "status\n/unpair - stop receiving alerts"),
    "no_fix": "No GPS location yet.",
    "where": "Last known location ({ago}, {time}):\n{link}",
    "sos": "🚨 SOS: the PathGuide user is asking for help!\nTime: {time}\n{loc}",
    "sos_reminder": "🚨 SOS REMINDER {n}/{max}: no one has responded yet.\n{loc}",
    "sos_loc": "Location ({ago}): {link}",
    "sos_noloc": "Location: unknown (no GPS fix yet)",
    "ack_button": "✅ I'm responding",
    "acked": "✅ {name} is responding to the SOS ({time}).",
    "ack_thanks": "Thanks. Other caregivers have been told.",
    "ack_done": "Already handled by {name}.",
    "ack_old": "This SOS is no longer active.",
    "sos_unanswered": "⚠️ The SOS was sent {n} times with no response. Please check on the user.",
    "offline": "⚠️ PathGuide has been offline for {ago}.\n{loc}",
    "online": "✅ PathGuide is back online.",
    "low_batt": "🔋 PathGuide battery is low ({pct}%).",
    "track_start": "Live location started for {mins} minutes. Use /stoptrack to stop.",
    "track_stop": "Live location stopped.",
    "track_none": "Live location isn't running.",
    "status": ("PathGuide status\nDevice: {state}\nLast signal: {seen}\n"
               "Battery: {batt}\nGPS: {gps}\nActive SOS: {sos}\nCaregivers paired: {n}"),
}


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


def load_config(path):
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    for key, default in DEFAULTS.items():  # env vars override, e.g. PATHGUIDE_BOT_TOKEN
        val = os.environ.get("PATHGUIDE_" + key.upper())
        if val is not None:
            cfg[key] = type(default)(val)
    return cfg


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, api, token):
        self.base = f"{api.rstrip('/')}/bot{token}/"

    def call(self, method, http_timeout=15, **params):
        req = urllib.request.Request(
            self.base + method,
            data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=http_timeout) as resp:
                body = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read())
            except Exception:
                body = {"ok": False, "description": f"HTTP {e.code}"}
        if not body.get("ok"):
            raise TelegramError(body.get("description", "unknown error"))
        return body["result"]


class AlertBot:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tg = Telegram(cfg["telegram_api"], cfg["bot_token"])
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        data_file = Path(cfg["data_file"])
        self.data_path = data_file if data_file.is_absolute() else HERE / data_file
        self.caregivers = self._load_caregivers()   # chat_id(str) -> first name
        self.fix = None            # (lat, lon, ts)
        self.last_seen = None
        self.offline_alerted = False
        self.battery = None
        self.low_batt_alerted = False
        self.tracking = {}         # chat_id -> {"message_id": int, "until": ts}
        self.sos = None            # active SOS dict
        self.update_offset = 0

    # ---------- persistence ----------
    def _load_caregivers(self):
        try:
            return json.loads(self.data_path.read_text(encoding="utf-8")).get("caregivers", {})
        except FileNotFoundError:
            return {}

    def _save_caregivers(self):
        tmp = self.data_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"caregivers": self.caregivers}, indent=2), encoding="utf-8")
        os.replace(tmp, self.data_path)

    # ---------- sending ----------
    def send(self, chat_id, text, keyboard=None):
        params = {"chat_id": int(chat_id), "text": text, "disable_web_page_preview": True}
        if keyboard:
            params["reply_markup"] = {"inline_keyboard": keyboard}
        try:
            return self.tg.call("sendMessage", **params)
        except (TelegramError, OSError) as e:
            log(f"send to {chat_id} failed: {e}")
            return None

    def send_pin(self, chat_id):
        if not self.fix:
            return
        try:
            self.tg.call("sendLocation", chat_id=int(chat_id),
                         latitude=self.fix[0], longitude=self.fix[1])
        except (TelegramError, OSError) as e:
            log(f"pin to {chat_id} failed: {e}")

    def broadcast(self, text, keyboard=None, pin=False, exclude=None):
        sent = []
        for chat_id in list(self.caregivers):
            if chat_id == exclude:
                continue
            msg = self.send(chat_id, text, keyboard)
            if msg:
                sent.append((chat_id, msg["message_id"]))
            if pin:
                self.send_pin(chat_id)
        return sent

    def loc_text(self):
        if not self.fix:
            return TEXT["sos_noloc"]
        return TEXT["sos_loc"].format(ago=ago(self.fix[2]), link=maps_link(*self.fix[:2]))

    # ---------- device events ----------
    def handle_event(self, evt):
        etype = str(evt.get("type", "")).lower()
        if etype not in ("heartbeat", "location", "sos"):
            raise ValueError("type must be heartbeat, location or sos")
        lat, lon = evt.get("lat"), evt.get("lon")
        if (lat is None) != (lon is None):
            raise ValueError("send both lat and lon, or neither")
        if lat is not None:
            lat, lon = float(lat), float(lon)
            if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
                raise ValueError("invalid coordinates")
        battery = evt.get("battery")

        with self.lock:
            self.last_seen = time.time()
            if self.offline_alerted:
                self.offline_alerted = False
                self.broadcast(TEXT["online"])
            if battery is not None:
                self._update_battery(int(battery))
            if lat is not None:
                self.fix = (lat, lon, time.time())
                self._update_live_locations()
            if etype == "sos":
                self._trigger_sos()
        return {"ok": True, "caregivers": len(self.caregivers)}

    def _update_battery(self, pct):
        self.battery = pct
        low = self.cfg["low_battery_pct"]
        if pct <= low and not self.low_batt_alerted:
            self.low_batt_alerted = True
            self.broadcast(TEXT["low_batt"].format(pct=pct))
        elif pct >= low + 5:
            self.low_batt_alerted = False

    def _update_live_locations(self):
        lat, lon, _ = self.fix
        for chat_id, t in list(self.tracking.items()):
            if time.time() > t["until"]:
                del self.tracking[chat_id]
                continue
            try:
                self.tg.call("editMessageLiveLocation", chat_id=int(chat_id),
                             message_id=t["message_id"], latitude=lat, longitude=lon)
            except TelegramError as e:
                if "not modified" not in str(e):
                    log(f"live location for {chat_id} failed: {e}")
                    del self.tracking[chat_id]
            except OSError as e:
                log(f"live location for {chat_id} failed: {e}")

    def _trigger_sos(self):
        if self.sos and not self.sos["acked_by"]:
            log("SOS pressed again while active: re-sending now")
            self.sos["count"] = 0
        else:
            self.sos = {"id": secrets.token_hex(4), "started": time.time(),
                        "acked_by": None, "count": 0, "messages": []}
            log(f"SOS {self.sos['id']} started")
        self._send_sos()

    def _send_sos(self):
        s = self.sos
        s["count"] += 1
        s["last_sent"] = time.time()
        if s["count"] == 1:
            text = TEXT["sos"].format(time=now_str(s["started"]), loc=self.loc_text())
        else:
            text = TEXT["sos_reminder"].format(n=s["count"], max=self.cfg["sos_max_repeats"],
                                               loc=self.loc_text())
        keyboard = [[{"text": TEXT["ack_button"], "callback_data": f"ack:{s['id']}"}]]
        s["messages"] += self.broadcast(text, keyboard, pin=True)
        if not self.caregivers:
            log("SOS raised but NO caregivers are paired!")

    # ---------- background checks ----------
    def watchdog_loop(self):
        while not self.stop_event.wait(2):
            with self.lock:
                now = time.time()
                if (self.last_seen and not self.offline_alerted
                        and now - self.last_seen > self.cfg["offline_after_sec"]):
                    self.offline_alerted = True
                    log("device offline")
                    loc = self.loc_text().replace("Location", "Last known location", 1)
                    self.broadcast(TEXT["offline"].format(ago=ago(self.last_seen), loc=loc),
                                   pin=True)
                s = self.sos
                if s and not s["acked_by"] and now - s["last_sent"] >= self.cfg["sos_repeat_sec"]:
                    if s["count"] < self.cfg["sos_max_repeats"]:
                        self._send_sos()
                    elif not s.get("gave_up"):
                        s["gave_up"] = True
                        self.broadcast(TEXT["sos_unanswered"].format(n=s["count"]))

    # ---------- Telegram updates ----------
    def poll_loop(self):
        while not self.stop_event.is_set():
            try:
                updates = self.tg.call(
                    "getUpdates", http_timeout=self.cfg["poll_timeout_sec"] + 10,
                    offset=self.update_offset, timeout=self.cfg["poll_timeout_sec"],
                    allowed_updates=["message", "callback_query"],
                )
            except (TelegramError, OSError) as e:
                log(f"getUpdates failed: {e}; retrying")
                self.stop_event.wait(3)
                continue
            for upd in updates:
                self.update_offset = upd["update_id"] + 1
                try:
                    with self.lock:
                        if "message" in upd:
                            self.handle_message(upd["message"])
                        elif "callback_query" in upd:
                            self.handle_callback(upd["callback_query"])
                except Exception as e:  # never let one bad update kill the bot
                    log(f"error handling update: {e!r}")

    def handle_message(self, msg):
        chat_id = str(msg["chat"]["id"])
        name = msg.get("from", {}).get("first_name", "A caregiver")
        text = (msg.get("text") or "").strip()
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower()
        paired = chat_id in self.caregivers

        if cmd == "/start":
            if paired:
                return self.send(chat_id, TEXT["already"])
            if not arg:
                return self.send(chat_id, TEXT["need_code"])
            if not hmac.compare_digest(arg.strip().encode(), self.cfg["pair_code"].encode()):
                log(f"wrong pairing code from {name} ({chat_id})")
                return self.send(chat_id, TEXT["bad_code"])
            self.caregivers[chat_id] = name
            self._save_caregivers()
            log(f"paired {name} ({chat_id})")
            self.send(chat_id, TEXT["paired"].format(name=name, help=TEXT["help"]))
            self.broadcast(TEXT["joined"].format(name=name), exclude=chat_id)
            return
        if not paired:
            return self.send(chat_id, TEXT["not_paired"])

        if cmd == "/where":
            if not self.fix:
                return self.send(chat_id, TEXT["no_fix"])
            self.send(chat_id, TEXT["where"].format(ago=ago(self.fix[2]), time=now_str(self.fix[2]),
                                                    link=maps_link(*self.fix[:2])))
            self.send_pin(chat_id)
        elif cmd == "/track":
            if not self.fix:
                return self.send(chat_id, TEXT["no_fix"])
            period = int(self.cfg["live_period_sec"])
            try:
                m = self.tg.call("sendLocation", chat_id=int(chat_id), latitude=self.fix[0],
                                 longitude=self.fix[1], live_period=period)
            except (TelegramError, OSError) as e:
                log(f"/track failed: {e}")
                return
            self.tracking[chat_id] = {"message_id": m["message_id"], "until": time.time() + period}
            self.send(chat_id, TEXT["track_start"].format(mins=period // 60))
        elif cmd == "/stoptrack":
            t = self.tracking.pop(chat_id, None)
            if not t:
                return self.send(chat_id, TEXT["track_none"])
            try:
                self.tg.call("stopMessageLiveLocation", chat_id=int(chat_id),
                             message_id=t["message_id"])
            except (TelegramError, OSError):
                pass
            self.send(chat_id, TEXT["track_stop"])
        elif cmd == "/status":
            online = self.last_seen and not self.offline_alerted
            s = self.sos
            self.send(chat_id, TEXT["status"].format(
                state="online" if online else ("offline" if self.last_seen else "no signal yet"),
                seen=ago(self.last_seen) if self.last_seen else "never",
                batt=f"{self.battery}%" if self.battery is not None else "unknown",
                gps=ago(self.fix[2]) if self.fix else "no fix",
                sos=("none" if not s or s["acked_by"] else f"yes, since {now_str(s['started'])}"),
                n=len(self.caregivers)))
        elif cmd == "/unpair":
            self.caregivers.pop(chat_id, None)
            self.tracking.pop(chat_id, None)
            self._save_caregivers()
            log(f"unpaired {name} ({chat_id})")
            self.send(chat_id, TEXT["unpaired"])
        else:
            self.send(chat_id, TEXT["help"])

    def handle_callback(self, cb):
        chat_id = str(cb["message"]["chat"]["id"]) if cb.get("message") else str(cb["from"]["id"])
        name = cb.get("from", {}).get("first_name", "A caregiver")
        data = cb.get("data", "")
        reply = TEXT["ack_old"]
        if chat_id not in self.caregivers:
            reply = TEXT["not_paired"]
        elif data.startswith("ack:") and self.sos and data[4:] == self.sos["id"]:
            if self.sos["acked_by"]:
                reply = TEXT["ack_done"].format(name=self.sos["acked_by"])
            else:
                self.sos["acked_by"] = name
                log(f"SOS {self.sos['id']} acknowledged by {name}")
                reply = TEXT["ack_thanks"]
                for c, mid in self.sos["messages"]:   # remove buttons everywhere
                    try:
                        self.tg.call("editMessageReplyMarkup", chat_id=int(c), message_id=mid,
                                     reply_markup={"inline_keyboard": []})
                    except (TelegramError, OSError):
                        pass
                self.broadcast(TEXT["acked"].format(name=name, time=now_str()))
        try:
            self.tg.call("answerCallbackQuery", callback_query_id=cb["id"], text=reply)
        except (TelegramError, OSError):
            pass

    def status_json(self):
        with self.lock:
            return {"ok": True, "caregivers": len(self.caregivers),
                    "last_seen": self.last_seen, "fix": self.fix, "battery": self.battery,
                    "sos_active": bool(self.sos and not self.sos["acked_by"])}


def make_handler(bot):
    cfg = bot.cfg

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                return self._reply(200, bot.status_json())
            self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            # Read the body BEFORE any reply, even one that rejects the request. Closing a
            # socket that still has unread request bytes makes Windows send a TCP reset, and
            # the client then sees "connection aborted" instead of the 401/400/404 status.
            raw = self.rfile.read(min(length, 65536)) if length > 0 else b""
            if self.path != "/event":
                return self._reply(404, {"ok": False, "error": "not found"})
            if cfg["device_key"] and not hmac.compare_digest(
                    self.headers.get("X-Device-Key", "").encode(), cfg["device_key"].encode()):
                return self._reply(401, {"ok": False, "error": "bad device key"})
            if length <= 0 or length > 4096:
                return self._reply(400, {"ok": False, "error": "body must be 1-4096 bytes"})
            try:
                evt = json.loads(raw)
                result = bot.handle_event(evt)
            except (ValueError, TypeError, AttributeError) as e:
                return self._reply(400, {"ok": False, "error": str(e)})
            if evt.get("type") != "heartbeat":
                log(f"event {evt}")
            self._reply(200, result)

        def log_message(self, *args):  # keep the console quiet
            pass

    return Handler


def start(cfg):
    """Start the bot threads and HTTP server. Returns (bot, server)."""
    bot = AlertBot(cfg)
    server = ThreadingHTTPServer((cfg["listen_host"], int(cfg["listen_port"])), make_handler(bot))
    for target in (bot.poll_loop, bot.watchdog_loop, server.serve_forever):
        threading.Thread(target=target, daemon=True).start()
    return bot, server


def main():
    cfg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "config.json"
    cfg = load_config(cfg_path)
    if not cfg["bot_token"]:
        sys.exit(f"Set bot_token in {cfg_path} (get one from @BotFather on Telegram).")
    if not cfg["pair_code"]:
        cfg["pair_code"] = f"{secrets.randbelow(10**6):06d}"
        log(f"No pair_code set; using {cfg['pair_code']} for this run only")
    if not cfg["device_key"] and cfg["listen_host"] not in ("127.0.0.1", "localhost"):
        sys.exit("Set device_key when listen_host is not 127.0.0.1.")

    bot, server = start(cfg)
    try:
        me = bot.tg.call("getMe")
        log(f"Bot @{me['username']} is running")
    except (TelegramError, OSError) as e:
        log(f"WARNING: can't reach Telegram yet ({e}); will keep retrying")
    log(f"Listening for device events on http://{cfg['listen_host']}:{cfg['listen_port']}/event")
    log(f"Caregivers pair by sending:  /start {cfg['pair_code']}")
    log(f"{len(bot.caregivers)} caregiver(s) already paired. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log("stopping")
        bot.stop_event.set()
        server.shutdown()


if __name__ == "__main__":
    main()
