#!/usr/bin/env python3
"""
End-to-end test of alert_bot.py against a fake Telegram Bot API (no internet).

    python tests/test_alert_bot.py
"""

import json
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
        cfg = dict(alert_bot.DEFAULTS, bot_token=TOKEN, pair_code="4821", device_key="k3y",
                   listen_port=0, telegram_api=self.tg.url, poll_timeout_sec=1,
                   offline_after_sec=2, sos_repeat_sec=1, sos_max_repeats=2,
                   data_file=str(Path(self.tmp.name) / "caregivers.json"))
        self.bot, self.server = alert_bot.start(cfg)
        self.events = f"http://127.0.0.1:{self.server.server_port}/event"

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

    def test_where_and_status(self):
        self.pair(1)
        self.tg.text(1, "/where")
        self.assertTrue(wait_for(lambda: any("No GPS" in t for t in self.tg.texts(1))))
        self.post({"type": "heartbeat", "lat": 14.597, "lon": 121.0338, "battery": 80})
        self.tg.text(1, "/where")
        self.assertTrue(wait_for(lambda: self.tg.sent("sendLocation", 1)))
        self.assertTrue(any("maps.google.com/?q=14.597000,121.033800" in t for t in self.tg.texts(1)))
        self.tg.text(1, "/status")
        self.assertTrue(wait_for(lambda: any("Battery: 80%" in t for t in self.tg.texts(1))))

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
