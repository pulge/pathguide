#!/usr/bin/env python3
"""
End-to-end test of alert_bot.py against a fake Telegram Bot API (no internet).

    python tests/test_alert_bot.py
"""

import http.client
import json
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import alert_bot  # noqa: E402
from pathguide_alerts.pairing import AppPairing  # noqa: E402

TOKEN = "123:TEST"


def parse_multipart(ctype, raw):
    """The fields of a multipart/form-data upload, and the uploaded file's name and size under "_file"."""
    import email
    msg = email.message_from_bytes(b"MIME-Version: 1.0\r\nContent-Type: " + ctype.encode() + b"\r\n\r\n" + raw)
    params = {}
    for part in msg.walk():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        data = part.get_payload(decode=True) or b""
        if part.get_filename():
            params["_file"] = {"field": name, "filename": part.get_filename(), "size": len(data)}
        else:
            value = data.decode("utf-8")
            params[name] = int(value) if name == "chat_id" and value.lstrip("-").isdigit() else value
    return params


class FakeTelegram:
    """Records every Bot API call; serves queued updates to getUpdates."""

    def __init__(self):
        self.calls, self.updates, self.next_id, self.msg_id = [], [], 1, 100
        self.cond = threading.Condition()
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                method = self.path.rsplit("/", 1)[-1]
                body = self.rfile.read(int(self.headers["Content-Length"]))
                ctype = self.headers.get("Content-Type", "")
                params = parse_multipart(ctype, body) if ctype.startswith("multipart/form-data") else json.loads(body)
                result = fake.handle(method, params)
                body = json.dumps({"ok": True, "result": result}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def handle(self, method, params):
        if method == "getUpdates":
            with self.cond:
                pending = [u for u in self.updates if u["update_id"] >= params.get("offset", 0)]
                if not pending:
                    self.cond.wait(timeout=0.3)
                return [u for u in self.updates if u["update_id"] >= params.get("offset", 0)]
        with self.cond:
            self.calls.append((method, params))
            self.msg_id += 1
            return {"message_id": self.msg_id}

    def push(self, kind, payload):
        with self.cond:
            self.updates.append({"update_id": self.next_id, kind: payload})
            self.next_id += 1
            self.cond.notify_all()

    def text(self, chat_id, text, name="Ana"):
        self.push("message", {"chat": {"id": chat_id}, "from": {"first_name": name}, "text": text})

    def tap(self, chat_id, data, name="Ana"):
        self.push("callback_query", {"id": "cb1", "data": data, "from": {"first_name": name},
                                     "message": {"chat": {"id": chat_id}, "message_id": 1}})

    def sent(self, method=None, chat_id=None):
        return [p for m, p in list(self.calls)
                if (method is None or m == method) and (chat_id is None or p.get("chat_id") == chat_id)]

    def texts(self, chat_id):
        return [p["text"] for p in self.sent("sendMessage", chat_id)]


def wait_for(cond, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class AlertBotTest(unittest.TestCase):
    def setUp(self):
        self.tg = FakeTelegram()
        self.tmp = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.tmp.name) / "app"
        self.app_dir.mkdir()
        (self.app_dir / "index.html").write_text("<html>guardian app</html>", encoding="utf-8")
        (self.app_dir / "sw.js").write_text("// sw", encoding="utf-8")
        cfg = dict(alert_bot.DEFAULTS, bot_token=TOKEN, pair_code="4821", device_key="k3y",
                   listen_port=0, telegram_api=self.tg.url, poll_timeout_sec=1,
                   offline_after_sec=2, sos_repeat_sec=1, sos_max_repeats=2,
                   auth_mode="always", guardians_file=str(Path(self.tmp.name) / "guardians.json"), app_dir=str(self.app_dir),
                   settings_file=str(Path(self.tmp.name) / "settings.json"),
                   routes_file=str(Path(self.tmp.name) / "routes.json"),
                   voice_dir=str(self.make_voice_dir()), route_learning=False,
                   data_file=str(Path(self.tmp.name) / "caregivers.json"))
        self.bot, self.server = alert_bot.start(cfg)
        self.events = f"http://127.0.0.1:{self.server.server_port}/event"
        self.token = None
        self.token = self.sign_in("900", "Gia")

    def make_voice_dir(self):
        from pathguide_alerts.onboarding import VOICE_STEPS
        d = Path(self.tmp.name) / "voice"
        d.mkdir()
        for name in VOICE_STEPS:
            (d / f"{name}.ogg").write_bytes(b"OggS" + name.encode())
        return d

    def tearDown(self):
        self.bot.stop_event.set()
        self.server.shutdown()
        self.tg.server.shutdown()
        self.tmp.cleanup()

    def post(self, event, key="k3y"):
        req = urllib.request.Request(self.events, data=json.dumps(event).encode(),
                                     headers={"Content-Type": "application/json", "X-Device-Key": key})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def api(self, method, path, token="auto", body=None):
        """Call the guardian app API. Returns (status, parsed JSON or raw bytes)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        token = self.token if token == "auto" else token
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        data = json.dumps(body).encode() if body is not None else None
        if data:
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        if resp.getheader("Content-Type", "").startswith("application/json"):
            return resp.status, json.loads(raw)
        return resp.status, raw

    def sign_in(self, chat_id, name):
        """Sign a guardian phone in through the real flow: a code, then POST /api/pair. Returns the token."""
        code = self.bot.pairing.issue(chat_id, name)
        status, body = self.api("POST", "/api/pair", token=None, body={"code": f"PG-{code}"})
        self.assertEqual(status, 200)
        return body["token"]

    def pair(self, chat_id, name="Ana"):
        self.tg.text(chat_id, "/start 4821", name)
        self.assertTrue(wait_for(lambda: str(chat_id) in self.bot.caregivers))

    def test_pairing_requires_code(self):
        self.tg.text(1, "/start")
        self.tg.text(1, "/start 0000")
        self.tg.text(1, "/where")
        self.assertTrue(wait_for(lambda: len(self.tg.texts(1)) == 3))
        self.assertNotIn("1", self.bot.caregivers)
        self.assertIn("incorrect", self.tg.texts(1)[1])
        self.assertIn("not paired", self.tg.texts(1)[2])
        self.pair(1)
        saved = json.loads(Path(self.bot.data_path).read_text())
        self.assertEqual(saved["caregivers"], {"1": "Ana"})

    def test_device_key_and_validation(self):
        self.assertEqual(self.post({"type": "heartbeat"}, key="wrong"), 401)
        self.assertEqual(self.post({"type": "dance"}), 400)
        self.assertEqual(self.post({"type": "location", "lat": 14.6}), 400)
        self.assertEqual(self.post({"type": "location", "lat": 999, "lon": 1}), 400)
        self.assertEqual(self.post({"type": "location", "lat": 14.6, "lon": 121.0}), 200)

    def test_hazard_event_and_suppression(self):
        self.pair(1)
        haz = {"type": "hazard", "hazard": "obstacle_close", "distance_cm": 90, "source": "mock"}
        self.assertEqual(self.post(dict(haz, hazard="bogus")), 400)
        self.assertEqual(self.post(dict(haz, distance_cm=-5)), 400)
        self.assertEqual(self.post(dict(haz, source="radio")), 400)
        self.assertEqual(self.post({"type": "heartbeat", "accuracy_m": -1}), 400)
        self.assertEqual(self.post({"type": "heartbeat", "accuracy_m": None, "source": "gps"}), 200)
        self.assertEqual(self.post(haz), 200)
        self.assertTrue(wait_for(lambda: any("Obstacle warning" in t for t in self.tg.texts(1))))
        msg = [t for t in self.tg.texts(1) if "Obstacle warning" in t][0]
        self.assertTrue(msg.startswith("[TEST] "))
        self.assertIn("about 90 cm ahead", msg)
        self.assertEqual(self.post(haz), 200)  # repeat inside the window: accepted, not pushed again
        time.sleep(0.5)
        self.assertEqual(sum("Obstacle warning" in t for t in self.tg.texts(1)), 1)
        self.assertEqual(self.bot.status_json()["source"], "mock")

    def test_camera_ai_hazard_kinds_are_accepted_worded_as_guesses_and_held_per_kind(self):
        self.pair(1)
        for kind in ("vehicle_ahead", "stairs_ahead", "crowd_ahead"):
            self.assertEqual(self.post({"type": "hazard", "hazard": kind}), 200)
        self.assertEqual(self.post({"type": "hazard", "hazard": "meteor_ahead"}), 400)
        self.assertTrue(wait_for(lambda: sum("AI guess" in t for t in self.tg.texts(1)) == 3))
        texts = " ".join(self.tg.texts(1))
        for words in ("Possible vehicle nearby", "Possible stairs or a drop ahead", "Possible crowd ahead"):
            self.assertIn(words, texts)
        self.assertNotIn("Obstacle warning", texts)   # not worded as the LiDAR's obstacle warning
        self.assertEqual(self.post({"type": "hazard", "hazard": "vehicle_ahead"}), 200)   # repeat of one kind inside the window
        time.sleep(0.5)
        self.assertEqual(sum("Possible vehicle nearby" in t for t in self.tg.texts(1)), 1)
        _, feed = self.api("GET", "/api/events")
        self.assertEqual([e["detail"] for e in feed["events"]], [{"hazard": "vehicle_ahead"}, {"hazard": "stairs_ahead"}, {"hazard": "crowd_ahead"}])

    def test_app_api_needs_a_signed_in_guardian(self):
        self.assertEqual(self.api("GET", "/api/state", token=None)[0], 401)
        self.assertEqual(self.api("GET", "/api/state", token="nope")[0], 401)
        self.assertEqual(self.api("GET", "/api/events", token=None)[0], 401)
        self.assertEqual(self.api("POST", "/api/events/0000000000000-000001/ack", token=None, body={})[0], 401)
        status, state = self.api("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertIsNone(state["fix"])
        self.assertFalse(state["online"])  # nothing heard from the device yet

    def test_health_hides_the_location_without_a_token(self):
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338})
        status, public = self.api("GET", "/health", token=None)
        self.assertEqual((status, public), (200, {"ok": True}))
        status, full = self.api("GET", "/health")
        self.assertEqual(full["fix"][:2], [14.597, 121.0338])

    def test_app_state_matches_the_fix_contract(self):
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338, "battery": 80,
                   "accuracy_m": 6.5, "source": "mock"})
        _, state = self.api("GET", "/api/state")
        fix = state["fix"]
        self.assertEqual((fix["v"], fix["lat"], fix["lon"], fix["accuracy_m"], fix["battery"], fix["source"]),
                         (1, 14.597, 121.0338, 6.5, 80, "mock"))
        self.assertLess(abs(state["server_ts"] - fix["ts"]), 5000)  # both milliseconds since the epoch
        self.assertTrue(state["online"])
        self.assertEqual(state["source"], "mock")

    def test_feed_events_and_since(self):
        self.pair(1)
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338, "battery": 50})
        self.post({"type": "sos"})
        self.post({"type": "hazard", "hazard": "obstacle_close", "distance_cm": 90})
        self.post({"type": "heartbeat", "battery": 15})
        _, feed = self.api("GET", "/api/events")
        events = feed["events"]
        self.assertEqual([e["type"] for e in events], ["sos", "hazard", "low_battery"])  # oldest first
        self.assertEqual([e["severity"] for e in events], ["critical", "warning", "warning"])
        sos = events[0]
        self.assertEqual((sos["lat"], sos["lon"], sos["battery"], sos["ack"]), (14.597, 121.0338, 50, None))
        self.assertEqual(events[1]["detail"], {"hazard": "obstacle_close", "distance_cm": 90})
        self.assertEqual(events[2]["detail"], {"pct": 15})
        self.assertEqual([e["id"] for e in events], sorted(e["id"] for e in events))
        self.assertEqual(len({e["id"] for e in events}), 3)
        _, newer = self.api("GET", f"/api/events?since={events[1]['id']}")
        self.assertEqual([e["type"] for e in newer["events"]], ["low_battery"])
        self.assertEqual(self.api("GET", f"/api/events?since={events[2]['id']}")[1]["events"], [])

    def test_offline_and_online_reach_the_feed(self):
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338})
        self.assertTrue(wait_for(lambda: self.api("GET", "/api/state")[1]["online"] is False, 6))
        self.post({"type": "heartbeat"})
        types = [e["type"] for e in self.api("GET", "/api/events")[1]["events"]]
        self.assertEqual(types, ["offline", "online"])
        self.assertTrue(self.api("GET", "/api/state")[1]["online"])

    def test_app_can_acknowledge_an_sos_once(self):
        self.pair(1, "Ana")
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338})
        self.post({"type": "sos"})
        sos = self.api("GET", "/api/events")[1]["events"][0]
        # the name comes from the sign-in (Gia), whatever the request says
        self.assertEqual(self.api("POST", f"/api/events/{sos['id']}/ack", body={"by": "Mallory"})[0], 200)
        self.assertTrue(wait_for(lambda: any("Gia is responding" in t for t in self.tg.texts(1))))
        events = self.api("GET", "/api/events")[1]["events"]
        self.assertEqual([e["type"] for e in events], ["sos", "sos_ack"])
        self.assertEqual(events[0]["ack"]["by"], "Gia")
        self.assertEqual(events[1]["detail"], {"by": "Gia", "sos_id": sos["id"]})
        self.assertFalse(self.bot.status_json()["sos_active"])  # reminders stop, as with the Telegram button
        # a second tap is harmless: same answer, no second message, no second event
        status, again = self.api("POST", f"/api/events/{sos['id']}/ack", body={"by": "Cy"})
        self.assertEqual((status, again["event"]["ack"]["by"]), (200, "Gia"))
        self.assertEqual(len(self.api("GET", "/api/events")[1]["events"]), 2)
        self.assertEqual(sum("is responding" in t for t in self.tg.texts(1)), 1)
        # only an SOS can be acknowledged
        self.assertEqual(self.api("POST", f"/api/events/{events[1]['id']}/ack", body={})[0], 404)
        self.assertEqual(self.api("POST", "/api/events/not-an-id/ack", body={})[0], 404)

    def test_telegram_ack_shows_in_the_feed(self):
        self.pair(1, "Ana")
        self.post({"type": "sos"})
        sos_msg = [p for p in self.tg.sent("sendMessage", 1) if "asking for help" in p["text"]][0]
        self.tg.tap(1, sos_msg["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "Ana")
        self.assertTrue(wait_for(lambda: len(self.api("GET", "/api/events")[1]["events"]) == 2))
        events = self.api("GET", "/api/events")[1]["events"]
        self.assertEqual(events[0]["ack"]["by"], "Ana")
        self.assertEqual(events[1]["type"], "sos_ack")

    def test_appcode_from_telegram_signs_a_phone_in_once(self):
        self.pair(1, "Ana")
        self.tg.text(1, "/appcode")
        self.assertTrue(wait_for(lambda: any("Guardian app code: PG-" in t for t in self.tg.texts(1))))
        msg = [t for t in self.tg.texts(1) if "Guardian app code" in t][0]
        code = re.search(r"PG-(\d{4})", msg).group(1)
        # typed any way a person might: with the prefix, lowercase, or just the digits with a space
        status, body = self.api("POST", "/api/pair", token=None, body={"code": f"pg-{code}"})
        self.assertEqual((status, body["name"]), (200, "Ana"))
        self.assertEqual(self.api("GET", "/api/state", token=body["token"])[0], 200)
        # a code works once
        self.assertEqual(self.api("POST", "/api/pair", token=None, body={"code": code})[0], 401)

    def test_wrong_codes_expire_and_cancel(self):
        pairing = self.bot.pairing
        code = pairing.issue("1", "Ana")
        wrong = "0000" if code != "0000" else "1111"
        for _ in range(5):  # five wrong guesses cancel the waiting code, even for the right one afterwards
            self.assertEqual(self.api("POST", "/api/pair", token=None, body={"code": wrong})[0], 401)
        self.assertEqual(self.api("POST", "/api/pair", token=None, body={"code": code})[0], 401)
        fresh = pairing.issue("1", "Ana")
        self.assertEqual(self.api("POST", "/api/pair", token=None, body={"code": fresh})[0], 200)
        expired = pairing.issue("1", "Ana")
        pairing.codes[expired]["expires"] = 0  # ten minutes have passed
        self.assertEqual(self.api("POST", "/api/pair", token=None, body={"code": expired})[0], 401)
        self.assertEqual(self.api("POST", "/api/pair", token=None, body={})[0], 400)
        self.assertEqual(self.api("POST", "/api/pair", token=None, body={"code": 5})[0], 400)

    def test_a_new_code_replaces_the_callers_old_one(self):
        first = self.bot.pairing.issue("1", "Ana")
        second = self.bot.pairing.issue("1", "Ana")
        if first != second:
            self.assertIsNone(self.bot.pairing.redeem(first))
        self.assertIsNotNone(self.bot.pairing.redeem(second))

    def test_appcode_needs_pairing_and_unpair_signs_phones_out(self):
        self.tg.text(7, "/appcode")
        self.assertTrue(wait_for(lambda: any("not paired" in t for t in self.tg.texts(7))))
        self.pair(5, "Owner")  # the first caregiver is the owner and cannot unpair; Ana is a regular caregiver
        self.pair(1, "Ana")
        token = self.sign_in("1", "Ana")
        self.assertEqual(self.api("GET", "/api/state", token=token)[0], 200)
        self.tg.text(1, "/unpair")
        self.assertTrue(wait_for(lambda: self.api("GET", "/api/state", token=token)[0] == 401))
        self.assertEqual(self.api("GET", "/api/state")[0], 200)  # Gia, paired separately, is unaffected

    def test_sign_ins_survive_a_restart_and_store_no_tokens(self):
        path = self.bot.pairing.path
        self.assertEqual(AppPairing(path).check(self.token)["name"], "Gia")
        self.assertNotIn(self.token, path.read_text(encoding="utf-8"))
        self.assertIsNone(AppPairing(path).check("not-a-token"))

    def test_sign_out_ends_only_that_phone(self):
        other = self.sign_in("901", "Hal")
        self.assertEqual(self.api("POST", "/api/signout", token=other, body={})[0], 200)
        self.assertEqual(self.api("GET", "/api/state", token=other)[0], 401)
        self.assertEqual(self.api("GET", "/api/state")[0], 200)  # Gia's phone is still signed in
        self.assertEqual(self.api("POST", "/api/signout", token=other, body={})[0], 401)  # already signed out
        self.assertIsNone(AppPairing(self.bot.pairing.path).check(other))  # and it stays signed out after a restart

    def test_first_caregiver_is_admin_and_admin_calls_are_admins_only(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.assertEqual(self.api("GET", "/api/state", token=ana)[1]["me"], {"name": "Ana", "admin": True, "owner": True, "local": False})
        self.assertEqual(self.api("GET", "/api/state", token=ben)[1]["me"], {"name": "Ben", "admin": False, "owner": False, "local": False})
        self.assertEqual(self.api("GET", "/api/state")[1]["me"], {"name": "Gia", "admin": False, "owner": False, "local": False})  # not paired in Telegram
        self.assertTrue(wait_for(lambda: any("PathGuide owner" in t for t in self.tg.texts(1))))
        self.assertFalse(any("PathGuide owner" in t for t in self.tg.texts(2)))
        self.assertEqual(self.api("GET", "/api/admin/overview", token=None)[0], 401)
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ben)[0], 403)
        for method, path, body in [("POST", "/api/admin/test-message", {}), ("POST", "/api/admin/settings", {"accept_mock_events": False}),
                                   ("POST", "/api/admin/sessions/0123456789/revoke", {})]:
            self.assertEqual(self.api(method, path, token=ben, body=body)[0], 403, path)
        self.assertTrue(self.bot.cfg["accept_mock_events"])  # nothing changed
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ana)[0], 200)
        saved = json.loads(Path(self.bot.data_path).read_text())
        self.assertEqual((saved["owner"], saved["admins"]), ("1", ["1"]))
        again = self.bot.__class__(self.bot.cfg)
        self.assertEqual((again.owner, again.admins), ("1", {"1"}))  # the owner survives a restart

    def test_admin_overview_has_the_setup_checks_and_no_secrets(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338, "battery": 50, "source": "mock"})
        status, ov = self.api("GET", "/api/admin/overview", token=ana)
        self.assertEqual(status, 200)
        checks = {c["id"]: c for c in ov["checks"]}
        self.assertEqual({k: checks[k]["state"] for k in ("telegram", "caregivers", "pair_code", "device_key", "network", "app", "real_events", "test_data")},
                         {"telegram": "ok", "caregivers": "ok", "pair_code": "warn",  # the test pair code is 4 characters
                          "device_key": "ok", "network": "ok", "app": "ok", "real_events": "todo", "test_data": "warn"})
        self.assertEqual(sorted((p["name"], p["admin"], p["current"]) for p in ov["phones"]), [("Ana", True, True), ("Gia", False, False)])  # order within one second is not meaningful
        self.assertEqual([(c["name"], c["role"]) for c in ov["caregivers"]], [("Ana", "owner")])
        self.assertEqual(ov["me"], {"owner": True})
        self.assertIsNone(ov["device"]["last_real_ago"])
        self.assertLess(ov["device"]["last_test_ago"], 5)
        self.assertTrue(ov["settings"]["accept_mock_events"])
        blob = json.dumps(ov)
        for secret in (TOKEN, "4821", "k3y", ana, self.token):  # bot token, pair code, device key, session tokens
            self.assertNotIn(secret, blob)
        self.assertNotIn("chat_id", blob)  # Telegram ids stay on the server
        self.post({"type": "heartbeat", "source": "gps", "lat": 14.597, "lon": 121.0338})
        again = {c["id"]: c["state"] for c in self.api("GET", "/api/admin/overview", token=ana)[1]["checks"]}
        self.assertEqual(again["real_events"], "ok")  # a real event has now been seen

    def test_setup_check_flags_the_public_example_values(self):
        self.bot.cfg["pair_code"] = "482193"
        self.bot.cfg["device_key"] = "change-this-to-a-long-random-string"
        checks = {c["id"]: c for c in self.bot.setup_checks(True)}
        self.assertEqual((checks["pair_code"]["state"], checks["device_key"]["state"]), ("warn", "warn"))
        self.assertIn("example", checks["pair_code"]["detail"])
        self.assertIn("example", checks["device_key"]["detail"])
        self.bot.cfg["pair_code"], self.bot.cfg["device_key"] = "135790", "a-real-long-random-key"
        checks = {c["id"]: c["state"] for c in self.bot.setup_checks(True)}
        self.assertEqual((checks["pair_code"], checks["device_key"]), ("ok", "ok"))

    def test_admin_can_sign_out_another_phone(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        phones = self.api("GET", "/api/admin/overview", token=ana)[1]["phones"]
        gia = next(p for p in phones if p["name"] == "Gia")
        self.assertEqual(self.api("POST", f"/api/admin/sessions/{gia['id']}/revoke", token=ana, body={})[0], 200)
        self.assertEqual(self.api("GET", "/api/state")[0], 401)  # Gia's phone is out
        self.assertEqual(self.api("GET", "/api/state", token=ana)[0], 200)
        self.assertEqual(self.api("POST", f"/api/admin/sessions/{gia['id']}/revoke", token=ana, body={})[0], 404)  # already gone
        self.assertEqual(self.api("POST", "/api/admin/sessions/zz/revoke", token=ana, body={})[0], 404)

    def test_admin_can_turn_test_data_off_and_it_stays_off(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.assertEqual(self.post({"type": "heartbeat", "source": "mock"}), 200)
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"accept_mock_events": "no"})[0], 400)
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"accept_mock_events": False})[0], 200)
        self.assertEqual(self.post({"type": "heartbeat", "source": "mock"}), 400)
        self.assertFalse(self.api("GET", "/api/admin/overview", token=ana)[1]["settings"]["accept_mock_events"])
        self.bot.cfg["accept_mock_events"] = True  # as if the bot restarted with config.json saying true
        self.bot._load_settings()
        self.assertFalse(self.bot.cfg["accept_mock_events"])  # the admin's choice wins over config.json

    def test_admin_can_change_how_long_before_the_device_counts_as_offline(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        settings = lambda: self.api("GET", "/api/admin/overview", token=ana)[1]["settings"]
        for bad in (29, 3601, True, "90", 90.5, None):
            self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"offline_after_sec": bad})[0], 400, bad)
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={})[0], 400)
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"offline_after_sec": 120, "pair_code": "x"})[0], 400)  # no other setting can be sent
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ben, body={"offline_after_sec": 120})[0], 403)
        self.assertEqual(settings()["offline_after_sec"], 2)  # nothing changed so far (the test bot starts at 2 s)
        status, body = self.api("POST", "/api/admin/settings", token=ana, body={"offline_after_sec": 120})
        self.assertEqual((status, body["settings"]), (200, {"accept_mock_events": True, "offline_after_sec": 120}))
        self.assertEqual((self.bot.cfg["offline_after_sec"], settings()["offline_after_sec"]), (120, 120))
        # both settings in one call, and the choice survives a restart
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"accept_mock_events": False, "offline_after_sec": 45})[0], 200)
        self.bot.cfg["offline_after_sec"], self.bot.cfg["accept_mock_events"] = 90, True
        self.bot._load_settings()
        self.assertEqual((self.bot.cfg["offline_after_sec"], self.bot.cfg["accept_mock_events"]), (45, False))
        Path(self.bot.settings_path).write_text('{"offline_after_sec": 5, "pair_code": "123"}', encoding="utf-8")  # a hand-edited file with bad values
        self.bot._load_settings()
        self.assertEqual((self.bot.cfg["offline_after_sec"], self.bot.cfg["pair_code"]), (45, "4821"))

    def test_only_the_owner_can_change_the_pair_code_and_it_is_not_shown_again(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{self.caregiver_ids(ana)['Ben']}/admin", token=ana, body={"admin": True})[0], 200)  # Ben is an admin, not the owner
        self.assertEqual(self.api("POST", "/api/admin/pair-code", token=ben, body={})[0], 403)
        self.assertEqual(self.api("POST", "/api/admin/pair-code", token=None, body={})[0], 401)
        self.assertEqual(self.bot.cfg["pair_code"], "4821")
        for bad in ("12345", "x" * 33, "12 345", "pass-word", "482193", 123456, ["123456"]):
            self.assertEqual(self.api("POST", "/api/admin/pair-code", token=ana, body={"code": bad})[0], 400, bad)
        self.assertEqual(self.bot.cfg["pair_code"], "4821")
        # a generated code
        status, body = self.api("POST", "/api/admin/pair-code", token=ana, body={})
        new = body["code"]
        self.assertEqual((status, len(new), new.isdigit(), new == "4821"), (200, 6, True, False))
        self.assertEqual(self.bot.cfg["pair_code"], new)
        self.tg.text(7, "/start 4821", "Cy")  # the old code no longer pairs a new caregiver
        self.tg.text(8, "/start " + new, "Dee")
        self.assertTrue(wait_for(lambda: "8" in self.bot.caregivers))
        self.assertNotIn("7", self.bot.caregivers)
        self.assertIn("1", self.bot.caregivers)  # people who were paired stay paired
        # the code is never sent back by the overview, and is not in the log
        self.assertNotIn(new, json.dumps(self.api("GET", "/api/admin/overview", token=ana)[1]))
        # a code the owner chooses, which survives a restart
        status, body = self.api("POST", "/api/admin/pair-code", token=ana, body={"code": " Demo2026 "})
        self.assertEqual((status, body["code"]), (200, "Demo2026"))
        self.bot.cfg["pair_code"] = "4821"
        self.bot._load_settings()
        self.assertEqual(self.bot.cfg["pair_code"], "Demo2026")

    # ---------- the wearer's phone: location from Telegram Live Location ----------
    def wsay(self, chat_id, text, name="Wen"):
        """A text from a private chat (the wearer's phone), as Telegram really sends it."""
        self.tg.push("message", {"message_id": 1, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id, "first_name": name},
                                 "date": int(time.time()), "text": text})

    def wloc(self, chat_id, kind="message", mid=500, lat=14.5995, lon=120.9842, live=3600, date=None, edit=None, **extra):
        """A location message from a private chat, new (message) or an update to a live share (edited_message)."""
        loc = {"latitude": lat, "longitude": lon, "horizontal_accuracy": 12.5}
        if live is not None:
            loc["live_period"] = live
        msg = {"message_id": mid, "chat": {"id": chat_id, "type": "private"}, "from": {"id": chat_id, "first_name": "Wen"},
               "date": date or int(time.time()), "location": loc}
        if edit:
            msg["edit_date"] = edit
        msg.update(extra)
        self.tg.push(kind, msg)

    def pair_wearer(self, owner_token, chat_id=50):
        status, body = self.api("POST", "/api/admin/wearer-code", token=owner_token, body={})
        self.assertEqual(status, 200)
        self.wsay(chat_id, "/wearer " + body["code"])
        self.assertTrue(wait_for(lambda: self.bot.wearer.identity is not None))
        return body["code"]

    def phone_fix(self):
        return self.api("GET", "/api/state")[1]["fix"]

    def test_only_the_owner_pairs_the_wearers_phone_with_a_one_time_code(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.api("POST", f"/api/admin/caregivers/{self.caregiver_ids(ana)['Ben']}/admin", token=ana, body={"admin": True})
        for path in ("/api/admin/wearer-code", "/api/admin/wearer/revoke"):
            self.assertEqual(self.api("POST", path, token=ben, body={})[0], 403, path)  # an admin who is not the owner
            self.assertEqual(self.api("POST", path, token=None, body={})[0], 401, path)
        status, body = self.api("POST", "/api/admin/wearer-code", token=ana, body={})
        code = body["code"]
        self.assertEqual((status, len(code), code.isdigit(), body["expires_in"]), (200, 6, True, 600))
        self.assertNotIn(code, json.dumps(self.api("GET", "/api/admin/overview", token=ana)[1]))  # never listed
        # a bare /wearer explains how to type it, and never uses up the code's five tries
        for _ in range(6):
            self.wsay(53, "/wearer")
        self.assertTrue(wait_for(lambda: sum("/wearer <code>" in t and "without the brackets" in t for t in self.tg.texts(53)) == 6))
        # a wrong code, and a right code sent from a group chat, do not pair
        self.wsay(50, "/wearer 000000")
        self.assertTrue(wait_for(lambda: any("did not work" in t for t in self.tg.texts(50))))
        self.tg.push("message", {"message_id": 2, "chat": {"id": -900, "type": "group"}, "from": {"id": 50, "first_name": "Wen"},
                                 "date": int(time.time()), "text": "/wearer " + code})
        self.tg.push("message", {"message_id": 3, "chat": {"id": 50, "type": "private"}, "from": {"id": 50, "first_name": "Wen"},
                                 "date": int(time.time()), "text": "/wearer " + code, "forward_origin": {"type": "user"}})
        time.sleep(0.8)
        self.assertIsNone(self.bot.wearer.identity)
        # the right code from the wearer's own private chat pairs, once
        self.wsay(50, "/wearer " + code)
        self.assertTrue(wait_for(lambda: self.bot.wearer.identity is not None))
        self.assertTrue(wait_for(lambda: any("paired as the PathGuide wearer" in t for t in self.tg.texts(50))))
        self.assertEqual(self.bot.wearer.identity["name"], "Wen")
        self.assertNotIn("50", self.bot.caregivers)  # the wearer is not a caregiver or an admin
        self.wsay(51, "/wearer " + code)
        self.assertTrue(wait_for(lambda: any("did not work" in t for t in self.tg.texts(51))))
        wearer = self.api("GET", "/api/admin/overview", token=ana)[1]["wearer"]
        self.assertEqual(wearer, {"paired": True, "name": "Wen", "sharing": False, "last_location_ago": None})
        # it survives a restart, and only the owner can remove it
        again = self.bot.__class__(self.bot.cfg)
        self.assertEqual(again.wearer.identity["chat_id"], "50")
        self.assertEqual(self.api("POST", "/api/admin/wearer/revoke", token=ana, body={})[0], 200)
        self.assertFalse(self.api("GET", "/api/admin/overview", token=ana)[1]["wearer"]["paired"])
        self.assertIsNone(json.loads(Path(self.bot.settings_path).read_text())["wearer"])
        # five wrong guesses cancel the code
        code2 = self.api("POST", "/api/admin/wearer-code", token=ana, body={})[1]["code"]
        for _ in range(5):
            self.wsay(52, "/wearer 999999" if code2 != "999999" else "/wearer 888888")
        self.assertTrue(wait_for(lambda: len(self.tg.texts(52)) >= 5))
        self.wsay(52, "/wearer " + code2)
        self.assertTrue(wait_for(lambda: len(self.tg.texts(52)) >= 6))
        self.assertIsNone(self.bot.wearer.identity)

    def test_live_location_from_the_wearers_phone_is_the_position_and_never_the_bands_signal(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.pair_wearer(ana)
        self.assertIsNone(self.phone_fix())
        self.wloc(51, mid=400)  # a stranger's live location is ignored
        self.wloc(50, mid=500)
        self.assertTrue(wait_for(lambda: self.phone_fix() is not None))
        state = self.api("GET", "/api/state")[1]
        self.assertEqual((state["fix"]["lat"], state["fix"]["lon"], state["fix"]["source"], state["fix"]["accuracy_m"]), (14.5995, 120.9842, "phone", 12.5))
        self.assertTrue(state["phone_location"]["sharing"])
        self.assertFalse(state["online"])  # a moving phone does not prove the band is connected
        self.assertIsNone(self.bot.last_seen)
        # the live share is updated with edited messages: newer wins, older and replayed are ignored
        now = int(time.time())
        self.wloc(50, "edited_message", mid=500, lat=14.6, lon=120.99, edit=now + 5)
        self.assertTrue(wait_for(lambda: self.phone_fix()["lat"] == 14.6))
        for bad in (dict(mid=500, lat=15.0, edit=now + 2),                      # an older update
                    dict(mid=499, lat=15.0, edit=now + 9),                      # an older message
                    dict(mid=500, lat=91.0, edit=now + 9),                      # impossible coordinates
                    dict(mid=500, lat=0.0, lon=0.0, edit=now + 9),              # the 0,0 "null island" default
                    dict(mid=500, lat=15.0, edit=now + 9, forward_origin={"type": "user"})):  # forwarded
            self.wloc(50, "edited_message", **bad)
        self.wloc(50, "edited_message", mid=500, lat=14.7, lon=120.99, edit=now + 10)  # a marker that all the above were handled
        self.assertTrue(wait_for(lambda: self.phone_fix()["lat"] == 14.7))
        # the wearer is told it worked, once for the share and not for every update
        self.assertTrue(wait_for(lambda: any("Live location received" in t for t in self.tg.texts(50))))
        self.assertEqual(sum("Live location received" in t for t in self.tg.texts(50)), 1)
        # the band's own coordinates never replace the phone's
        self.post({"type": "heartbeat", "lat": 10.0, "lon": 10.0, "battery": 80})
        self.assertEqual(self.phone_fix()["lat"], 14.7)
        self.assertTrue(self.api("GET", "/api/state")[1]["online"])
        # a one-time pin is not tracking: the wearer is told to share Live Location
        self.wloc(50, mid=520, live=None)
        self.assertTrue(wait_for(lambda: any("Share My Live Location" in t for t in self.tg.texts(50))))
        self.assertEqual(self.phone_fix()["lat"], 14.7)
        # a live share that had already run out is not a position
        self.wloc(50, mid=530, date=now - 400, live=60, lat=16.0)
        time.sleep(0.8)
        self.assertEqual(self.phone_fix()["lat"], 14.7)
        # caregivers asking in Telegram get the phone's position
        self.tg.text(1, "/where")
        self.assertTrue(wait_for(lambda: any("Last known location" in t for t in self.tg.texts(1))))

    def test_the_band_going_offline_is_still_reported_while_the_phone_keeps_moving(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.pair_wearer(ana)
        self.post({"type": "heartbeat"})  # the band is heard once, then goes quiet (offline after 2 s in this test)
        mid = 600
        for i in range(8):  # the phone keeps updating for about 4 seconds
            self.wloc(50, "message" if i == 0 else "edited_message", mid=mid, lat=14.5 + i / 1000, edit=None if i == 0 else int(time.time()) + i)
            time.sleep(0.5)
        self.assertTrue(wait_for(lambda: any("has been offline" in t for t in self.tg.texts(1)), 6))
        state = self.api("GET", "/api/state")[1]
        self.assertFalse(state["online"])
        self.assertEqual(state["fix"]["source"], "phone")  # the position is still shown, and the band is still shown as offline

    def test_stopping_and_removing_the_wearer_clear_what_the_map_shows(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.pair_wearer(ana)
        self.wloc(50, mid=700)
        self.assertTrue(wait_for(lambda: self.phone_fix() is not None))
        self.wsay(50, "/stoplocation")
        self.assertTrue(wait_for(lambda: any("stopped accepting" in t for t in self.tg.texts(50))))
        self.assertFalse(self.api("GET", "/api/state")[1]["phone_location"]["sharing"])
        self.wloc(50, "edited_message", mid=700, lat=14.9, edit=int(time.time()) + 20)  # still arriving from the old share: ignored
        time.sleep(0.8)
        self.assertNotEqual(self.phone_fix()["lat"], 14.9)  # the last known position and its age stay for caregivers
        self.wloc(50, mid=701, lat=14.8)  # a new Live Location message resumes it
        self.assertTrue(wait_for(lambda: self.phone_fix()["lat"] == 14.8))
        self.wsay(50, "/unwearer")
        self.assertTrue(wait_for(lambda: self.bot.wearer.identity is None))
        self.assertIsNone(self.phone_fix())  # removed: nothing left on the map
        self.wloc(50, mid=702, lat=14.7)  # and what the phone sends after that is ignored
        time.sleep(0.8)
        self.assertIsNone(self.phone_fix())

    def test_the_wearer_can_raise_an_sos_from_their_phone_and_nobody_else_can(self):
        self.wsay(50, "/sos")  # not paired as the wearer: nothing happens
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.tg.text(1, "/sos")  # a caregiver typing it gets the help text, not an alarm
        time.sleep(0.6)
        self.assertIsNone(self.bot.sos)
        self.pair_wearer(ana)
        self.wloc(50, mid=900)
        self.assertTrue(wait_for(lambda: self.phone_fix() is not None))
        self.wsay(50, "/sos")
        self.assertTrue(wait_for(lambda: any("SOS sent" in t for t in self.tg.texts(50))))
        self.assertTrue(wait_for(lambda: any("asking for help" in t for t in self.tg.texts(1))))
        self.assertIsNotNone(self.bot.sos)
        sos = [e for e in self.api("GET", "/api/events")[1]["events"] if e["type"] == "sos"]
        self.assertEqual((len(sos), sos[0]["lat"]), (1, 14.5995))  # it carries the phone's position
        self.assertIsNone(self.bot.last_seen)  # and it does not make the band look connected
        self.assertEqual(self.api("POST", f"/api/events/{sos[0]['id']}/ack", token=ana, body={})[0], 200)  # acknowledged like any SOS
        # with no caregiver paired, the wearer is told, rather than left thinking help is coming
        self.bot.caregivers.clear()
        self.bot.sos = None
        self.wsay(50, "/sos")
        self.assertTrue(wait_for(lambda: any("no caregiver is paired" in t for t in self.tg.texts(50))))
        self.assertIsNone(self.bot.sos)

    def test_route_learning_needs_the_owner_and_the_wearer_and_tells_caregivers_about_a_departure(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.api("POST", f"/api/admin/caregivers/{self.caregiver_ids(ana)['Ben']}/admin", token=ana, body={"admin": True})
        self.pair_wearer(ana)
        # off by default; anyone signed in can ask what the map knows, and nobody else can
        self.assertEqual(self.api("GET", "/api/routes", token=None)[0], 401)
        self.assertEqual(self.api("GET", "/api/routes", token=ben)[1], {"v": 1, "enabled": False, "cells": [], "places": [], "cell_m": 28})
        # the wearer cannot say yes before the owner has switched it on
        self.wsay(50, "/learnroutes")
        self.assertTrue(wait_for(lambda: any("has not turned route learning on" in t for t in self.tg.texts(50))))
        self.assertIsNone(self.bot.routes.consent)
        # only the owner changes it, with checked values
        for path, body in (("settings", {"enabled": True}), ("sample", {}), ("delete", {})):
            self.assertEqual(self.api("POST", f"/api/admin/routes/{path}", token=ben, body=body)[0], 403, path)  # an admin who is not the owner
        for bad in ({}, {"enabled": "yes"}, {"depart_m": 10}, {"depart_min": 99}, {"familiar_walks": True}, {"other": 1}):
            self.assertEqual(self.api("POST", "/api/admin/routes/settings", token=ana, body=bad)[0], 400, bad)
        self.assertEqual(self.api("POST", "/api/admin/routes/sample", token=ana, body={})[0], 400)  # on first
        self.assertEqual(self.api("POST", "/api/admin/routes/settings", token=ana, body={"enabled": True, "depart_min": 0})[0], 200)
        status = self.api("GET", "/api/admin/overview", token=ana)[1]["routes"]
        self.assertEqual((status["enabled"], status["consent"], status["recording"]), (True, False, False))  # still not recording: the wearer has not said yes
        self.wloc(50, mid=1000, lat=14.5976, lon=121.0344)
        self.assertTrue(wait_for(lambda: self.phone_fix() is not None))
        self.assertEqual(self.bot.routes.cur, None)  # and nothing was kept
        self.wsay(50, "/learnroutes")
        self.assertTrue(wait_for(lambda: any("remember the places you walk" in t for t in self.tg.texts(50))))
        self.assertTrue(self.api("GET", "/api/admin/overview", token=ana)[1]["routes"]["recording"])
        # demo walks, a named place, and what the map is told
        status, body = self.api("POST", "/api/admin/routes/sample", token=ana, body={})
        self.assertEqual((status, body["routes"]["walks"], body["routes"]["has_sample"]), (200, 4, True))
        routes = self.api("GET", "/api/routes", token=ben)[1]
        self.assertGreaterEqual(len(routes["cells"]), 10)
        self.assertEqual(len(routes["places"]), 1)
        place = routes["places"][0]["id"]
        self.assertEqual(self.api("POST", f"/api/routes/places/{place}/label", token=ben, body={"label": "Home"})[0], 200)  # a guardian names it
        self.assertEqual(self.api("GET", "/api/routes", token=ben)[1]["places"][0]["label"], "Home")
        self.assertEqual(self.api("POST", "/api/routes/places/deadbeef/label", token=ben, body={"label": "X"})[0], 404)
        self.assertEqual(self.api("POST", f"/api/routes/places/{place}/label", token=ben, body={"label": 5})[0], 400)
        self.assertEqual(self.api("POST", f"/api/routes/places/{place}/label", token=None, body={"label": "X"})[0], 401)
        # the wearer goes far from every familiar route: caregivers are told once, and the feed says so
        self.wloc(50, "edited_message", mid=1000, lat=15.2, lon=121.0344, edit=int(time.time()) + 5)
        self.assertTrue(wait_for(lambda: any("away from their familiar routes" in t for t in self.tg.texts(1))))
        self.wloc(50, "edited_message", mid=1000, lat=15.2, lon=121.04, edit=int(time.time()) + 9)
        self.wloc(50, "edited_message", mid=1000, lat=15.2, lon=121.05, edit=int(time.time()) + 12)
        self.assertTrue(wait_for(lambda: self.phone_fix()["lon"] == 121.05))
        self.assertEqual(sum("away from their familiar routes" in t for t in self.tg.texts(1)), 1)
        events = [e for e in self.api("GET", "/api/events")[1]["events"] if e["type"] == "route_departure"]
        self.assertEqual((len(events), events[0]["severity"], events[0]["detail"]["minutes"]), (1, "warning", 0))
        self.assertGreater(events[0]["detail"]["meters"], 1000)
        # the wearer can delete it all, and removing the wearer's phone does too
        self.wsay(50, "/forgetroutes")
        self.assertTrue(wait_for(lambda: any("stopped learning your routes" in t for t in self.tg.texts(50))))
        status = self.api("GET", "/api/admin/overview", token=ana)[1]["routes"]
        self.assertEqual((status["walks"], status["consent"], status["places"], status["enabled"]), (0, False, 0, True))
        self.assertEqual(self.api("GET", "/api/routes", token=ben)[1]["cells"], [])
        self.wsay(50, "/learnroutes")
        self.assertTrue(wait_for(lambda: self.bot.routes.consent is not None))
        self.api("POST", "/api/admin/routes/sample", token=ana, body={})
        self.assertEqual(self.api("POST", "/api/admin/wearer/revoke", token=ana, body={})[0], 200)
        self.assertEqual((len(self.bot.routes.walks), self.bot.routes.consent), (0, None))
        # a text sent with the switch off again records nothing, and deleting works for the owner
        self.assertEqual(self.api("POST", "/api/admin/routes/settings", token=ana, body={"enabled": False})[0], 200)
        self.assertEqual(self.api("POST", "/api/admin/routes/delete", token=ana, body={})[0], 200)

    def test_the_simulated_wearer_can_show_a_departure_without_a_phone(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.api("POST", "/api/admin/routes/settings", token=ana, body={"enabled": True, "depart_min": 0})
        self.bot.routes.give_consent("Test")
        self.assertEqual(self.api("POST", "/api/admin/routes/sample", token=ana, body={})[0], 200)
        self.post({"type": "heartbeat", "lat": 14.597526, "lon": 121.034474, "source": "mock"})  # on the sample route
        time.sleep(0.4)
        self.assertFalse(any("familiar routes" in t for t in self.tg.texts(1)))
        self.post({"type": "heartbeat", "lat": 14.9, "lon": 121.5, "source": "mock"})  # nowhere near
        self.assertTrue(wait_for(lambda: any("away from their familiar routes" in t for t in self.tg.texts(1))))
        self.assertIsNone(self.bot.routes.cur)  # simulated positions were checked, not recorded
        self.assertEqual(len(self.bot.routes.walks), 4)

    # ---------- the guided setup for the wearer's phone (/initialize) ----------
    def buttons(self, chat_id):
        """The labels of the numbered buttons on the latest message with buttons sent to that chat."""
        marked = [p for p in self.tg.sent("sendMessage", chat_id) if "inline_keyboard" in p.get("reply_markup", {})]
        return [row[0]["text"] for row in marked[-1]["reply_markup"]["inline_keyboard"]] if marked else []

    def voices(self, chat_id):
        return [p["_file"]["filename"] for p in self.tg.sent("sendVoice", chat_id)]

    def test_the_guide_pairs_a_phone_with_numbered_buttons_and_six_digits_then_gives_a_big_sos_button(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        code = self.api("POST", "/api/admin/wearer-code", token=ana, body={})[1]["code"]
        self.wsay(60, "/initialize")  # a stranger may be guided, but nothing is paired
        self.assertTrue(wait_for(lambda: any("Welcome to PathGuide setup" in t for t in self.tg.texts(60))))
        self.assertEqual(self.buttons(60), ["1. Voice guidance on", "2. Text only"])
        self.assertTrue(wait_for(lambda: self.voices(60) == ["welcome.ogg"]))  # the first step is always spoken
        self.assertGreater(self.tg.sent("sendVoice", 60)[0]["_file"]["size"], 4)
        self.assertIsNone(self.bot.wearer.identity)
        self.tg.tap(60, "ob:welcome:2")  # 2: text only
        self.assertTrue(wait_for(lambda: any("Step 1. Pairing this phone" in t for t in self.tg.texts(60))))
        self.assertEqual(self.buttons(60), ["1. Read this again", "2. I need help"])
        self.tg.tap(60, "ob:code:2")
        self.assertTrue(wait_for(lambda: any("presses Make a wearer code" in t for t in self.tg.texts(60))))
        self.wsay(60, "000000")  # a wrong guess is an ordinary message, no /wearer to type
        self.assertTrue(wait_for(lambda: any("did not work" in t for t in self.tg.texts(60))))
        self.wsay(60, code)
        self.assertTrue(wait_for(lambda: any("Step 2. Sharing your location" in t for t in self.tg.texts(60))))
        self.assertEqual(self.bot.wearer.identity["chat_id"], "60")
        self.assertEqual(self.buttons(60), ["1. I started sharing", "2. Read this again", "3. I need help"])
        self.tg.tap(60, "ob:location:1")  # pressed before any location arrived
        self.assertTrue(wait_for(lambda: any("have not received your location yet" in t for t in self.tg.texts(60))))
        self.tg.tap(60, "ob:location:3")
        self.assertTrue(wait_for(lambda: any("paperclip" in t and "iPhone" in t for t in self.tg.texts(60))))
        self.wloc(60, mid=2000)  # the location arrives: the guide notices by itself and moves on
        self.assertTrue(wait_for(lambda: any("Your location is being shared" in t for t in self.tg.texts(60))))
        self.assertTrue(wait_for(lambda: any("Last step. Asking for help" in t for t in self.tg.texts(60))))
        kb = [p for p in self.tg.sent("sendMessage", 60) if "keyboard" in p.get("reply_markup", {})][-1]["reply_markup"]
        self.assertEqual([row[0]["text"] for row in kb["keyboard"]], ["SOS - ask for help", "Repeat setup guide", "Stop sharing location"])
        self.assertTrue(kb["is_persistent"])
        self.assertEqual(len(self.voices(60)), 1)  # text only: nothing more was spoken
        self.tg.tap(60, "ob:sos:1")
        self.assertTrue(wait_for(lambda: any("Setup finished" in t for t in self.tg.texts(60))))
        # the big SOS button asks to be confirmed, so a slip does not alarm everyone
        self.wsay(60, "SOS - ask for help")
        self.assertTrue(wait_for(lambda: self.buttons(60) == ["1. Send S O S now", "2. Cancel"]))
        self.tg.tap(60, "sos:no")
        self.assertTrue(wait_for(lambda: any("No S O S was sent" in t for t in self.tg.texts(60))))
        self.assertIsNone(self.bot.sos)
        self.tg.tap(61, "sos:yes")  # somebody else's phone cannot confirm it
        time.sleep(0.5)
        self.assertIsNone(self.bot.sos)
        self.wsay(61, "SOS - ask for help")  # and the button text from a stranger does nothing
        time.sleep(0.5)
        self.assertIsNone(self.bot.sos)
        self.wsay(60, "SOS - ask for help")
        self.assertTrue(wait_for(lambda: len(self.tg.sent("sendMessage", 60)) > 0 and self.buttons(60) == ["1. Send S O S now", "2. Cancel"]))
        self.tg.tap(60, "sos:yes")
        self.assertTrue(wait_for(lambda: any("asking for help" in t for t in self.tg.texts(1))))
        self.assertTrue(wait_for(lambda: any("SOS sent" in t for t in self.tg.texts(60))))
        # the other two buttons
        self.wsay(60, "Repeat setup guide")
        self.assertTrue(wait_for(lambda: sum("Welcome to PathGuide setup" in t for t in self.tg.texts(60)) == 2))
        self.wsay(60, "Stop sharing location")
        self.assertTrue(wait_for(lambda: any("stopped accepting" in t for t in self.tg.texts(60))))
        self.wsay(60, "/unwearer")  # and removing the wearer takes the big buttons away
        self.assertTrue(wait_for(lambda: self.bot.wearer.identity is None))
        self.assertTrue(wait_for(lambda: self.tg.sent("sendMessage", 60)[-1].get("reply_markup") == {"remove_keyboard": True}))

    def test_voice_guidance_sends_a_clip_with_every_step_and_is_remembered(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        code = self.api("POST", "/api/admin/wearer-code", token=ana, body={})[1]["code"]
        self.wsay(60, "/initialize")
        self.assertTrue(wait_for(lambda: self.voices(60) == ["welcome.ogg"]))
        self.tg.tap(60, "ob:welcome:1")  # 1: voice guidance
        self.assertTrue(wait_for(lambda: self.voices(60) == ["welcome.ogg", "code.ogg"]))
        self.wsay(60, code)
        self.assertTrue(wait_for(lambda: self.voices(60)[-1:] == ["location.ogg"]))
        self.assertTrue(json.loads(Path(self.bot.settings_path).read_text())["wearer"]["voice"])  # remembered
        self.assertTrue(self.bot.__class__(self.bot.cfg).wearer.identity["voice"])
        self.tg.tap(60, "ob:location:3")
        self.assertTrue(wait_for(lambda: self.voices(60)[-1:] == ["location_help.ogg"]))
        # a person's own recording replaces a generated clip, and a missing clip never stops the guide
        (self.bot.voice_dir / "location_wait.mp3").write_bytes(b"ID3 recorded by a person")
        (self.bot.voice_dir / "location_wait.ogg").unlink()
        self.tg.tap(60, "ob:location:1")
        self.assertTrue(wait_for(lambda: len(self.tg.sent("sendAudio", 60)) == 1))
        self.assertEqual(self.tg.sent("sendAudio", 60)[0]["_file"]["filename"], "location_wait.mp3")
        self.bot.voice_dir = Path(self.tmp.name) / "no-clips-here"
        self.wsay(60, "Repeat setup guide")
        self.assertTrue(wait_for(lambda: sum("Welcome to PathGuide setup" in t for t in self.tg.texts(60)) == 2))
        self.tg.tap(60, "ob:welcome:1")
        self.assertTrue(wait_for(lambda: any("This phone is paired. Step 2" in t for t in self.tg.texts(60)) and len(self.tg.texts(60)) >= 6))

    def test_a_setup_link_pairs_with_one_tap_and_a_dead_link_does_not(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.assertNotIn("link", self.api("POST", "/api/admin/wearer-code", token=ana, body={})[1])  # the bot's name is not known yet
        self.bot.username = "pathguide_test_bot"
        status, body = self.api("POST", "/api/admin/wearer-code", token=ana, body={})
        self.assertEqual(body["link"], f"https://t.me/pathguide_test_bot?start=wearer-{body['code']}")
        self.wsay(63, "/start wearer-000000")  # a wrong or old link
        self.assertTrue(wait_for(lambda: any("did not work" in t for t in self.tg.texts(63))))
        self.tg.push("message", {"message_id": 5, "chat": {"id": -900, "type": "group"}, "from": {"id": 62, "first_name": "Wen"},
                                 "date": int(time.time()), "text": "/start wearer-" + body["code"]})  # the link in a group does nothing
        time.sleep(0.5)
        self.assertIsNone(self.bot.wearer.identity)
        self.wsay(62, "/start wearer-" + body["code"])  # the real link: one tap, then only a choice is left
        self.assertTrue(wait_for(lambda: any("now paired as the wearer's phone" in t for t in self.tg.texts(62))))
        self.assertTrue(wait_for(lambda: any("Welcome to PathGuide setup" in t for t in self.tg.texts(62))))
        self.assertEqual(self.bot.wearer.identity["chat_id"], "62")
        self.assertNotIn("62", self.bot.caregivers)  # still not a caregiver
        self.tg.tap(62, "ob:welcome:2")
        self.assertTrue(wait_for(lambda: any("Step 2. Sharing your location" in t for t in self.tg.texts(62))))
        self.wsay(64, "/start wearer-" + body["code"])  # a link works once
        self.assertTrue(wait_for(lambda: any("did not work" in t for t in self.tg.texts(64))))
        self.assertEqual(self.bot.wearer.identity["chat_id"], "62")
        self.wsay(62, "/start wearer-111111")  # the wearer tapping a link again just starts the guide again
        self.assertTrue(wait_for(lambda: sum("Welcome to PathGuide setup" in t for t in self.tg.texts(62)) == 2))

    def test_the_guide_asks_about_route_learning_only_when_the_owner_turned_it_on(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.pair_wearer(ana, chat_id=60)
        self.wsay(60, "/initialize")
        self.assertTrue(wait_for(lambda: any("Welcome to PathGuide setup" in t for t in self.tg.texts(60))))
        self.tg.tap(60, "ob:welcome:2")
        self.assertTrue(wait_for(lambda: any("Step 2. Sharing your location" in t for t in self.tg.texts(60))))
        self.wloc(60, mid=3000)  # route learning is off, so the next step is the SOS button
        self.assertTrue(wait_for(lambda: any("Last step. Asking for help" in t for t in self.tg.texts(60))))
        self.assertFalse(any("Usual routes" in t for t in self.tg.texts(60)))
        self.api("POST", "/api/admin/routes/settings", token=ana, body={"enabled": True})
        self.wsay(60, "Repeat setup guide")
        self.assertTrue(wait_for(lambda: sum("Welcome to PathGuide setup" in t for t in self.tg.texts(60)) == 2))
        self.tg.tap(60, "ob:welcome:2")
        self.assertTrue(wait_for(lambda: sum("Step 2. Sharing your location" in t for t in self.tg.texts(60)) == 2))
        self.wloc(60, mid=3001)
        self.assertTrue(wait_for(lambda: any("Step 3. Usual routes" in t for t in self.tg.texts(60))))
        self.assertEqual(self.buttons(60), ["1. Yes, learn my routes", "2. No, do not"])
        self.tg.tap(60, "ob:routes:2")  # no: nothing is learned
        self.assertTrue(wait_for(lambda: any("No routes will be learned" in t for t in self.tg.texts(60))))
        self.assertIsNone(self.bot.routes.consent)
        self.wsay(60, "Repeat setup guide")
        self.tg.tap(60, "ob:welcome:2")
        self.assertTrue(wait_for(lambda: sum("Step 2. Sharing your location" in t for t in self.tg.texts(60)) == 3))
        self.wloc(60, mid=3002)
        self.assertTrue(wait_for(lambda: sum("Step 3. Usual routes" in t for t in self.tg.texts(60)) == 2))
        self.tg.tap(60, "ob:routes:1")  # yes: the wearer's own yes, from a button
        self.assertTrue(wait_for(lambda: self.bot.routes.consent is not None))
        self.assertEqual(self.bot.routes.consent["by"], "Wen")
        self.assertTrue(wait_for(lambda: any("PathGuide will learn your usual routes" in t for t in self.tg.texts(60))))

    def test_open_mode_lets_everybody_in_as_the_owner_but_the_band_still_needs_its_key(self):
        bot, port, tg = self.extra_bot(auth_mode="open")
        try:
            public = {"Host": "pathguide-demo.onrender.com", "X-Forwarded-For": "203.0.113.9", "CF-Connecting-IP": "203.0.113.9"}
            status, state = self.call(port, "/api/state", public)
            self.assertEqual(status, 200)
            self.assertEqual(state["me"], {"name": "This computer", "admin": True, "owner": True, "local": True, "open": True})
            self.assertEqual(self.call(port, "/api/admin/overview", public)[0], 200)
            self.assertEqual(self.call(port, "/api/routes", public)[0], 200)
            self.assertEqual(self.call(port, "/api/admin/routes/settings", public, method="POST", body={"enabled": True})[0], 200)
            self.assertEqual(self.call(port, "/event", public, method="POST", body={"type": "heartbeat"})[0], 401)  # no device key
            self.assertTrue(any("anyone who opens the link" in c["detail"] for c in self.call(port, "/api/admin/overview", public)[1]["checks"] if c["id"] == "auth"))
        finally:
            bot.stop_event.set()

    def test_the_apps_test_buttons_raise_simulated_events_for_admins_only(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.post({"type": "heartbeat", "lat": 14.597526, "lon": 121.034474, "source": "mock"})
        self.assertEqual(self.api("POST", "/api/admin/test-event", token=ben, body={"what": "sos"})[0], 403)
        self.assertEqual(self.api("POST", "/api/admin/test-event", token=None, body={"what": "sos"})[0], 401)
        for bad in ({}, {"what": "fire"}, {"what": 5}):
            self.assertEqual(self.api("POST", "/api/admin/test-event", token=ana, body=bad)[0], 400, bad)
        self.assertEqual(self.api("POST", "/api/admin/test-event", token=ana, body={"what": "sos"})[0], 200)
        self.assertTrue(wait_for(lambda: any("asking for help" in t for t in self.tg.texts(1))))
        self.assertEqual(self.api("POST", "/api/admin/test-event", token=ana, body={"what": "hazard"})[0], 200)
        self.assertEqual(self.api("POST", "/api/admin/test-event", token=ana, body={"what": "battery"})[0], 200)
        types = [e["type"] for e in self.api("GET", "/api/events", token=ben)[1]["events"]]
        self.assertTrue({"sos", "hazard", "low_battery"} <= set(types), types)
        sos = [e for e in self.api("GET", "/api/events", token=ben)[1]["events"] if e["type"] == "sos"][0]
        self.assertEqual(sos["lat"], 14.597526)  # at the wearer's position
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"accept_mock_events": False})[0], 200)
        self.assertEqual(self.api("POST", "/api/admin/test-event", token=ana, body={"what": "hazard"})[0], 400)  # test data is off

    def test_an_uptime_monitor_checking_with_head_gets_the_same_answer_as_get_without_a_body(self):
        port = self.server.server_port
        for path, expected in (("/health", 200), ("/", 200), ("/api/state", 401), ("/nowhere", 404)):
            get = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            get.request("GET", path, headers={"Authorization": "Bearer nope"})
            got = get.getresponse()
            body = got.read()
            get.close()
            head = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            head.request("HEAD", path, headers={"Authorization": "Bearer nope"})
            answer = head.getresponse()
            nothing = answer.read()
            head.close()
            self.assertEqual((answer.status, nothing), (got.status, b""), path)
            self.assertEqual(answer.status, expected, path)
            self.assertEqual(answer.getheader("Content-Length"), str(len(body)), path)  # the length a GET would have had

    def test_a_new_pair_code_comes_with_a_link_that_pairs_a_caregiver_with_one_tap(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.assertNotIn("link", self.api("POST", "/api/admin/pair-code", token=ana, body={})[1])  # the bot's name is not known yet
        self.bot.username = "pathguide_test_bot"
        status, body = self.api("POST", "/api/admin/pair-code", token=ana, body={})
        self.assertEqual(body["link"], f"https://t.me/pathguide_test_bot?start={body['code']}")
        status, chosen = self.api("POST", "/api/admin/pair-code", token=ana, body={"code": "Demo2026"})
        self.assertEqual(chosen["link"], "https://t.me/pathguide_test_bot?start=Demo2026")
        # what Telegram sends when someone taps that link is /start <code>: it pairs a new caregiver
        self.tg.text(77, "/start Demo2026", "Cy")
        self.assertTrue(wait_for(lambda: "77" in self.bot.caregivers))

    def test_route_learning_is_on_by_default_in_the_bot_and_still_needs_the_wearers_yes(self):
        bot, port, tg = self.extra_bot(route_learning=True)
        try:
            local = {"Host": f"127.0.0.1:{port}"}
            self.assertEqual(self.call(port, "/api/routes", local)[1]["enabled"], True)
            status = self.call(port, "/api/admin/overview", local)[1]["routes"]
            self.assertEqual((status["enabled"], status["consent"], status["recording"], status["walks"]), (True, False, False, 0))
            self.assertEqual(self.call(port, "/api/admin/routes/settings", local, method="POST", body={"enabled": False})[0], 200)  # the owner can switch it off
            self.assertEqual(self.call(port, "/api/routes", local)[1]["enabled"], False)
        finally:
            bot.stop_event.set()

    def buttons_of(self, chat_id):
        marked = [p for p in self.tg.sent("sendMessage", chat_id) if "inline_keyboard" in p.get("reply_markup", {})]
        return [row[0] for row in marked[-1]["reply_markup"]["inline_keyboard"]] if marked else []

    def test_the_owner_can_hand_ownership_to_another_caregiver_and_then_leave(self):
        self.pair(1, "Ana")
        self.tg.text(1, "/makeowner")  # nobody else is paired yet
        self.assertTrue(wait_for(lambda: any("no one else to choose" in t for t in self.tg.texts(1))))
        self.pair(2, "Ben")
        self.pair(3, "Cy")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.tg.text(2, "/makeowner")  # only the owner can
        self.assertTrue(wait_for(lambda: any("Only the owner can do that" in t for t in self.tg.texts(2))))
        self.tg.text(1, "/makeowner")
        self.assertTrue(wait_for(lambda: any("Who should be the new owner" in t for t in self.tg.texts(1))))
        picks = self.buttons_of(1)
        self.assertEqual(sorted(b["text"] for b in picks), ["👤 Ben", "👤 Cy"])  # everyone but the owner
        ben_pick = next(b["callback_data"] for b in picks if "Ben" in b["text"])
        self.tg.tap(2, ben_pick)  # somebody else pressing the owner's button does nothing
        time.sleep(0.5)
        self.assertEqual(self.bot.owner, "1")
        self.tg.tap(1, ben_pick)  # it asks first
        self.assertTrue(wait_for(lambda: any("Make Ben the owner?" in t for t in self.tg.texts(1))))
        self.assertEqual(self.bot.owner, "1")
        confirm = self.buttons_of(1)
        self.assertEqual([b["text"] for b in confirm], ["✅ Yes, make Ben the owner", "❌ No, cancel"])
        self.tg.tap(1, confirm[1]["callback_data"])  # no
        self.assertTrue(wait_for(lambda: any("Nothing changed" in t for t in self.tg.texts(1))))
        self.assertEqual(self.bot.owner, "1")
        self.tg.tap(1, confirm[0]["callback_data"])  # yes
        self.assertTrue(wait_for(lambda: self.bot.owner == "2"))
        self.assertTrue(wait_for(lambda: any("Ben is now the PathGuide owner" in t for t in self.tg.texts(1))))
        self.assertTrue(wait_for(lambda: any("You are now the PathGuide owner (Ana handed it to you)" in t for t in self.tg.texts(2))))
        self.assertTrue(self.bot.is_admin("1") and self.bot.role_of("1") == "admin")  # Ana stays an admin
        again = self.bot.__class__(self.bot.cfg)
        self.assertEqual((again.owner, again.admins), ("2", {"1", "2"}))  # and it survives a restart (the owner is always in the admin list)
        self.assertTrue(self.api("GET", "/api/state", token=ben)[1]["me"]["owner"])
        self.assertFalse(self.api("GET", "/api/state", token=ana)[1]["me"]["owner"])
        self.tg.text(1, "/unpair")  # the old owner can now leave
        self.assertTrue(wait_for(lambda: "1" not in self.bot.caregivers))
        self.tg.text(2, "/unpair")  # the new owner cannot, until they hand it on
        self.assertTrue(wait_for(lambda: any("cannot unpair yourself" in t and "/makeowner" in t for t in self.tg.texts(2))))
        self.assertEqual(self.bot.owner, "2")

    def test_ownership_can_also_be_handed_over_from_the_app(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        self.pair(3, "Cy")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        ids = self.caregiver_ids(ana)
        self.api("POST", f"/api/admin/caregivers/{ids['Ben']}/admin", token=ana, body={"admin": True})
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Cy']}/owner", token=ben, body={})[0], 403)  # an admin who is not the owner
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Cy']}/owner", token=None, body={})[0], 401)
        self.assertEqual(self.api("POST", "/api/admin/caregivers/0123456789/owner", token=ana, body={})[0], 404)
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Ana']}/owner", token=ana, body={})[0], 400)  # already the owner
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Ben']}/owner", token=ana, body={})[0], 200)
        self.assertEqual(self.bot.owner, "2")
        roles = {c["name"]: c["role"] for c in self.api("GET", "/api/admin/overview", token=ben)[1]["caregivers"]}
        self.assertEqual(roles, {"Ana": "admin", "Ben": "owner", "Cy": "guardian"})
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Cy']}/owner", token=ana, body={})[0], 403)  # Ana is no longer the owner
        self.assertTrue(wait_for(lambda: any("You are now the PathGuide owner" in t for t in self.tg.texts(2))))

    def test_an_admin_can_make_another_caregiver_an_admin_from_telegram(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        self.pair(3, "Cy")
        self.tg.text(3, "/makeadmin")  # not an admin
        self.assertTrue(wait_for(lambda: any("Only an admin can do that" in t for t in self.tg.texts(3))))
        self.tg.text(1, "/makeadmin")
        self.assertTrue(wait_for(lambda: any("Make an admin" in t for t in self.tg.texts(1))))
        picks = self.buttons_of(1)
        self.assertEqual(sorted(b["text"] for b in picks), ["👤 Ben", "👤 Cy"])
        self.tg.tap(1, next(b["callback_data"] for b in picks if "Ben" in b["text"]))
        self.assertTrue(wait_for(lambda: self.bot.is_admin("2")))
        self.assertTrue(wait_for(lambda: any("Ben is now an admin" in t for t in self.tg.texts(1))))
        self.assertTrue(wait_for(lambda: any("You are now a PathGuide admin" in t for t in self.tg.texts(2))))
        self.assertFalse(self.bot.is_admin("3"))
        self.tg.text(1, "/makeadmin")  # Cy is the only one left
        self.assertTrue(wait_for(lambda: len([t for t in self.tg.texts(1) if "Make an admin" in t]) == 2))
        self.assertEqual([b["text"] for b in self.buttons_of(1)], ["👤 Cy"])

    def test_a_simulated_position_is_never_carried_into_real_use(self):
        self.post({"type": "heartbeat", "source": "mock", "lat": 14.597, "lon": 121.0338, "battery": 40})
        self.assertEqual(self.phone_fix()["source"], "mock")
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        # real heartbeats arrive with no coordinates (the band has no GPS): the simulated position must not stay as if it were real
        self.post({"type": "heartbeat"})
        self.assertIsNone(self.phone_fix())
        self.assertIsNone(self.api("GET", "/api/state")[1]["battery"])
        # turning test data off removes a simulated position too
        self.post({"type": "heartbeat", "source": "mock", "lat": 14.597, "lon": 121.0338})
        self.assertIsNotNone(self.phone_fix())
        self.assertEqual(self.api("POST", "/api/admin/settings", token=ana, body={"accept_mock_events": False})[0], 200)
        self.assertIsNone(self.phone_fix())
        # a phone position survives the band's source changing
        self.pair_wearer(ana)
        self.wloc(50, mid=800)
        self.assertTrue(wait_for(lambda: self.phone_fix() is not None))
        self.post({"type": "heartbeat"})
        self.assertEqual(self.phone_fix()["source"], "phone")

    def test_admin_test_message_reaches_every_caregiver(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana = self.sign_in("1", "Ana")
        status, body = self.api("POST", "/api/admin/test-message", token=ana, body={})
        self.assertEqual((status, body["sent"], body["caregivers"]), (200, 2, 2))
        for chat in (1, 2):
            self.assertTrue(wait_for(lambda c=chat: any("Test message from the PathGuide admin page" in t for t in self.tg.texts(c))))

    def caregiver_ids(self, token):
        ov = self.api("GET", "/api/admin/overview", token=token)[1]
        return {c["name"]: c["id"] for c in ov["caregivers"]}

    def test_the_owner_cannot_unpair_or_be_changed(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana = self.sign_in("1", "Ana")
        self.tg.text(1, "/unpair")
        self.assertTrue(wait_for(lambda: any("cannot unpair yourself" in t for t in self.tg.texts(1))))
        self.assertIn("1", self.bot.caregivers)
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ana)[0], 200)  # still signed in and still an admin
        ids = self.caregiver_ids(ana)
        status, body = self.api("POST", f"/api/admin/caregivers/{ids['Ana']}/admin", token=ana, body={"admin": False})
        self.assertEqual(status, 403)  # not even the owner can remove the owner
        self.assertIn("always an admin", body["error"])
        self.assertTrue(self.bot.is_admin("1"))

    def test_admins_can_add_admins_but_only_the_owner_can_remove_one(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        self.pair(3, "Cy")
        ana, ben, cy = self.sign_in("1", "Ana"), self.sign_in("2", "Ben"), self.sign_in("3", "Cy")
        ids = self.caregiver_ids(ana)
        grant = lambda token, who, on: self.api("POST", f"/api/admin/caregivers/{ids[who]}/admin", token=token, body={"admin": on})
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ben)[0], 403)
        self.assertEqual(grant(ben, "Cy", True)[0], 403)  # a regular guardian cannot make admins
        self.assertEqual(grant(ana, "Ben", True)[0], 200)  # the owner makes Ben an admin
        self.assertTrue(wait_for(lambda: any("now a PathGuide admin" in t for t in self.tg.texts(2))))
        self.assertEqual(self.api("GET", "/api/state", token=ben)[1]["me"], {"name": "Ben", "admin": True, "owner": False, "local": False})
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ben)[1]["me"], {"owner": False})
        self.assertEqual(grant(ben, "Cy", True)[0], 200)  # an admin can add another admin
        self.assertEqual(grant(ben, "Cy", False)[0], 403)  # but cannot remove one
        self.assertIn("only the owner", grant(ben, "Cy", False)[1]["error"])
        self.assertEqual(grant(ben, "Ana", False)[0], 403)  # and certainly not the owner
        saved = json.loads(Path(self.bot.data_path).read_text())
        self.assertEqual((saved["owner"], saved["admins"]), ("1", ["1", "2", "3"]))
        self.assertEqual(grant(ana, "Cy", False)[0], 200)  # the owner removes Cy
        self.assertTrue(wait_for(lambda: any("no longer a PathGuide admin" in t for t in self.tg.texts(3))))
        self.assertEqual(self.api("GET", "/api/admin/overview", token=cy)[0], 403)
        self.assertEqual(grant(ana, "Cy", False)[0], 200)  # removing someone who is not an admin is harmless
        roles = {c["name"]: c["role"] for c in self.api("GET", "/api/admin/overview", token=ana)[1]["caregivers"]}
        self.assertEqual(roles, {"Ana": "owner", "Ben": "admin", "Cy": "guardian"})
        again = self.bot.__class__(self.bot.cfg)
        self.assertEqual((again.owner, again.admins), ("1", {"1", "2"}))  # all of it survives a restart

    def test_admin_requests_are_checked(self):
        self.pair(1, "Ana")
        ana = self.sign_in("1", "Ana")
        self.assertEqual(self.api("POST", "/api/admin/caregivers/0123456789/admin", token=ana, body={"admin": True})[0], 404)
        ids = self.caregiver_ids(ana)
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Ana']}/admin", token=ana, body={"admin": "yes"})[0], 400)
        self.assertEqual(self.api("POST", f"/api/admin/caregivers/{ids['Ana']}/admin", token=None, body={"admin": True})[0], 401)

    def test_an_admin_set_in_config_is_changed_there_not_in_the_app(self):
        self.bot.cfg["admin_chat_ids"] = ["2"]
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ben)[0], 200)  # admin by config, not first
        ids = self.caregiver_ids(ana)
        status, body = self.api("POST", f"/api/admin/caregivers/{ids['Ben']}/admin", token=ana, body={"admin": False})
        self.assertEqual(status, 400)
        self.assertIn("config.json", body["error"])
        ov = self.api("GET", "/api/admin/overview", token=ana)[1]
        self.assertTrue(next(c for c in ov["caregivers"] if c["name"] == "Ben")["via_config"])

    def test_unpairing_a_promoted_admin_removes_their_rights_and_phones(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        ana, ben = self.sign_in("1", "Ana"), self.sign_in("2", "Ben")
        self.api("POST", f"/api/admin/caregivers/{self.caregiver_ids(ana)['Ben']}/admin", token=ana, body={"admin": True})
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ben)[0], 200)
        self.tg.text(2, "/unpair")
        self.assertTrue(wait_for(lambda: "2" not in self.bot.caregivers))
        self.assertNotIn("2", self.bot.admins)
        self.assertEqual(self.api("GET", "/api/admin/overview", token=ben)[0], 401)  # Ben's phone was signed out too

    def test_an_install_from_before_roles_gets_an_admin(self):
        old = Path(self.tmp.name) / "old-caregivers.json"
        old.write_text(json.dumps({"caregivers": {"7": "Old", "8": "New"}}), encoding="utf-8")  # no "admins" key
        cfg = dict(self.bot.cfg, data_file=str(old), guardians_file=str(Path(self.tmp.name) / "g2.json"),
                   settings_file=str(Path(self.tmp.name) / "s2.json"))
        self.assertEqual(self.bot.__class__(cfg).admins, {"7"})  # the one who paired first

    def test_opening_the_event_address_in_a_browser_points_to_the_app(self):
        status, body = self.api("GET", "/event", token=None)
        self.assertEqual(status, 405)
        self.assertIn("guardian app is at /", body["error"])

    def test_telegram_errors_are_explained_with_a_pointer_to_the_docs(self):
        from pathguide_alerts.hints import explain, telegram_topic
        cases = {"Conflict: terminated by other getUpdates request; make sure that only one bot instance is running": "T3",
                 "Unauthorized": "T2", "Not Found": "T2", "Bad Request: chat not found": "T6",
                 "Forbidden: bot was blocked by the user": "T6", "<urlopen error [Errno 11001] getaddrinfo failed>": "T1",
                 "bad response from Telegram: Expecting value": "T1"}
        for message, topic in cases.items():
            self.assertEqual(telegram_topic(message), topic, message)
            self.assertIn(f"Troubleshooting {topic}", explain(message))

    def test_every_pointer_in_the_code_has_a_heading_in_the_docs(self):
        import re
        from pathguide_alerts.hints import TOPICS
        root = Path(__file__).resolve().parents[2]
        doc = (root / "docs" / "RUN-AND-TEST.md").read_text(encoding="utf-8")
        for topic in TOPICS:
            self.assertRegex(doc, rf"(?m)^### {topic} ", f"docs/RUN-AND-TEST.md has no heading for {topic}")
        used = set()
        for path in [root / "alerts" / "alert_bot.py", *(root / "alerts" / "pathguide_alerts").glob("*.py"), root / "tools" / "pathguide.py"]:
            used |= set(re.findall(r"see\(\W?(T\d)\W?\)", path.read_text(encoding="utf-8")))
        self.assertTrue(used, "no pointers found: the pattern is out of date")
        self.assertLessEqual(used, set(TOPICS), "a pointer names a topic that does not exist")

    def test_env_files_are_read_simply(self):
        from pathguide_alerts.config import parse_env_text
        text = "\ufeff# a comment\n\nPATHGUIDE_BOT_TOKEN=123:abc-DEF\nexport PATHGUIDE_PAIR_CODE = \"482 100\"\nPATHGUIDE_X='single'\nNOEQUALS\nPATHGUIDE_URL=http://a/b?c=d\n"
        got = parse_env_text(text.lstrip("\ufeff"))
        self.assertEqual(got, {"PATHGUIDE_BOT_TOKEN": "123:abc-DEF", "PATHGUIDE_PAIR_CODE": "482 100", "PATHGUIDE_X": "single",
                               "PATHGUIDE_URL": "http://a/b?c=d"})

    def test_settings_come_from_config_then_env_file_then_real_environment(self):
        from pathguide_alerts.config import load_config
        d = Path(self.tmp.name)
        (d / "c.json").write_text(json.dumps({"bot_token": "from-config", "listen_port": 1111, "offline_after_sec": 5}), encoding="utf-8")
        (d / ".env").write_text("PATHGUIDE_BOT_TOKEN=from-env-file\nPATHGUIDE_OFFLINE_AFTER_SEC=\nPATHGUIDE_PAIR_CODE=777777\n", encoding="utf-8")
        cfg = load_config(d / "c.json", env_file=d / ".env", environ={})
        self.assertEqual((cfg["bot_token"], cfg["pair_code"]), ("from-env-file", "777777"))  # .env beats config.json
        self.assertEqual((cfg["listen_port"], cfg["offline_after_sec"]), (1111, 5))  # a blank line in .env does not wipe out the config.json value
        cfg = load_config(d / "c.json", env_file=d / ".env", environ={"PATHGUIDE_BOT_TOKEN": "from-real-env"})
        self.assertEqual(cfg["bot_token"], "from-real-env")  # a real environment variable beats .env
        self.assertEqual(load_config(d / "missing.json", env_file=d / "missing.env", environ={})["listen_port"], 8787)  # neither file is needed

    def test_environment_values_get_the_right_type(self):
        from pathguide_alerts.config import load_config
        d = Path(self.tmp.name)
        env = {"PATHGUIDE_ACCEPT_MOCK_EVENTS": "false", "PATHGUIDE_LISTEN_PORT": "9000", "PATHGUIDE_ADMIN_CHAT_IDS": "5, 6 ,,7"}
        cfg = load_config(d / "none.json", env_file=d / "none.env", environ=env)
        self.assertIs(cfg["accept_mock_events"], False)  # the text "false" must not become True
        self.assertEqual((cfg["listen_port"], cfg["admin_chat_ids"]), (9000, ["5", "6", "7"]))
        for text, want in (("TRUE", True), ("yes", True), ("0", False), ("Off", False)):
            self.assertIs(load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_ACCEPT_MOCK_EVENTS": text})["accept_mock_events"], want)
        with self.assertRaisesRegex(ValueError, "PATHGUIDE_ACCEPT_MOCK_EVENTS must be true or false"):
            load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_ACCEPT_MOCK_EVENTS": "maybe"})
        with self.assertRaisesRegex(ValueError, "PATHGUIDE_LISTEN_PORT must be a whole number"):
            load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_LISTEN_PORT": "eighty"})

    def test_the_env_template_is_the_demo_setup_and_has_no_typos(self):
        """.env.example is what `setup` copies, so it must load to the demo defaults and name only real settings."""
        from pathguide_alerts.config import DEFAULTS, load_config, read_env_file
        template = Path(__file__).resolve().parents[2] / ".env.example"
        names = read_env_file(template)
        allowed = {"PATHGUIDE_" + k.upper() for k in DEFAULTS} | {"PATHGUIDE_BOT_URL", "PATHGUIDE_DATA_DIR", "PATHGUIDE_WIFI_SSID", "PATHGUIDE_WIFI_PASSWORD"}
        self.assertEqual(set(names) - allowed, set(), "a name in .env.example is not a setting (a typo would be silently ignored)")
        # the only value a person has to supply is the token; the two keys are generated; nothing else is secret
        self.assertEqual({k for k, v in names.items() if not v and k in ("PATHGUIDE_BOT_TOKEN", "PATHGUIDE_PAIR_CODE", "PATHGUIDE_DEVICE_KEY")},
                         {"PATHGUIDE_BOT_TOKEN", "PATHGUIDE_PAIR_CODE", "PATHGUIDE_DEVICE_KEY"})
        d = Path(self.tmp.name)
        cfg = load_config(d / "none.json", env_file=template, environ={})
        for key in ("listen_host", "listen_port", "auth_mode", "accept_mock_events", "offline_after_sec"):
            self.assertEqual(cfg[key], DEFAULTS[key], f"{key} in .env.example is not the built-in default")
        self.assertEqual((cfg["auth_mode"], cfg["listen_host"], cfg["accept_mock_events"]), ("auto", "127.0.0.1", True))  # the demo defaults
        self.assertEqual((cfg["bot_token"], cfg["pair_code"], cfg["device_key"]), ("", "", ""))  # blank, so setup knows to fill them

    def test_one_data_folder_and_a_chosen_env_file(self):
        from pathguide_alerts.config import load_config
        d = Path(self.tmp.name)
        cfg = load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_DATA_DIR": str(d / "disk")})
        self.assertEqual([Path(cfg[k]) for k in ("data_file", "guardians_file", "settings_file")],
                         [d / "disk" / "caregivers.json", d / "disk" / "guardians.json", d / "disk" / "settings.json"])
        cfg = load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_DATA_DIR": str(d / "disk"), "PATHGUIDE_DATA_FILE": "mine.json"})
        self.assertEqual(cfg["data_file"], "mine.json")  # an explicit file name still wins
        (d / "elsewhere.env").write_text("PATHGUIDE_BOT_TOKEN=chosen\n", encoding="utf-8")
        self.assertEqual(load_config(d / "none.json", environ={"PATHGUIDE_ENV_FILE": str(d / "elsewhere.env")})["bot_token"], "chosen")

    # ---------------------------------------------------------------- sign-in modes: always, auto, off
    def extra_bot(self, **overrides):
        """A second bot (own fake Telegram, own files) in another sign-in mode. Returns (bot, port, fake telegram)."""
        tg = FakeTelegram()
        d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        cfg = dict(alert_bot.DEFAULTS, bot_token=TOKEN, pair_code="4821", device_key="k3y", listen_port=0, telegram_api=tg.url,
                   poll_timeout_sec=1, offline_after_sec=600, app_dir=str(self.app_dir), guardians_file=str(d / "g.json"),
                   data_file=str(d / "c.json"), settings_file=str(d / "s.json"), routes_file=str(d / "r.json"), **overrides)
        bot, server = alert_bot.start(cfg)

        def stop():
            bot.stop_event.set()
            server.shutdown()
            tg.server.shutdown()
        self.addCleanup(stop)
        return bot, server.server_port, tg

    def call(self, port, path, headers=None, method="GET", body=None):
        """A request with exact control over its headers (Host, Origin, proxy headers). Returns (status, parsed JSON)."""
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        try:
            return resp.status, json.loads(raw)
        except ValueError:
            return resp.status, raw

    def test_auto_mode_lets_this_computer_in_without_signing_in(self):
        bot, port, tg = self.extra_bot(auth_mode="auto")
        status, state = self.call(port, "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["me"], {"name": "This computer", "admin": True, "owner": True, "local": True})
        self.assertEqual(self.call(port, "/api/events")[0], 200)
        self.assertEqual(self.call(port, "/api/admin/overview")[0], 200)
        self.assertEqual(self.call(port, "/api/signout", method="POST", body={})[0], 200)  # nothing to sign out of, and not an error
        self.assertEqual(self.call(port, "/api/state")[0], 200)  # still in
        # the local user can acknowledge an SOS, under the name "This computer"
        bot.handle_event({"type": "sos"})
        sos = self.call(port, "/api/events")[1]["events"][0]
        self.assertEqual(self.call(port, f"/api/events/{sos['id']}/ack", method="POST", body={})[0], 200)
        self.assertEqual(bot.events.get(sos["id"])["ack"]["by"], "This computer")
        overview = self.call(port, "/api/admin/overview")[1]
        self.assertEqual({c["id"]: c["state"] for c in overview["checks"]}["auth"], "ok")
        self.assertIn("skips sign-in", {c["id"]: c["detail"] for c in overview["checks"]}["auth"])

    def test_auto_mode_does_not_trust_requests_that_arrive_through_a_tunnel_or_another_site(self):
        bot, port, tg = self.extra_bot(auth_mode="auto")
        local = {"Host": f"127.0.0.1:{port}"}
        self.assertEqual(self.call(port, "/api/state", local)[0], 200)
        self.assertEqual(self.call(port, "/api/state", {"Host": f"localhost:{port}"})[0], 200)
        self.assertEqual(self.call(port, "/api/state", {**local, "Origin": f"http://127.0.0.1:{port}"})[0], 200)  # the app itself
        # all of these reach the bot FROM this computer, because that is how a tunnel connects. None may count as local.
        remote = {
            "a tunnel's public name": {"Host": "likelihood-pretty-permits-endless.trycloudflare.com"},
            "a cloud host's name": {"Host": "pathguide.onrender.com"},
            "the laptop's network address": {"Host": "192.168.1.20:8787"},
            "a proxy header": {**local, "X-Forwarded-For": "203.0.113.9"},
            "Cloudflare's header": {**local, "CF-Connecting-IP": "203.0.113.9"},
            "Cloudflare's request id": {**local, "Cf-Ray": "8a1b2c3d4e5f-HKG"},
            "a Forwarded header": {**local, "Forwarded": "for=203.0.113.9"},
            "another web page": {**local, "Origin": "http://evil.example"},
            "another site, by the browser's own label": {**local, "Sec-Fetch-Site": "cross-site"},
            "a page on another port of this computer": {**local, "Origin": "http://localhost:3000"},
        }
        for what, headers in remote.items():
            status, body = self.call(port, "/api/state", headers)
            self.assertEqual(status, 401, f"{what} must not be treated as this computer")
            self.assertEqual(self.call(port, "/api/admin/overview", headers)[0], 401, what)
            self.assertEqual(self.call(port, "/api/events/0000000000000-000001/ack", headers, "POST", {})[0], 401, what)
        # a real sign-in still works from anywhere, and then it is that person, not "this computer"
        bot.caregivers["1"] = "Ana"
        bot.owner = "1"
        code = bot.pairing.issue("1", "Ana")
        status, paired = self.call(port, "/api/pair", {"Host": "x.trycloudflare.com"}, "POST", {"code": code})
        self.assertEqual(status, 200)
        status, state = self.call(port, "/api/state", {"Host": "x.trycloudflare.com", "Authorization": f"Bearer {paired['token']}"})
        self.assertEqual((status, state["me"]["name"], state["me"]["local"]), (200, "Ana", False))
        self.assertEqual(self.call(port, "/health", {"Host": "x.trycloudflare.com"})[1], {"ok": True})  # a stranger still learns nothing

    def test_auto_mode_acts_as_the_owner_when_there_is_one(self):
        bot, port, tg = self.extra_bot(auth_mode="auto")
        bot.caregivers.update({"1": "Ana", "2": "Ben"})
        bot.owner = "1"
        bot.admins.add("1")
        state = self.call(port, "/api/state")[1]
        self.assertEqual(state["me"], {"name": "Ana", "admin": True, "owner": True, "local": True})
        ids = {c["name"]: c["id"] for c in self.call(port, "/api/admin/overview")[1]["caregivers"]}
        self.assertEqual(self.call(port, f"/api/admin/caregivers/{ids['Ben']}/admin", method="POST", body={"admin": True})[0], 200)
        self.assertTrue(bot.is_admin("2"))
        self.assertEqual(self.call(port, f"/api/admin/caregivers/{ids['Ana']}/admin", method="POST", body={"admin": False})[0], 403)  # the owner is still fixed

    def test_always_mode_never_skips_sign_in_even_from_this_computer(self):
        bot, port, tg = self.extra_bot(auth_mode="always")
        self.assertEqual(self.call(port, "/api/state", {"Host": f"127.0.0.1:{port}"})[0], 401)
        self.assertEqual(self.call(port, "/api/admin/overview")[0], 401)

    def test_off_mode_has_no_sign_in_but_answers_only_this_computer(self):
        bot, port, tg = self.extra_bot(auth_mode="off")
        self.assertEqual(self.call(port, "/api/state")[1]["me"]["local"], True)
        self.assertEqual(self.call(port, "/api/admin/overview")[0], 200)
        for headers in ({"Host": "x.trycloudflare.com"}, {"X-Forwarded-For": "203.0.113.9"}, {"Origin": "http://evil.example"}):
            status, body = self.call(port, "/api/state", headers)
            self.assertEqual(status, 403, headers)  # not "please sign in": nobody can
            self.assertIn("only answers the computer it runs on", body["error"])
            self.assertEqual(self.call(port, "/api/pair", headers, "POST", {"code": "1234"})[0], 403)
        # device events are not part of the guardian app: the device key still decides those
        req = urllib.request.Request(f"http://127.0.0.1:{port}/event", data=json.dumps({"type": "heartbeat"}).encode(),
                                     headers={"Content-Type": "application/json", "X-Device-Key": "k3y", "Host": "x.trycloudflare.com"})
        self.assertEqual(urllib.request.urlopen(req, timeout=10).status, 200)
        checks = {c["id"]: c for c in self.call(port, "/api/admin/overview")[1]["checks"]}
        self.assertEqual(checks["auth"]["state"], "warn")

    def test_sign_in_off_refuses_to_start_on_the_network(self):
        from pathguide_alerts.server import start
        cfg = dict(alert_bot.DEFAULTS, bot_token=TOKEN, auth_mode="off", listen_host="0.0.0.0", listen_port=0)
        with self.assertRaisesRegex(ValueError, "listen_host 127.0.0.1"):
            start(cfg)

    def test_the_sign_in_mode_is_validated_and_defaults_to_auto(self):
        from pathguide_alerts.config import load_config
        d = Path(self.tmp.name)
        self.assertEqual(load_config(d / "none.json", env_file=d / "none.env", environ={})["auth_mode"], "auto")
        self.assertEqual(load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_AUTH_MODE": " Always "})["auth_mode"], "always")
        with self.assertRaisesRegex(ValueError, "PATHGUIDE_AUTH_MODE .* must be auto, always, open or off"):
            load_config(d / "none.json", env_file=d / "none.env", environ={"PATHGUIDE_AUTH_MODE": "none"})

    def test_mock_events_can_be_turned_off(self):
        self.assertEqual(self.post({"type": "heartbeat", "source": "mock"}), 200)
        self.bot.cfg["accept_mock_events"] = False
        self.assertEqual(self.post({"type": "heartbeat", "source": "mock"}), 400)
        self.assertEqual(self.post({"type": "sos", "source": "mock"}), 400)
        self.assertFalse(self.bot.status_json()["sos_active"])  # a refused event changes nothing
        self.assertEqual(self.post({"type": "heartbeat", "source": "gps"}), 200)
        self.assertEqual(self.post({"type": "heartbeat"}), 200)  # no source means a real device

    def test_too_many_wrong_telegram_pair_codes_block_the_chat(self):
        for _ in range(5):
            self.tg.text(5, "/start 0000")
        self.assertTrue(wait_for(lambda: any("Too many wrong" in t for t in self.tg.texts(5))))
        self.tg.text(5, "/start 4821")  # the right code, but the chat is blocked
        time.sleep(1.5)
        self.assertNotIn("5", self.bot.caregivers)

    def test_bot_serves_the_app_files_only_from_the_app_folder(self):
        status, body = self.api("GET", "/", token=None)
        self.assertEqual((status, body), (200, b"<html>guardian app</html>"))
        self.assertEqual(self.api("GET", "/sw.js", token=None)[0], 200)
        self.assertEqual(self.api("GET", "/missing.js", token=None)[0], 404)
        # http.client sends the path as given, so this really tries to leave the app folder
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        conn.request("GET", "/../caregivers.json")
        self.assertEqual(conn.getresponse().status, 404)
        conn.close()

    def test_where_and_status(self):
        self.pair(1)
        self.tg.text(1, "/where")
        self.assertTrue(wait_for(lambda: any("No wearer location" in t for t in self.tg.texts(1))))
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338, "battery": 80})
        self.tg.text(1, "/where")
        self.assertTrue(wait_for(lambda: self.tg.sent("sendLocation", 1)))
        self.assertTrue(any("maps.google.com/?q=14.597000,121.033800" in t for t in self.tg.texts(1)))
        self.tg.text(1, "/status")
        self.assertTrue(wait_for(lambda: any("🔋 Band battery: 80%" in t for t in self.tg.texts(1))))

    def test_sos_ack_flow(self):
        self.pair(1, "Ana")
        self.pair(2, "Ben")
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338})
        self.assertEqual(self.post({"type": "sos"}), 200)
        self.assertTrue(any("asking for help" in t for t in self.tg.texts(1)))
        self.assertTrue(any("asking for help" in t for t in self.tg.texts(2)))
        sos_msg = [p for p in self.tg.sent("sendMessage", 1) if "asking for help" in p["text"]][0]
        self.assertIn("inline_keyboard", sos_msg["reply_markup"])
        self.assertTrue(self.tg.sent("sendLocation", 2))
        # Ben acknowledges -> everyone told, buttons removed, no more reminders
        self.tg.tap(2, sos_msg["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "Ben")
        self.assertTrue(wait_for(lambda: any("Ben is responding" in t for t in self.tg.texts(1))))
        self.assertTrue(self.tg.sent("editMessageReplyMarkup"))
        before = len(self.tg.texts(1))
        time.sleep(2.5)
        self.assertFalse(any("REMINDER" in t for t in self.tg.texts(1)[before:]))

    def test_sos_reminders_then_give_up(self):
        self.pair(1)
        self.post({"type": "sos"})
        self.assertTrue(wait_for(lambda: any("REMINDER 2/2" in t for t in self.tg.texts(1)), 6))
        self.assertTrue(wait_for(lambda: any("no response" in t for t in self.tg.texts(1)), 6))
        self.assertTrue(any("unknown" in t for t in self.tg.texts(1)))  # no GPS fix yet

    def test_offline_back_online_low_battery(self):
        self.pair(1)
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338, "battery": 50})
        self.assertTrue(wait_for(lambda: any("has been offline" in t for t in self.tg.texts(1)), 6))
        self.post({"type": "heartbeat", "battery": 15})
        self.assertTrue(any("back online" in t for t in self.tg.texts(1)))
        self.assertTrue(any("battery is low (15%)" in t for t in self.tg.texts(1)))
        self.post({"type": "heartbeat", "battery": 14})
        self.assertEqual(sum("battery is low" in t for t in self.tg.texts(1)), 1)  # no spam

    def test_live_tracking(self):
        self.pair(1)
        self.post({"type": "location", "lat": 14.597, "lon": 121.0338})
        self.tg.text(1, "/track")
        self.assertTrue(wait_for(lambda: any(p.get("live_period") for p in self.tg.sent("sendLocation", 1))))
        self.post({"type": "location", "lat": 14.598, "lon": 121.0340})
        edits = self.tg.sent("editMessageLiveLocation", 1)
        self.assertEqual(edits[-1]["latitude"], 14.598)
        self.tg.text(1, "/stoptrack")
        self.assertTrue(wait_for(lambda: self.tg.sent("stopMessageLiveLocation", 1)))


class RouteLearnerTest(unittest.TestCase):
    """Familiar routes: pattern-based route recognition (alerts/pathguide_alerts/routes.py)."""

    LAT0, LON0 = 14.5976, 121.0344

    def setUp(self):
        from pathguide_alerts import routes
        self.routes = routes
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "routes.json"
        self.rl = routes.RouteLearner(self.path, enabled=False)   # most tests start from the owner's switch being off
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def on(self, consent=True):
        self.rl.set_enabled(True)
        if consent:
            self.rl.give_consent("Wen")

    def walk(self, k, source="phone", n=30, step=0.0002, dlat=0.0, dlon=0.0):
        """One walk along a street, on its own day (k days ago), a position every 10 s. Returns the last timestamp."""
        t0 = self.now - k * 86400
        alert = None
        for i in range(n):
            alert = self.rl.observe(self.LAT0 + i * step + dlat, self.LON0 + dlon, t0 + i * 10, source) or alert
        return t0 + (n - 1) * 10

    def test_nothing_is_kept_until_the_owner_switches_it_on_and_the_wearer_says_yes(self):
        self.walk(3)  # switched off: nothing is recorded
        self.rl.tick(self.now + 5000)
        self.assertEqual((self.rl.walks, self.rl.cur), ([], None))
        self.on(consent=False)  # the owner's switch alone is not enough
        self.walk(3)
        self.rl.tick(self.now + 99999)
        self.assertEqual((self.rl.walks, self.rl.recording), ([], False))
        self.rl.give_consent("Wen")
        self.walk(3, source="mock")  # simulated positions are never recorded
        self.rl.tick(self.now + 99999)
        self.assertEqual(self.rl.walks, [])
        self.walk(3, source="phone")
        self.rl.tick(self.now + 99999)
        self.assertEqual(len(self.rl.walks), 1)
        self.rl.set_enabled(False)  # switched off again: recording stops and a walk in progress is dropped
        self.assertFalse(self.rl.recording)

    def test_the_owners_switch_starts_on_but_nothing_is_kept_until_the_wearer_says_yes(self):
        self.rl = self.routes.RouteLearner(self.path)  # the default
        self.assertEqual((self.rl.enabled, self.rl.recording), (True, False))
        self.walk(3)
        self.rl.tick(self.now + 99999)
        self.assertEqual(self.rl.walks, [])  # on, but the wearer has not said yes: nothing is recorded
        self.rl.give_consent("Wen")
        self.walk(3)
        self.rl.tick(self.now + 99999)
        self.assertEqual(len(self.rl.walks), 1)
        self.rl.set_enabled(False)  # the owner can still switch it off, and that choice is kept
        self.assertFalse(self.routes.RouteLearner(self.path).enabled)
        self.assertTrue(self.routes.RouteLearner(self.path.with_name("nothing-saved.json")).enabled)  # no saved choice: the default applies

    def test_three_walks_make_a_familiar_route_and_a_short_one_is_not_a_walk(self):
        self.on()
        for k in (3, 2):
            self.walk(k)
        self.rl.tick(self.now - 86400 + 99999)
        self.assertFalse(self.rl.ready())
        self.assertEqual(self.rl.public()["cells"], [])  # not enough walks yet: nothing is drawn
        self.walk(1)
        self.rl.tick(self.now + 99999)
        self.assertTrue(self.rl.ready())
        cells = self.rl.public()["cells"]
        self.assertGreaterEqual(len(cells), 15)
        self.assertLess(max(abs(c[0] - self.LAT0) for c in cells), 0.01)
        self.rl.delete_all()
        self.on()
        self.walk(1, n=3)  # a phone lying on a desk: fewer than 5 cells is not a walk
        self.rl.tick(self.now + 99999)
        self.assertEqual(self.rl.walks, [])

    def test_a_sustained_departure_alerts_once_and_is_re_armed_by_returning(self):
        self.on()
        for k in (3, 2, 1):
            self.walk(k)
        self.rl.tick(self.now + 99999)
        t = self.now + 100000
        near = (self.LAT0 + 0.003, self.LON0 + 0.0003)  # on the street, about 30 m to the side: still familiar
        self.assertIsNone(self.rl.observe(near[0], near[1], t, "phone"))
        far = (self.LAT0 + 0.05, self.LON0 + 0.05)  # kilometres away
        self.assertIsNone(self.rl.observe(far[0], far[1], t + 10, "phone"))      # just left: not yet
        self.assertIsNone(self.rl.observe(far[0], far[1], t + 10 + 119, "phone"))  # 119 s: still not sustained
        alert = self.rl.observe(far[0], far[1], t + 10 + 120, "phone")          # 2 minutes: alert
        self.assertEqual(alert["minutes"], 2)
        self.assertGreater(alert["meters"], 1000)
        self.assertIsNone(self.rl.observe(far[0], far[1], t + 400, "phone"))     # one alert only
        for i in range(8):  # back on the street for over a minute: re-armed
            self.rl.observe(self.LAT0 + 0.003, self.LON0, t + 500 + i * 10, "phone")
        self.assertIsNone(self.rl.observe(far[0], far[1], t + 700, "phone"))
        self.assertIsNotNone(self.rl.observe(far[0], far[1], t + 700 + 120, "phone"))

    def test_a_small_detour_is_not_a_departure_and_the_distance_and_time_are_the_clients_to_set(self):
        self.on()
        for k in (3, 2, 1):
            self.walk(k)
        self.rl.tick(self.now + 99999)
        self.rl.set_setting("depart_min", 0)
        t = self.now + 100000
        self.assertIsNone(self.rl.observe(self.LAT0 + 0.003, self.LON0 + 0.0012, t, "phone"))  # ~130 m off: under the 150 m default
        self.rl.set_setting("depart_m", 100)
        self.assertIsNotNone(self.rl.observe(self.LAT0 + 0.003, self.LON0 + 0.0012, t + 1, "phone"))
        self.assertTrue(self.routes.valid_setting("depart_min", 0))
        for name, bad in (("familiar_walks", 1), ("familiar_walks", 21), ("depart_m", 49), ("depart_m", True), ("depart_min", 61), ("depart_min", "2"), ("depart_min", 1.5)):
            self.assertFalse(self.routes.valid_setting(name, bad), (name, bad))

    def test_a_simulated_position_is_checked_but_not_recorded(self):
        self.on()
        for k in (3, 2, 1):
            self.walk(k)
        self.rl.tick(self.now + 99999)
        self.rl.set_setting("depart_min", 0)
        before = len(self.rl.walks)
        self.assertIsNotNone(self.rl.observe(self.LAT0 + 0.05, self.LON0, self.now + 100000, "mock"))
        self.rl.tick(self.now + 999999)
        self.assertEqual((len(self.rl.walks), self.rl.cur), (before, None))

    def test_frequent_places_come_from_stops_on_different_days_and_a_guardian_can_name_them(self):
        self.on()
        for k in (2, 1):  # on two different days the wearer stands in one spot for six minutes, then walks on
            t0 = self.now - k * 86400
            for i in range(37):
                self.rl.observe(self.LAT0, self.LON0, t0 + i * 10, "phone")
            for i in range(10):
                self.rl.observe(self.LAT0 + (i + 1) * 0.0003, self.LON0, t0 + 400 + i * 10, "phone")
        self.rl.tick(self.now + 99999)
        places = self.rl.places()
        self.assertEqual((len(places), places[0]["days"], places[0]["label"]), (1, 2, None))
        self.assertTrue(self.rl.label_place(places[0]["id"], "  Home\x00\x07  "))
        self.assertEqual(self.rl.places()[0]["label"], "Home")  # control characters and spaces are removed
        self.assertTrue(self.rl.label_place(places[0]["id"], "x" * 100))
        self.assertEqual(len(self.rl.places()[0]["label"]), 40)
        self.assertFalse(self.rl.label_place("deadbeef", "Nope"))
        self.assertTrue(self.rl.label_place(places[0]["id"], ""))  # an empty name clears it
        self.assertIsNone(self.rl.places()[0]["label"])

    def test_only_cells_and_days_are_stored_and_old_walks_are_deleted_after_30_days(self):
        self.on()
        for k in (3, 2, 1):
            self.walk(k)
        self.rl.tick(self.now + 99999)
        text = self.path.read_text(encoding="utf-8")
        import re
        self.assertIsNone(re.search(r"\d+\.\d+", text), "a stored coordinate or time with decimals")  # whole numbers only: grid cells
        saved = json.loads(text)
        self.assertEqual(set(saved), {"v", "enabled", "consent", "settings", "walks", "stops", "labels"})
        self.assertEqual(set(saved["walks"][0]), {"day", "cells", "source"})
        again = self.routes.RouteLearner(self.path, enabled=False)  # it survives a restart
        self.assertEqual((again.enabled, again.consent["by"], len(again.walks)), (True, "Wen", 3))
        self.rl.walks.append({"day": "2001-01-01", "cells": [[1, 1]] * 6, "source": "phone"})
        self.rl.stops.append({"day": "2001-01-01", "cell": [1, 1]})
        self.rl.prune()
        self.assertEqual((len(self.rl.walks), len(self.rl.stops)), (3, 0))

    def test_deleting_removes_everything_including_the_wearers_yes(self):
        self.on()
        for k in (3, 2, 1):
            self.walk(k)
        self.rl.tick(self.now + 99999)
        self.assertTrue(self.rl.delete_all())
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual((saved["walks"], saved["stops"], saved["labels"], saved["consent"]), ([], [], {}, None))
        self.assertEqual((self.rl.recording, self.rl.enabled), (False, True))  # the owner's switch is the owner's
        self.assertEqual(self.rl.public()["cells"], [])

    def test_sample_walks_for_a_demo(self):
        self.on(consent=False)
        line = [[self.LAT0 + i * 0.0002, self.LON0] for i in range(20)]
        self.assertEqual(self.rl.load_sample(line[:5]), 0)  # too short a route
        self.assertEqual(self.rl.load_sample(line), 4)
        status = self.rl.status()
        self.assertEqual((status["walks"], status["has_sample"], status["places"]), (4, True, 1))
        self.assertGreaterEqual(len(self.rl.public()["cells"]), 15)
        self.rl.delete_all()
        self.assertFalse(self.rl.status()["has_sample"])

    def test_a_damaged_file_is_ignored_not_fatal(self):
        self.path.write_text("{not json", encoding="utf-8")
        again = self.routes.RouteLearner(self.path, enabled=False)
        self.assertEqual((again.enabled, again.walks), (False, []))
        self.path.write_text(json.dumps({"enabled": True, "walks": ["x", {"day": 5}], "settings": {"depart_m": "far"}}), encoding="utf-8")
        again = self.routes.RouteLearner(self.path, enabled=False)
        self.assertEqual((again.walks, again.settings["depart_m"]), ([], 150))


class TelegramSlowDownTest(unittest.TestCase):
    """Telegram's "Too Many Requests: retry after N": wait that long, and explain it as the right problem."""

    def test_the_wait_telegram_asks_for_is_kept_and_respected(self):
        from pathguide_alerts.telegram import Telegram, TelegramError, retry_delay
        replies = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                body = json.dumps(replies[0]).encode()
                self.send_response(429)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            tg = Telegram(f"http://127.0.0.1:{server.server_port}", "123:T")
            for reply in ({"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 32", "parameters": {"retry_after": 32}},
                          {"ok": False, "error_code": 429, "description": "Too Many Requests: retry after 12"}):  # the number only in the text
                replies[:] = [reply]
                with self.assertRaises(TelegramError) as caught:
                    tg.call("getUpdates")
                self.assertEqual(caught.exception.retry_after, 32 if "parameters" in reply else 12)
        finally:
            server.shutdown()
        # a growing pause, and never shorter than the wait Telegram asked for
        self.assertEqual([retry_delay(n, TelegramError("x")) for n in (1, 2, 11)], [3, 6, 30])
        self.assertEqual(retry_delay(1, TelegramError("Too Many Requests: retry after 32", retry_after=32)), 33)
        self.assertEqual(retry_delay(1, TelegramError("Too Many Requests", retry_after=2)), 3)  # a short ask: the usual pause
        self.assertEqual(retry_delay(1, TelegramError("x", retry_after=9999)), 300)  # and never more than 5 minutes
        self.assertEqual(retry_delay(1, OSError("timed out")), 3)

    def test_too_many_requests_is_explained_as_slow_down_not_as_a_dead_network(self):
        from pathguide_alerts.hints import explain, telegram_topic
        from pathguide_alerts.telegram import TelegramError
        err = TelegramError("Too Many Requests: retry after 32", retry_after=32)
        self.assertEqual(telegram_topic(err), "T11")
        text = explain(err)
        self.assertIn("slow down", text)
        self.assertIn("Troubleshooting T11", text)
        self.assertNotIn("DNS", text)
        self.assertEqual(telegram_topic(OSError("The read operation timed out")), "T1")  # a real network problem is still T1
        self.assertEqual(telegram_topic(TelegramError("Conflict: terminated by other getUpdates request")), "T3")


class LocalOnlyNoTelegramTest(unittest.TestCase):
    """When PATHGUIDE_BOT_TOKEN is blank, the server runs locally without calling Telegram, while keeping sign-in rules intact."""

    def test_runs_without_telegram_handles_events_and_redeems_local_phone_code(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = dict(
                alert_bot.DEFAULTS,
                bot_token="",
                pair_code="482100",
                device_key="local-key",
                listen_port=0,
                telegram_api="http://127.0.0.1:1",  # unreachable on purpose: must never be called
                poll_timeout_sec=1,
                auth_mode="auto",
                app_dir="",
                data_file=str(Path(d) / "c.json"),
                guardians_file=str(Path(d) / "g.json"),
                settings_file=str(Path(d) / "s.json"),
                routes_file=str(Path(d) / "r.json"),
            )
            bot, server = alert_bot.start(cfg)
            port = server.server_port
            try:
                self.assertFalse(bot.telegram_enabled)
                # Device heartbeat & SOS work without touching Telegram
                for payload in (
                    {"type": "heartbeat", "lat": 14.6, "lon": 121.05, "source": "mock"},
                    {"type": "sos", "lat": 14.6, "lon": 121.05, "source": "mock"},
                ):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/event",
                        data=json.dumps(payload).encode(),
                        headers={"Content-Type": "application/json", "X-Device-Key": "local-key"},
                    )
                    with urllib.request.urlopen(req, timeout=5) as r:
                        self.assertEqual(r.status, 200)
                # Local computer skips sign-in under auto; look-alike proxy request is still 401
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as r:
                    state = json.loads(r.read())
                self.assertTrue(state["sos_active"])
                proxied = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/state",
                    headers={"X-Forwarded-For": "203.0.113.5"},
                )
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(proxied, timeout=5)
                self.assertEqual(caught.exception.code, 401)
                # Local PC admin endpoint issues a PG-XXXX code without Telegram; proxy/remote callers are still rejected
                proxy_code = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/admin/app-code",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "X-Forwarded-For": "203.0.113.5"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(proxy_code, timeout=5)
                self.assertEqual(caught.exception.code, 401)
                local_code_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/admin/app-code",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(local_code_req, timeout=5) as r:
                    issued = json.loads(r.read())["code"]
                self.assertTrue(issued.startswith("PG-"))
                pair_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/pair",
                    data=json.dumps({"code": issued}).encode(),
                    headers={"Content-Type": "application/json", "X-Forwarded-For": "192.168.1.50"},
                )
                with urllib.request.urlopen(pair_req, timeout=5) as r:
                    token = json.loads(r.read())["token"]
                authed = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/state",
                    headers={"Authorization": f"Bearer {token}", "X-Forwarded-For": "192.168.1.50"},
                )
                with urllib.request.urlopen(authed, timeout=5) as r:
                    st_body = json.loads(r.read())
                    self.assertEqual(r.status, 200)
                    self.assertTrue(st_body["me"]["admin"])
            finally:
                server.shutdown()
                server.server_close()
                bot.stop_event.set()

    def test_native_wearer_app_api_pairs_sends_gps_sos_and_routes_without_faking_band_online(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = dict(
                alert_bot.DEFAULTS,
                bot_token="",
                pair_code="482100",
                device_key="local-key",
                listen_port=0,
                telegram_api="http://127.0.0.1:1",
                poll_timeout_sec=1,
                auth_mode="auto",
                app_dir="",
                data_file=str(Path(d) / "c.json"),
                guardians_file=str(Path(d) / "g.json"),
                settings_file=str(Path(d) / "s.json"),
                routes_file=str(Path(d) / "r.json"),
            )
            bot, server = alert_bot.start(cfg)
            port = server.server_port

            def call(method, path, body=None, token=None):
                headers = {}
                data = None
                if body is not None:
                    data = json.dumps(body).encode()
                    headers["Content-Type"] = "application/json"
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
                try:
                    with urllib.request.urlopen(req, timeout=5) as r:
                        return r.status, json.loads(r.read())
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read())

            try:
                # Reject unauthenticated wearer requests
                self.assertEqual(call("GET", "/api/wearer/status")[0], 401)
                self.assertEqual(call("POST", "/api/wearer/sos", {})[0], 401)

                # Pair with 6-digit wearer code
                wcode = bot.wearer.issue_code()
                self.assertEqual(call("POST", "/api/wearer/pair", {"code": "000000"})[0], 401)
                st, paired = call("POST", "/api/wearer/pair", {"code": wcode, "name": "Wen"})
                self.assertEqual(st, 200)
                wtoken = paired["token"]
                self.assertTrue(paired["status"]["paired"])
                self.assertEqual(paired["status"]["name"], "Wen")

                # Live GPS updates map with source="phone" and NEVER marks the band online
                st, loc = call("POST", "/api/wearer/location", {"lat": 14.599, "lon": 121.045, "accuracy_m": 9.5, "battery": 84, "charging": False}, token=wtoken)
                self.assertEqual(st, 200)
                self.assertTrue(loc["status"]["sharing"])
                self.assertFalse(loc["status"]["band_online"])
                self.assertEqual(loc["status"]["phone_battery"], 84)
                self.assertEqual(loc["status"]["phone_charging"], False)
                _, app_state = call("GET", "/api/state")
                self.assertFalse(app_state["online"])  # band is still offline!
                self.assertIsNone(app_state["battery"])  # bodyband battery stays separate/unreported
                self.assertEqual(app_state["phone_location"]["battery"], 84)
                self.assertEqual(app_state["phone_location"]["charging"], False)
                self.assertEqual(app_state["fix"]["source"], "phone")
                self.assertAlmostEqual(app_state["fix"]["lat"], 14.599, places=4)

                # Standalone phone battery endpoint updates wearer phone battery without touching band state
                st, batt = call("POST", "/api/wearer/battery", {"battery": 79, "charging": True}, token=wtoken)
                self.assertEqual((st, batt["status"]["phone_battery"], batt["status"]["phone_charging"]), (200, 79, True))
                self.assertEqual(call("POST", "/api/wearer/battery", {"battery": 150}, token=wtoken)[0], 400)
                _, app_state = call("GET", "/api/state")
                self.assertIsNone(app_state["battery"])
                self.assertFalse(app_state["online"])
                self.assertEqual(app_state["phone_location"]["battery"], 79)
                self.assertEqual(app_state["phone_location"]["charging"], True)

                # Route consent + forget
                st, r_yes = call("POST", "/api/wearer/routes", {"consent": True}, token=wtoken)
                self.assertEqual((st, r_yes["status"]["routes_consent"]), (200, True))
                st, r_del = call("POST", "/api/wearer/routes", {"forget": True}, token=wtoken)
                self.assertEqual((st, r_del["status"]["routes_consent"]), (200, False))

                # Confirmed SOS raises real SOS on Guardian map without marking band online
                st, sos = call("POST", "/api/wearer/sos", {}, token=wtoken)
                self.assertEqual((st, sos["status"]["sos_active"], sos["status"]["band_online"]), (200, True, False))
                _, app_state = call("GET", "/api/state")
                self.assertTrue(app_state["sos_active"])
                self.assertFalse(app_state["online"])

                # Stop location + unpair revokes token
                st, stopped = call("POST", "/api/wearer/stop-location", {}, token=wtoken)
                self.assertEqual((st, stopped["status"]["sharing"]), (200, False))
                self.assertEqual(call("POST", "/api/wearer/unpair", {}, token=wtoken)[0], 200)
                self.assertEqual(call("GET", "/api/wearer/status", token=wtoken)[0], 401)
            finally:
                server.shutdown()
                server.server_close()
                bot.stop_event.set()


if __name__ == "__main__":
    unittest.main(verbosity=2)
