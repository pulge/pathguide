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


class FakeTelegram:
    """Records every Bot API call; serves queued updates to getUpdates."""

    def __init__(self):
        self.calls, self.updates, self.next_id, self.msg_id = [], [], 1, 100
        self.cond = threading.Condition()
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                method = self.path.rsplit("/", 1)[-1]
                params = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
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
                   data_file=str(Path(self.tmp.name) / "caregivers.json"))
        self.bot, self.server = alert_bot.start(cfg)
        self.events = f"http://127.0.0.1:{self.server.server_port}/event"
        self.token = None
        self.token = self.sign_in("900", "Gia")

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
                   data_file=str(d / "c.json"), settings_file=str(d / "s.json"), **overrides)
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
        with self.assertRaisesRegex(ValueError, "PATHGUIDE_AUTH_MODE .* must be auto, always or off"):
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
        self.assertTrue(wait_for(lambda: any("Band battery: 80%" in t for t in self.tg.texts(1))))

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
