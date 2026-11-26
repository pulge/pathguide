"""AlertBot: device events, SOS, offline watchdog, and caregiver commands."""

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from .config import PLACEHOLDERS
from .events import EventLog
from .hints import explain, see
from .onboarding import CODE, LINK, Onboarding, labels
from .pairing import CODE_TTL_SEC, AppPairing
from .routes import LIMITS, RouteLearner, valid_setting
from .telegram import Telegram, TelegramError, retry_delay
from .texts import TEXT
from .util import HERE, ago, log, maps_link, now_str
from .wearer import WearerPhone

PAIR_MAX_WRONG = 5     # wrong /start codes from one chat before it is blocked
PAIR_BLOCK_SEC = 900   # how long that chat is blocked (15 minutes)
# docs/PROTOCOL.md section 6.3. obstacle_close comes from the LiDAR. The other three are guesses by the camera AI
# (alerts/band_vision.py); which hazards caregivers really want is still the client's question (Q11).
HAZARD_KINDS = {"obstacle_close", "vehicle_ahead", "stairs_ahead", "crowd_ahead"}


class AlertBot:
    def __init__(self, cfg):
        self.cfg = cfg
        token = (cfg.get("bot_token") or "").strip()
        self.telegram_enabled = bool(token) and token != PLACEHOLDERS.get("bot_token") and not token.startswith("change-this")
        self.tg = Telegram(cfg["telegram_api"], token)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        data_file = Path(cfg["data_file"])
        self.data_path = data_file if data_file.is_absolute() else HERE / data_file
        self.owner = None          # chat id of the first caregiver who paired: always an admin, can never be removed
        self.admins = set()        # chat ids of admins (always includes the owner)
        self.caregivers = self._load_caregivers()   # chat_id(str) -> first name
        self.fix = None            # (lat, lon, ts)
        self.last_seen = None
        self.offline_alerted = False
        self.battery = None
        self.low_batt_alerted = False
        self.source = None         # "gps" or "mock", from the latest event
        self.hazard_last = {}      # hazard kind -> time of the last caregiver message
        self.fix_accuracy = None   # accuracy_m of the latest fix, if the sender gave one
        self.fix_source = None     # provenance belongs to the fix, not the latest device heartbeat
        self.wearer = WearerPhone()
        self.username = None       # the bot's @name, for the wearer's setup link
        voice = Path(cfg.get("voice_dir") or "voice")
        self.voice_dir = voice if voice.is_absolute() else HERE / voice
        self.onb = Onboarding(self)
        routes = Path(cfg.get("routes_file") or "routes.json")
        self.routes = RouteLearner(routes if routes.is_absolute() else HERE / routes, enabled=cfg.get("route_learning", True))
        self.seen = {}             # source (gps or mock) -> time of the last event from it
        self.events = EventLog()   # feed for the guardian app (in memory only)
        settings = Path(cfg["settings_file"])
        self.settings_path = settings if settings.is_absolute() else HERE / settings
        self._load_settings()
        guardians = Path(cfg["guardians_file"])
        self.pairing = AppPairing(guardians if guardians.is_absolute() else HERE / guardians)
        self.pair_fails = {}       # chat_id -> [wrong /start codes, blocked until]
        self.tracking = {}         # chat_id -> {"message_id": int, "until": ts}
        self.sos = None            # active SOS dict
        self.update_offset = 0

    # ---------- persistence ----------
    def _load_caregivers(self):
        try:
            data = json.loads(self.data_path.read_text(encoding="utf-8"))
            caregivers = data.get("caregivers", {})
            if not isinstance(caregivers, dict):
                raise ValueError("'caregivers' must be an object")
            self.admins = {str(a) for a in data.get("admins", []) if str(a) in caregivers}
            owner = str(data.get("owner", ""))
            if owner not in caregivers:
                # a file from before owners existed: the first saved admin, else whoever paired first, is the owner
                saved = [str(a) for a in data.get("admins", []) if str(a) in caregivers]
                owner = saved[0] if saved else (next(iter(caregivers)) if caregivers else "")
                if owner:
                    log(f"{caregivers[owner]} ({owner}) paired first, so they are the owner and an admin")
            self.owner = owner or None
            if self.owner:
                self.admins.add(self.owner)
            return caregivers
        except FileNotFoundError:
            return {}
        except (ValueError, AttributeError, OSError) as e:
            # Don't crash at startup, and don't destroy the evidence: set the bad file aside.
            log(f"can't read {self.data_path}: {e}; starting with no caregivers. {see('T5')}")
            try:
                os.replace(self.data_path, self.data_path.with_suffix(".corrupt"))
            except OSError:
                pass
            return {}

    def _save_caregivers(self):
        try:
            tmp = self.data_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"caregivers": self.caregivers, "owner": self.owner, "admins": sorted(self.admins)}, indent=2),
                           encoding="utf-8")
            os.replace(tmp, self.data_path)
        except OSError as e:
            log(f"can't save {self.data_path}: {e} (pairings are kept in memory only). {see('T5')}")

    # ---------- sending ----------
    def send(self, chat_id, text, keyboard=None, markup=None):
        if not self.telegram_enabled:
            return None
        params = {"chat_id": int(chat_id), "text": text, "disable_web_page_preview": True}
        if keyboard:
            params["reply_markup"] = {"inline_keyboard": keyboard}
        if markup:
            params["reply_markup"] = markup   # a persistent keyboard (the wearer's SOS button) or a request to remove it
        try:
            return self.tg.call("sendMessage", **params)
        except (TelegramError, OSError) as e:
            log(f"send to {chat_id} failed: {e}. {explain(e)}")
            return None

    def send_voice(self, chat_id, name):
        """Send the voice clip `name` (alerts/voice/<name>.ogg, .mp3 or .m4a) if there is one. The text always carries the same words."""
        if not self.telegram_enabled:
            return
        path = next((p for p in (self.voice_dir / (name + ext) for ext in (".ogg", ".mp3", ".m4a")) if p.is_file()), None)
        if path is None:
            return
        method, field = ("sendVoice", "voice") if path.suffix == ".ogg" else ("sendAudio", "audio")
        try:
            self.tg.send_file(method, field, path, chat_id=int(chat_id))
        except (TelegramError, OSError) as e:
            log(f"voice clip to {chat_id} failed: {e}. {explain(e)}")

    def send_pin(self, chat_id):
        if not self.telegram_enabled or not self.fix:
            return
        try:
            self.tg.call("sendLocation", chat_id=int(chat_id),
                         latitude=self.fix[0], longitude=self.fix[1])
        except (TelegramError, OSError) as e:
            log(f"pin to {chat_id} failed: {e}. {explain(e)}")

    def broadcast(self, text, keyboard=None, pin=False, exclude=None):
        sent = []
        for chat_id in list(self.caregivers):
            if chat_id == exclude:
                continue
            msg = self.send(chat_id, text, keyboard)
            if isinstance(msg, dict) and "message_id" in msg:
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
        # Validate everything first: a rejected event must not change any state.
        if not isinstance(evt, dict):
            raise ValueError("body must be a JSON object")
        etype = str(evt.get("type", "")).lower()
        if etype not in ("heartbeat", "location", "sos", "hazard"):
            raise ValueError("type must be heartbeat, location, sos or hazard")
        hazard, distance_cm = None, None
        if etype == "hazard":
            hazard = evt.get("hazard")
            if hazard not in HAZARD_KINDS:
                raise ValueError("hazard must be one of: " + ", ".join(sorted(HAZARD_KINDS)))
            if evt.get("distance_cm") is not None:
                distance_cm = int(evt["distance_cm"])
                if not 0 <= distance_cm <= 1000:
                    raise ValueError("distance_cm must be 0-1000")
        source = evt.get("source", "gps")
        if source not in ("gps", "mock"):
            raise ValueError("source must be gps or mock")
        if source == "mock" and not self.cfg["accept_mock_events"]:
            raise ValueError("mock events are turned off (accept_mock_events is false)")
        accuracy = evt.get("accuracy_m")
        if accuracy is not None and not (isinstance(accuracy, (int, float)) and accuracy >= 0):
            raise ValueError("accuracy_m must be a number >= 0 or null")
        lat, lon = evt.get("lat"), evt.get("lon")
        if (lat is None) != (lon is None):
            raise ValueError("send both lat and lon, or neither")
        if lat is not None:
            lat, lon = float(lat), float(lon)
            if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
                raise ValueError("invalid coordinates")
        battery = evt.get("battery")
        if battery is not None:
            battery = int(battery)  # ValueError, TypeError or OverflowError -> HTTP 400
            if not 0 <= battery <= 100:
                raise ValueError("battery must be 0-100")

        with self.lock:
            if self.source != source and self.source is not None:
                # Never carry simulated coordinates or battery into a real session (or vice versa).
                if self.fix_source != "phone":
                    self.fix = self.fix_accuracy = self.fix_source = None
                self.battery = None
                self.low_batt_alerted = False
                self.hazard_last.clear()
            self.source = source
            self.last_seen = time.time()
            self.seen[source] = self.last_seen
            if self.offline_alerted:
                self.offline_alerted = False
                log("device back online")
                self._log_event("online")
                self.broadcast(TEXT["online"])
            if battery is not None:
                self._update_battery(battery)
            if lat is not None and self.wearer.identity is None:
                self.fix = (lat, lon, time.time())
                self.fix_accuracy = accuracy
                self.fix_source = source
                self._route_observe(lat, lon, time.time(), source)
                self._update_live_locations()
            if etype == "sos":
                self._trigger_sos()
            elif etype == "hazard":
                self._notify_hazard(hazard, distance_cm, source)
        return {"ok": True, "caregivers": len(self.caregivers)}

    def _notify_hazard(self, hazard, distance_cm, source):
        # Caregiver message only. The wearer's local warning never waits on this (AGENTS.md rule 1).
        now = time.time()
        if now - self.hazard_last.get(hazard, 0) < self.cfg["hazard_repeat_sec"]:
            return  # same hazard kind repeated inside the suppression window: skip the push
        self.hazard_last[hazard] = now
        detail = {"hazard": hazard}
        if distance_cm is not None:
            detail["distance_cm"] = distance_cm
        self._log_event("hazard", detail)
        near = f"about {distance_cm} cm ahead" if distance_cm is not None else "close ahead"
        text = TEXT["hazard_obstacle_close"].format(near=near) if hazard == "obstacle_close" else TEXT["hazard_" + hazard]
        self.broadcast((TEXT["mock_tag"] if source == "mock" else "") + text)

    def _update_battery(self, pct):
        self.battery = pct
        low = self.cfg["low_battery_pct"]
        if pct <= low and not self.low_batt_alerted:
            self.low_batt_alerted = True
            self._log_event("low_battery", {"pct": pct})
            self.broadcast(TEXT["low_batt"].format(pct=pct))
        elif pct >= low + 5:
            self.low_batt_alerted = False

    def _update_live_locations(self):
        if not self.telegram_enabled:
            return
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
                        "acked_by": None, "count": 0, "messages": [],
                        "event_id": self._log_event("sos")["id"]}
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
        if not self.telegram_enabled:
            log("SOS raised (local-only mode: Telegram is off)")
            return
        keyboard = [[{"text": TEXT["ack_button"], "callback_data": f"ack:{s['id']}"}]]
        delivered = self.broadcast(text, keyboard, pin=True)
        s["messages"] += delivered
        if self.caregivers and not delivered:
            log(f"SOS: could not reach any caregiver on Telegram (is the PC online?). {see('T6')}")
        if not self.caregivers:
            log("SOS raised but NO caregivers are paired!")

    # ---------- background checks ----------
    def watchdog_loop(self):
        while not self.stop_event.wait(self.cfg["watchdog_interval_sec"]):
            try:
                self._watchdog_tick()
            except Exception as e:  # one bad pass must never stop offline alerts and SOS reminders
                log(f"watchdog error: {e!r}")

    def _watchdog_tick(self):
        with self.lock:
            now = time.time()
            self.routes.tick(now)
            if (self.last_seen and not self.offline_alerted
                    and now - self.last_seen > self.cfg["offline_after_sec"]):
                self.offline_alerted = True
                log("device offline")
                self._log_event("offline", {"silent_s": int(now - self.last_seen)})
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
        if not self.telegram_enabled:
            return
        failures = 0
        while not self.stop_event.is_set():
            try:
                updates = self.tg.call(
                    "getUpdates", http_timeout=self.cfg["poll_timeout_sec"] + 10,
                    offset=self.update_offset, timeout=self.cfg["poll_timeout_sec"],
                    allowed_updates=["message", "edited_message", "callback_query"],
                )
            except (TelegramError, OSError) as e:
                failures += 1
                delay = retry_delay(failures, e)   # back off while Telegram or the network is down, and wait as long as Telegram asks
                hint = f" {explain(e)}" if failures in (1, 10) else ""  # explained at the first failure, then once more
                log(f"getUpdates failed: {e}; retrying in {delay}s.{hint}")
                self.stop_event.wait(delay)
                continue
            failures = 0
            for upd in updates if isinstance(updates, list) else []:
                try:
                    self.update_offset = upd["update_id"] + 1
                    with self.lock:
                        if "message" in upd:
                            self.handle_message(upd["message"])
                        elif "edited_message" in upd:
                            self.handle_phone_location(upd["edited_message"])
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

        link = LINK.match(arg.strip()) if cmd == "/start" else None
        if cmd == "/initialize" or (cmd == "/start" and link):
            if not self.wearer.private_sender(msg):
                return
            if link and not self.wearer.is_wearer(msg):
                # a setup link carries the code: pair now, then the guide asks voice or text and goes on
                return self._wearer_code(msg, link.group(1), from_link=True)
            return self.onb.start(msg)
        if self.onb.waiting_for_code(chat_id) and CODE.match(text) and self.wearer.private_sender(msg):
            return self._wearer_code(msg, text)   # the 6 digits as a plain message: nothing else to type
        if self.wearer.is_wearer(msg) and text in labels():
            return self._wearer_button(msg, text)
        if cmd == "/wearer":
            if not arg.strip():
                # a bare /wearer is a question, not a guess: it must not use up one of the code's five tries
                if self.wearer.private_sender(msg):
                    self.send(chat_id, TEXT["wearer_usage"])
                return
            return self._wearer_code(msg, arg.strip())
        if "location" in msg:
            self.handle_phone_location(msg)
            return
        if self.wearer.is_wearer(msg):
            if cmd == "/sos":
                # The band has no SOS button yet: the wearer's own phone can raise it. It says nothing about the band (no heartbeat, no source).
                return self._wearer_sos(chat_id)
            if cmd == "/learnroutes":
                if not self.routes.enabled:
                    return self.send(chat_id, TEXT["routes_not_enabled"])
                if not self.routes.give_consent(self.wearer.identity["name"]):
                    return self.send(chat_id, TEXT["wearer_save_failed"])
                log("the wearer said yes to route learning")
                return self.send(chat_id, TEXT["routes_consent"])
            if cmd == "/forgetroutes":
                self.routes.delete_all()
                log("the wearer deleted the learned routes")
                return self.send(chat_id, TEXT["routes_forgotten"])
            if cmd == "/stoplocation":
                self.wearer.stop()
                return self.send(chat_id, TEXT["wearer_stopped"])
            if cmd == "/unwearer":
                try:
                    self.revoke_wearer()
                except OSError:
                    return self.send(chat_id, TEXT["wearer_save_failed"])
                self.onb.chats.pop(chat_id, None)
                return self.send(chat_id, TEXT["wearer_removed"], markup={"remove_keyboard": True})
            if not paired:
                return self.send(chat_id, TEXT["wearer_paired"])

        if cmd == "/start":
            if paired:
                return self.send(chat_id, TEXT["already"])
            if not arg:
                return self.send(chat_id, TEXT["need_code"])
            fails = self.pair_fails.setdefault(chat_id, [0, 0.0])
            if time.time() < fails[1]:
                return  # too many wrong codes from this chat: ignore until the block ends
            if not hmac.compare_digest(arg.strip().encode(), self.cfg["pair_code"].encode()):
                log(f"wrong pairing code from {name} ({chat_id})")
                fails[0] += 1
                if fails[0] >= PAIR_MAX_WRONG:
                    fails[0], fails[1] = 0, time.time() + PAIR_BLOCK_SEC
                    return self.send(chat_id, TEXT["pair_locked"].format(mins=PAIR_BLOCK_SEC // 60))
                return self.send(chat_id, TEXT["bad_code"])
            self.pair_fails.pop(chat_id, None)
            self.caregivers[chat_id] = name
            first = self.owner is None
            if first:
                self.owner = chat_id
                self.admins.add(chat_id)
                log(f"{name} ({chat_id}) is the first caregiver to pair, so they are the owner and an admin")
            self._save_caregivers()
            log(f"paired {name} ({chat_id})")
            self.send(chat_id, TEXT["paired"].format(name=name, help=TEXT["help"]))
            if first:
                self.send(chat_id, TEXT["admin_made"])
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
                batt=f"🔋 Band battery: {self.battery}%\n" if self.battery is not None else "",   # no line at all when nothing reports a battery
                gps=ago(self.fix[2]) if self.fix else "no fix",
                sos=("none" if not s or s["acked_by"] else f"yes, since {now_str(s['started'])}"),
                n=len(self.caregivers)))
        elif cmd in ("/makeowner", "/makeadmin"):
            self._pick_caregiver(chat_id, "own" if cmd == "/makeowner" else "adm")
        elif cmd == "/appcode":
            code = self.pairing.issue(chat_id, name)
            self.send(chat_id, TEXT["app_code"].format(code=f"PG-{code}", mins=CODE_TTL_SEC // 60))
        elif cmd == "/unpair":
            if chat_id == self.owner:
                return self.send(chat_id, TEXT["owner_cannot_unpair"])
            if self.pairing.revoke_chat(chat_id):
                log(f"signed out the guardian app phones of {name} ({chat_id})")
            self.caregivers.pop(chat_id, None)
            self.admins.discard(chat_id)
            self.tracking.pop(chat_id, None)
            self._save_caregivers()
            log(f"unpaired {name} ({chat_id})")
            self.send(chat_id, TEXT["unpaired"])
        else:
            self.send(chat_id, TEXT["help"])

    def _wearer_code(self, msg, code, from_link=False):
        """Try a wearer code typed as /wearer, sent as 6 digits, or carried by a setup link."""
        chat_id = str(msg["chat"]["id"])
        try:
            accepted = self.wearer.pair(msg, code, self._save_settings)
        except OSError:
            return self.send(chat_id, TEXT["wearer_save_failed"])
        if accepted:
            self.fix = self.fix_accuracy = self.fix_source = None
            if from_link:
                self.send(chat_id, TEXT["ob_linked"])
                self.onb.chats[chat_id] = {"step": "welcome", "voice": False}
                self.onb.say(chat_id, "welcome")   # next: voice or text, then the location step
            elif not self.onb.paired(chat_id):
                self.send(chat_id, TEXT["wearer_paired"])
        elif self.wearer.private_sender(msg):
            self.send(chat_id, TEXT["wearer_bad_code"])

    def _wearer_sos(self, chat_id):
        if not self.caregivers:
            return self.send(chat_id, TEXT["wearer_sos_nobody"])
        self._trigger_sos()
        return self.send(chat_id, TEXT["wearer_sos_sent"])

    def _wearer_button(self, msg, text):
        """The three big buttons at the bottom of the wearer's chat. SOS asks to be confirmed, so a slip does not alarm everyone."""
        chat_id = str(msg["chat"]["id"])
        if text == TEXT["ob_kb_sos"]:
            rows = [[{"text": TEXT["ob_sos_confirm_1"], "callback_data": "sos:yes"}], [{"text": TEXT["ob_sos_confirm_2"], "callback_data": "sos:no"}]]
            self.send(chat_id, TEXT["ob_sos_confirm"], rows)
            if self.onb.chats.get(chat_id, {}).get("voice"):
                self.send_voice(chat_id, "sos_confirm")
        elif text == TEXT["ob_kb_repeat"]:
            self.onb.start(msg)
        else:
            self.wearer.stop()
            self.send(chat_id, TEXT["wearer_stopped"])

    def handle_phone_location(self, msg):
        # Called only from Telegram updates, never from the device HTTP endpoint.
        with self.lock:
            before = self.wearer.message_id
            fix = self.wearer.location(msg)
            if fix:
                if self.wearer.message_id != before:
                    # the first accepted update of a new share: tell the wearer it worked, once (not on every update)
                    if not self.onb.location_ok(str(msg["chat"]["id"])):
                        self.send(str(msg["chat"]["id"]), TEXT["wearer_sharing"])
                self.fix = (fix["lat"], fix["lon"], fix["ts"])
                self.fix_accuracy, self.fix_source = fix["accuracy_m"], "phone"
                self._route_observe(fix["lat"], fix["lon"], fix["ts"], "phone")
                # a timestamped record of when updates arrive, for the locked-screen test (no coordinates are printed)
                log(f"wearer phone location update (accuracy {fix['accuracy_m']} m, sent {max(0, int(time.time() - fix['ts']))} s ago)")
                self._update_live_locations()
            elif (self.wearer.is_wearer(msg) and "edit_date" not in msg
                  and not (msg.get("location") or {}).get("live_period")):
                self.send(str(msg["chat"]["id"]), TEXT["wearer_live_needed"])

    def handle_app_location(self, lat, lon, accuracy_m=None, battery=None, charging=None):
        """Live GPS position from the paired native wearer app. Never marks the band online."""
        with self.lock:
            fix = self.wearer.app_location(lat, lon, accuracy_m, battery, charging)
            if not fix:
                return None
            self.fix = (fix["lat"], fix["lon"], fix["ts"])
            self.fix_accuracy, self.fix_source = fix["accuracy_m"], "phone"
            self._route_observe(fix["lat"], fix["lon"], fix["ts"], "phone")
            log(f"wearer app location update (accuracy {fix['accuracy_m']} m)")
            self._update_live_locations()
            return fix

    def handle_app_battery(self, battery, charging=None):
        """Wearer phone battery telemetry from the paired native app. Separate from band battery."""
        with self.lock:
            return self.wearer.update_battery(battery, charging)

    def wearer_app_sos(self):
        """Confirmed SOS raised from the paired native wearer app. Never marks the band online."""
        with self.lock:
            self._trigger_sos()

    def wearer_app_status(self):
        with self.lock:
            ov = self.wearer.overview()
            return {
                "ok": True,
                "paired": ov["paired"],
                "name": ov["name"],
                "sharing": ov["sharing"],
                "last_location_ago": ov["last_location_ago"],
                "phone_battery": ov["battery"],
                "phone_charging": ov["charging"],
                "routes_enabled": bool(self.routes.enabled),
                "routes_consent": self.routes.consent is not None,
                "sos_active": bool(self.sos and not self.sos["acked_by"]),
                "band_online": bool(self.last_seen and not self.offline_alerted),
            }

    def _route_observe(self, lat, lon, ts, source):
        """Feed a position to route learning. Never lets it break the position path, and never blocks an alert."""
        try:
            alert = self.routes.observe(lat, lon, ts, source)
        except Exception as e:
            log(f"route learning skipped a position: {e!r}")
            return
        if alert:
            log(f"the wearer is {alert['meters']} m from the familiar routes")
            self._log_event("route_departure", alert)
            self.broadcast(TEXT["route_departure"].format(minutes=alert["minutes"], meters=alert["meters"], loc=self.loc_text()))

    def admin_routes(self, action, body):
        """The owner's route learning controls. Returns (http status, reply). Call with the lock held."""
        if action == "settings":
            known = {"enabled", *LIMITS}
            if not isinstance(body, dict) or not body or set(body) - known:
                return 400, {"ok": False, "error": 'send any of {"enabled": true or false, "familiar_walks": 2 to 20, "depart_m": 50 to 5000, "depart_min": 0 to 60}'}
            if "enabled" in body and not isinstance(body["enabled"], bool):
                return 400, {"ok": False, "error": "enabled must be true or false"}
            for name in LIMITS:
                if name in body and not valid_setting(name, body[name]):
                    return 400, {"ok": False, "error": f"{name} must be a whole number from {LIMITS[name][0]} to {LIMITS[name][1]}"}
            ok = True
            if "enabled" in body:
                ok = self.routes.set_enabled(body["enabled"]) and ok
                log(f"route learning is now {'on' if body['enabled'] else 'off'}")
            for name in LIMITS:
                if name in body:
                    ok = self.routes.set_setting(name, body[name]) and ok
            if not ok:
                return 500, {"ok": False, "error": "could not save the route settings; try again"}
        elif action == "sample":
            if not self.routes.enabled:
                return 400, {"ok": False, "error": "turn route learning on first"}
            try:
                points = json.loads((HERE.parent / "tools" / "mock-route" / "route.json").read_text(encoding="utf-8"))["points"]
            except (OSError, ValueError, KeyError):
                return 500, {"ok": False, "error": "the sample route file tools/mock-route/route.json is missing"}
            if not self.routes.load_sample(points):
                return 500, {"ok": False, "error": "the sample route is too short"}
        elif action == "delete":
            if not self.routes.delete_all():
                return 500, {"ok": False, "error": "could not save the deletion; try again"}
            log("the owner deleted the learned routes")
        else:
            return 404, {"ok": False, "error": "not found"}
        return 200, {"ok": True, "routes": self.routes.status()}

    def revoke_wearer(self):
        with self.lock:
            self.wearer.revoke(self._save_settings)
            self.routes.delete_all()  # the wearer's yes goes with the wearer
            self.fix = self.fix_accuracy = self.fix_source = None

    def _pick_caregiver(self, chat_id, kind):
        """/makeowner and /makeadmin: a button for each caregiver who could be chosen."""
        if kind == "own" and chat_id != self.owner:
            return self.send(chat_id, TEXT["role_owner_only"])
        if kind == "adm" and not self.is_admin(chat_id):
            return self.send(chat_id, TEXT["role_admin_only"])
        others = [(c, n) for c, n in self.caregivers.items() if c != chat_id and (kind == "own" or not self.is_admin(c))]
        if not others:
            return self.send(chat_id, TEXT["role_nobody" if kind == "own" else "role_nobody_admin"])
        rows = [[{"text": f"👤 {n}", "callback_data": f"{kind}:{self.caregiver_id(c)}"}] for c, n in others]
        self.send(chat_id, TEXT["role_pick_owner" if kind == "own" else "role_pick_admin"], rows)

    def _role_callback(self, cb, chat_id, data):
        """The buttons of /makeowner and /makeadmin. Ownership asks to be confirmed, because only the new owner can undo it."""
        kind, _, cid = data.partition(":")
        with self.lock:
            if chat_id not in self.caregivers:
                answer = TEXT["not_paired"]
            elif kind == "ownno":
                answer = TEXT["role_cancelled"]
            elif kind in ("own", "ownyes") and chat_id != self.owner:
                answer = TEXT["role_owner_only"]
            elif kind == "adm" and not self.is_admin(chat_id):
                answer = TEXT["role_admin_only"]
            else:
                target = next((c for c in self.caregivers if self.caregiver_id(c) == cid), None)
                if target is None:
                    answer = TEXT["role_gone"]
                elif kind == "own":
                    name = self.caregivers[target]
                    self.send(chat_id, TEXT["role_confirm_owner"].format(name=name),
                              [[{"text": "✅ " + TEXT["role_confirm_yes"].format(name=name), "callback_data": f"ownyes:{cid}"}],
                               [{"text": "❌ " + TEXT["role_confirm_no"], "callback_data": "ownno"}]])
                    answer = ""
                elif kind == "ownyes":
                    status, _ = self.transfer_owner(chat_id, cid)
                    answer = TEXT["owner_done"].format(name=self.caregivers.get(target, "")) if status == 200 else TEXT["role_gone"]
                else:  # adm
                    status, _ = self.set_admin(chat_id, cid, True)
                    answer = TEXT["admin_done"].format(name=self.caregivers.get(target, "")) if status == 200 else TEXT["role_gone"]
            if answer and kind != "ownno":
                self.send(chat_id, answer)
            elif kind == "ownno":
                self.send(chat_id, answer)
            if cb.get("message"):   # the buttons have done their job: take them away
                try:
                    self.tg.call("editMessageReplyMarkup", chat_id=int(chat_id), message_id=cb["message"].get("message_id", 0), reply_markup={"inline_keyboard": []})
                except (TelegramError, OSError):
                    pass
        try:
            self.tg.call("answerCallbackQuery", callback_query_id=cb["id"], text="OK")
        except (TelegramError, OSError):
            pass

    def handle_callback(self, cb):
        chat_id = str(cb["message"]["chat"]["id"]) if cb.get("message") else str(cb["from"]["id"])
        data = cb.get("data", "")
        if data.split(":")[0] in ("own", "ownyes", "ownno", "adm"):
            return self._role_callback(cb, chat_id, data)
        if data.startswith("ob:") or data in ("sos:yes", "sos:no"):
            return self._wearer_callback(cb, chat_id, data)
        name = cb.get("from", {}).get("first_name", "A caregiver")
        data = cb.get("data", "")
        reply = TEXT["ack_old"]
        if chat_id not in self.caregivers:
            reply = TEXT["not_paired"]
        elif data.startswith("ack:") and self.sos and data[4:] == self.sos["id"]:
            if self.sos["acked_by"]:
                reply = TEXT["ack_done"].format(name=self.sos["acked_by"])
            else:
                self._do_ack(name)
                reply = TEXT["ack_thanks"]
        try:
            self.tg.call("answerCallbackQuery", callback_query_id=cb["id"], text=reply)
        except (TelegramError, OSError):
            pass

    def _wearer_callback(self, cb, chat_id, data):
        """The numbered buttons of the guided setup, and the SOS confirmation. Only the wearer's phone can press the second kind."""
        with self.lock:
            handled = self.onb.callback(chat_id, data) if data.startswith("ob:") else False
            if data in ("sos:yes", "sos:no") and self.wearer.identity and self.wearer.identity["chat_id"] == chat_id:
                if data == "sos:yes":
                    self._wearer_sos(chat_id)
                else:
                    self.send(chat_id, TEXT["ob_sos_cancelled"])
                handled = True
        try:
            self.tg.call("answerCallbackQuery", callback_query_id=cb["id"], text="OK" if handled else "Not available")
        except (TelegramError, OSError):
            pass

    def _do_ack(self, name):
        """Acknowledge the active SOS: stop reminders, remove buttons, tell everyone, log it."""
        with self.lock:
            self.sos["acked_by"] = name
            log(f"SOS {self.sos['id']} acknowledged by {name}")
            sos_event = self.events.get(self.sos.get("event_id"))
            if sos_event:
                self._mark_acked(sos_event, name)
            if self.telegram_enabled:
                for c, mid in self.sos["messages"]:   # remove buttons everywhere
                    try:
                        self.tg.call("editMessageReplyMarkup", chat_id=int(c), message_id=mid,
                                     reply_markup={"inline_keyboard": []})
                    except (TelegramError, OSError):
                        pass
            self.broadcast(TEXT["acked"].format(name=name, time=now_str()))

    def _mark_acked(self, sos_event, name):
        sos_event["ack"] = {"by": name, "ts": int(time.time() * 1000)}
        self._log_event("sos_ack", {"by": name, "sos_id": sos_event["id"]})

    # ---------- settings changed on the admin page ----------
    def _load_settings(self):
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(data.get("accept_mock_events"), bool):
                self.cfg["accept_mock_events"] = data["accept_mock_events"]
            if self.valid_offline_after(data.get("offline_after_sec")):
                self.cfg["offline_after_sec"] = data["offline_after_sec"]
            if self.valid_pair_code(data.get("pair_code")):
                self.cfg["pair_code"] = data["pair_code"]
            self.wearer.restore(data.get("wearer"))
        except FileNotFoundError:
            pass
        except (ValueError, AttributeError, OSError) as e:
            log(f"can't read {self.settings_path}: {e}; using the values from .env and config.json")

    @staticmethod
    def valid_offline_after(value):
        return isinstance(value, int) and not isinstance(value, bool) and 30 <= value <= 3600

    @staticmethod
    def valid_pair_code(value):
        return (isinstance(value, str) and 6 <= len(value) <= 32 and value.isascii() and value.isalnum()
                and value != PLACEHOLDERS["pair_code"])

    def _save_settings(self, what, **changes):
        """Merge the changes into settings.json (call with the lock held), so they last across restarts."""
        try:
            try:
                current = json.loads(self.settings_path.read_text(encoding="utf-8"))
            except (FileNotFoundError, ValueError):
                current = {}
            if not isinstance(current, dict):
                current = {}
            current.update(changes)
            tmp = self.settings_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
            os.replace(tmp, self.settings_path)
            return True
        except OSError as e:
            log(f"can't save {self.settings_path}: {e} ({what} lasts until the bot restarts)")
            return False

    def set_accept_mock(self, value):
        """Turn acceptance of test data (source "mock") on or off, and keep the choice across restarts."""
        with self.lock:
            self.cfg["accept_mock_events"] = bool(value)
            if not value:
                if self.fix_source == "mock":
                    self.fix = self.fix_accuracy = self.fix_source = None
                if self.source == "mock":
                    self.battery = None
                    self.low_batt_alerted = False
            self._save_settings("the choice", accept_mock_events=bool(value))
            log(f"test data from the fake device is now {'accepted' if value else 'refused'}")

    def set_offline_after(self, seconds):
        """How long without any event before caregivers are told the device is offline (30 to 3600 s)."""
        with self.lock:
            self.cfg["offline_after_sec"] = int(seconds)
            self._save_settings("the choice", offline_after_sec=int(seconds))
            log(f"the device now counts as offline after {int(seconds)} s without an event")

    def set_pair_code(self, code=None):
        """Replace the pair code (a new 6-digit one when none is given). Caregivers already paired stay paired.
        Returns the new code. The code is never logged."""
        with self.lock:
            code = code or f"{secrets.randbelow(10 ** 6):06d}"
            self.cfg["pair_code"] = code
            self._save_settings("the new pair code", pair_code=code)
            log("the pair code was changed on the Admin page")
            return code

    def admin_settings(self):
        return {"accept_mock_events": bool(self.cfg.get("accept_mock_events")),
                "offline_after_sec": int(self.cfg.get("offline_after_sec", 90))}

    # ---------- admin page (docs/PROTOCOL.md section 6.6) ----------
    def is_admin(self, chat_id):
        configured = {str(c) for c in self.cfg.get("admin_chat_ids", [])}
        return chat_id in self.caregivers and (chat_id == self.owner or chat_id in self.admins or chat_id in configured)

    @staticmethod
    def caregiver_id(chat_id):
        """A short id for the admin page, so Telegram chat ids never reach the app."""
        return hashlib.sha256(("pathguide-caregiver:" + chat_id).encode()).hexdigest()[:10]

    def local_session(self):
        """Who a request from this computer is, when sign-in is skipped for it: the owner, or "This computer" before anyone has paired."""
        owner = self.owner
        return {"id": "local", "chat_id": owner or "local", "name": self.caregivers.get(owner, "This computer") if owner else "This computer",
                "created": 0, "local": True}

    def role_of(self, chat_id):
        if chat_id == self.owner:
            return "owner"
        return "admin" if self.is_admin(chat_id) else "guardian"

    def set_admin(self, actor_chat_id, caregiver_id, make_admin):
        """Make a paired caregiver an admin, or take it away. Returns (http status, message).

        Any admin can add an admin. Only the owner can remove one, the owner can never be changed, and
        an admin who comes from admin_chat_ids in config.json is changed there, not here."""
        with self.lock:
            target = next((c for c in self.caregivers if self.caregiver_id(c) == caregiver_id), None)
            if target is None:
                return 404, "no such caregiver"
            if target == self.owner:
                return 403, "the owner is always an admin and cannot be changed"
            if make_admin:
                if self.is_admin(target):
                    return 200, "already an admin"
                self.admins.add(target)
                self._save_caregivers()
                log(f"{self.caregivers.get(actor_chat_id, 'This computer')} made {self.caregivers[target]} an admin")
                self.send(target, TEXT["you_are_admin"].format(by=self.caregivers.get(actor_chat_id, "the PathGuide owner")))
                return 200, "now an admin"
            if actor_chat_id != self.owner:
                return 403, "only the owner can remove an admin"
            if str(target) in {str(c) for c in self.cfg.get("admin_chat_ids", [])}:
                return 400, "this admin is set in .env (PATHGUIDE_ADMIN_CHAT_IDS) or config.json; change it there"
            if target not in self.admins:
                return 200, "was not an admin"
            self.admins.discard(target)
            self._save_caregivers()
            log(f"{self.caregivers.get(actor_chat_id, 'This computer')} removed {self.caregivers[target]} as an admin")
            self.send(target, TEXT["you_not_admin"])
            return 200, "no longer an admin"

    def transfer_owner(self, actor_chat_id, caregiver_id):
        """The owner hands ownership to another paired caregiver. The old owner stays an admin (and can then /unpair).
        Returns (http status, message)."""
        with self.lock:
            if actor_chat_id != self.owner:
                return 403, "only the owner can hand over ownership"
            target = next((c for c in self.caregivers if self.caregiver_id(c) == caregiver_id), None)
            if target is None:
                return 404, "no such caregiver"
            if target == self.owner:
                return 400, "that caregiver is already the owner"
            old = self.owner
            self.owner = target
            self.admins.add(old)         # the old owner stays an admin
            self._save_caregivers()
            old_name = self.caregivers.get(old, "The previous owner")
            log(f"{old_name} handed ownership to {self.caregivers[target]}")
            self.send(target, TEXT["owner_new"].format(by=old_name))
            return 200, "now the owner"

    def setup_checks(self, app_served):
        """What still needs doing before real use. Each item: id, state (ok, warn, todo), label, detail. No secrets."""
        cfg, now = self.cfg, time.time()
        real = self.seen.get("gps")
        host = cfg["listen_host"]
        code, key = cfg.get("pair_code", ""), cfg.get("device_key", "")
        pair_ok = len(code) >= 6 and code != PLACEHOLDERS["pair_code"]
        pair_detail = ("Long enough." if pair_ok else "Still the example pair code from the repository, which everyone can read. Change pair_code." if code == PLACEHOLDERS["pair_code"]
                       else "Under 6 characters. Anyone who finds the bot could guess it. Use a longer pair_code.")
        auth_state, auth_detail = {
            "always": ("ok", "Everyone signs in with a code from Telegram."),
            "auto": ("ok", "This computer skips sign-in. Phones and other computers sign in with a code from Telegram. "
                           "Anything that arrives through a tunnel or proxy counts as another computer."),
            "off": ("warn", "Sign-in is off. That is only safe because the bot answers nothing but this computer."),
            "open": ("ok", "No sign-in: anyone who opens the link is let in as the owner."),
        }[cfg.get("auth_mode", "auto")]
        key_ok = bool(key) and not key.startswith("change-this")
        key_detail = ("Set. The PathGuide server must send it as X-Device-Key." if key_ok else "Not set, or still the example value from the repository: any device on the network can post events. Set device_key.")
        checks = [
            ("telegram", "ok" if self.telegram_enabled else "todo", "Telegram bot",
             "The bot token is set." if self.telegram_enabled else "Optional: Telegram is off (local-only mode). Set PATHGUIDE_BOT_TOKEN in .env for Telegram alerts."),
            ("caregivers", "ok" if self.caregivers else "todo", "Caregivers",
             f"{len(self.caregivers)} paired." if self.caregivers else "Nobody is paired. Send /start and the pair code to the bot in Telegram."),
            ("pair_code", "ok" if pair_ok else "warn", "Pair code", pair_detail),
            ("device_key", "ok" if key_ok else "warn", "Device key", key_detail),
            ("auth", auth_state, "Sign-in", auth_detail),
            ("network", "ok" if host in ("127.0.0.1", "localhost", "::1") else "warn", "Who can reach the bot",
             "Only this computer (a tunnel connects locally)." if host in ("127.0.0.1", "localhost", "::1") else f"It listens on {host}: anyone on the same Wi-Fi can reach it."),
            ("app", "ok" if app_served else "warn", "Guardian app",
             "Built and served by the bot." if app_served else "mobile/dist is missing. Run npm run build in mobile/."),
            ("real_events", "ok" if real and now - real < 600 else "todo", "Events from the real device",
             f"Last one {int(now - real)} s ago." if real else "None yet. Point the PathGuide server at this bot (see alerts/README.md)."),
            ("test_data", "warn" if cfg.get("accept_mock_events") else "ok", "Test data",
             "Test data from the fake device is accepted. Turn it off for real use." if cfg.get("accept_mock_events") else "Refused: only real events are accepted."),
        ]
        return [{"id": i, "state": st, "label": lb, "detail": d} for i, st, lb, d in checks]

    def admin_overview(self, session, app_served):
        with self.lock:
            now = time.time()
            ago = lambda ts: int(now - ts) if ts else None
            phones = [{**{k: v for k, v in p.items() if k != "chat_id"}, "admin": self.is_admin(p["chat_id"]),
                       "role": self.role_of(p["chat_id"]), "current": p["id"] == session["id"]}
                      for p in self.pairing.list_sessions()]
            configured = {str(c) for c in self.cfg.get("admin_chat_ids", [])}
            return {
                "v": 1,
                "checks": self.setup_checks(app_served),
                "phones": phones,
                "me": {"owner": bool(session.get("local")) or session["chat_id"] == self.owner},
                "caregivers": [{"id": self.caregiver_id(c), "name": n, "role": self.role_of(c), "admin": self.is_admin(c),
                                "via_config": c in configured} for c, n in self.caregivers.items()],
                "device": {"online": bool(self.last_seen and not self.offline_alerted),
                           "last_event_ago": ago(self.last_seen), "last_real_ago": ago(self.seen.get("gps")),
                           "last_test_ago": ago(self.seen.get("mock")), "battery": self.battery},
                "settings": self.admin_settings(),
                "wearer": self.wearer.overview(),
                "routes": self.routes.status(),
            }

    def admin_test_event(self, what):
        """The test buttons of the guardian app: raise a simulated event as if the simulated wearer did. Returns (status, reply)."""
        if what not in ("sos", "hazard", "battery"):
            return 400, {"ok": False, "error": 'send {"what": "sos", "hazard" or "battery"}'}
        if not self.cfg.get("accept_mock_events"):
            return 400, {"ok": False, "error": "test data is turned off (Admin > Device > Accept test data)"}
        where = {"lat": self.fix[0], "lon": self.fix[1]} if self.fix else {}
        event = {"sos": {"type": "sos"}, "hazard": {"type": "hazard", "hazard": "obstacle_close", "distance_cm": 90},
                 "battery": {"type": "heartbeat", "battery": 15}}[what]
        self.handle_event({**event, **where, "source": "mock"})
        return 200, {"ok": True}

    def send_test_message(self):
        """A plain message to every paired caregiver, to prove that caregiver alerts reach Telegram."""
        with self.lock:
            delivered = self.broadcast(TEXT["admin_test"])
            return {"sent": len(delivered), "caregivers": len(self.caregivers)}

    # ---------- guardian app (docs/PROTOCOL.md section 6) ----------
    def _log_event(self, etype, detail=None):
        """Add a feed event with the latest known position and battery. Call with the lock held."""
        lat, lon = (self.fix[0], self.fix[1]) if self.fix else (None, None)
        event = self.events.add(etype, lat, lon, self.battery, detail)
        event.update(source=self.source, location_source=self.fix_source,
                     location_ts=int(self.fix[2] * 1000) if self.fix else None)
        return event

    def app_state(self):
        with self.lock:
            fix = None
            if self.fix:
                lat, lon, ts = self.fix
                fix = {"v": 1, "ts": int(ts * 1000), "lat": lat, "lon": lon,
                       "accuracy_m": self.fix_accuracy, "battery": self.battery,
                       "source": self.fix_source or "gps"}
            return {"v": 1, "server_ts": int(time.time() * 1000), "fix": fix,
                    "online": bool(self.last_seen and not self.offline_alerted),
                    "battery": self.battery, "source": self.source,
                    "phone_location": self.wearer.overview(),
                    "sos_active": bool(self.sos and not self.sos["acked_by"])}

    def app_events(self, since_id=""):
        with self.lock:
            return {"v": 1, "events": [dict(e) for e in self.events.since(since_id)]}

    def ack_from_app(self, event_id, name):
        """A guardian taps "I'm responding" in the app. Returns the SOS event, or None if there is no such SOS."""
        with self.lock:
            event = self.events.get(event_id)
            if not event or event["type"] != "sos":
                return None
            if event["ack"]:
                return dict(event)  # already acknowledged: same answer, no second message
            if self.sos and self.sos.get("event_id") == event_id and not self.sos["acked_by"]:
                self._do_ack(name)
            else:
                self._mark_acked(event, name)  # an older SOS; Telegram has nothing left to update
            return dict(event)

    def status_json(self):
        with self.lock:
            return {"ok": True, "caregivers": len(self.caregivers),
                    "last_seen": self.last_seen, "fix": self.fix, "battery": self.battery,
                    "source": self.source,
                    "sos_active": bool(self.sos and not self.sos["acked_by"])}
