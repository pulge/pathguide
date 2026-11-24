#!/usr/bin/env python3
"""
Tests for alerts/band_bridge.py against a fake band (a TCP server that speaks the telemetry of
docs/PROTOCOL.md section 4) and a recording event server. No internet and no hardware needed.
The last test runs the real alert bot behind the bridge.

    python alerts/tests/test_band_bridge.py
"""

import json
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import alert_bot  # noqa: E402
import band_bridge  # noqa: E402
import band_vision  # noqa: E402
from test_alert_bot import TOKEN, FakeTelegram, wait_for  # noqa: E402


class FakeBand:
    """The band's telemetry server: one client at a time, sends the lines it is told to, records anything it is sent."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.conn = None
        self.received = b""
        self.accepted = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            if self.conn:
                self.conn.close()
            self.conn = conn
            self.accepted.set()
            conn.settimeout(0.2)
            try:
                while True:
                    try:
                        data = conn.recv(1024)
                    except socket.timeout:
                        continue
                    if not data:
                        break
                    self.received += data
            except OSError:
                pass

    def send(self, text):
        self.conn.sendall(text.encode())

    def lidar(self, n=1, cm=250):
        for _ in range(n):
            self.send(f"LIDAR,{cm},400,31.5,1\nFLASH,0\nMOTOR,0\n")

    def drop(self):
        self.conn.close()
        self.accepted.clear()

    def close(self):
        self.sock.close()
        if self.conn:
            self.conn.close()


class EventSink:
    """Records every POST /event body and the device key sent with it."""

    def __init__(self, status=200):
        self.events, self.keys, self.status = [], [], status
        sink = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                sink.events.append(json.loads(body))
                sink.keys.append(self.headers.get("X-Device-Key"))
                self.send_response(sink.status)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/event"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def types(self):
        return [e["type"] for e in self.events]


class Running:
    """A bridge running against a fake band, stopped when the test ends."""

    def __init__(self, test, url, key="k3y", heartbeat=0.3, silence=1.0, wait=0.2):
        test.band = FakeBand()
        self.stop = threading.Event()
        self.sender = band_bridge.Sender(url, key)
        self.sender.start()
        self.bridge = band_bridge.Bridge(self.sender, heartbeat_sec=heartbeat, silence_sec=silence)
        self.thread = threading.Thread(target=self.bridge.run, args=("127.0.0.1", test.band.port, self.stop, wait), daemon=True)
        self.thread.start()
        test.addCleanup(self.close, test.band)

    def close(self, band):
        self.stop.set()
        self.thread.join(timeout=5)
        band.close()


class BandBridgeTest(unittest.TestCase):
    def setUp(self):
        self.sink = EventSink()
        self.addCleanup(self.sink.server.shutdown)

    def test_a_heartbeat_goes_to_the_bot_while_the_band_sends_readings_and_not_faster_than_asked(self):
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar(50)   # 50 readings in a burst: one heartbeat, not fifty
        self.assertTrue(wait_for(lambda: self.sink.types() == ["heartbeat"]))
        time.sleep(0.5)
        self.band.lidar(5)
        self.assertTrue(wait_for(lambda: self.sink.types() == ["heartbeat", "heartbeat"]))
        self.assertEqual(set(self.sink.keys), {"k3y"})   # the device key travels with every event
        self.assertEqual(self.sink.events[0], {"type": "heartbeat"})   # no position and no battery: the band has neither

    def test_the_bands_own_obstacle_warning_becomes_a_hazard_with_its_distance(self):
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.send("LIDAR,90,400,31.5,1\nFLASH,0\nMOTOR,1\nLOCAL,OBSTACLE,90\n")
        self.assertTrue(wait_for(lambda: {"type": "hazard", "hazard": "obstacle_close", "distance_cm": 90} in self.sink.events))

    def test_lines_that_are_not_valid_telemetry_are_ignored(self):
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.send("garbage\nLOCAL,OBSTACLE,abc\nLOCAL,OBSTACLE,-5\nLOCAL,OBSTACLE\nLIDAR,1\nFLASH,1\nMOTOR,1\n")
        time.sleep(0.6)
        self.assertEqual(self.sink.events, [])
        self.band.lidar()   # and it still works afterwards
        self.assertTrue(wait_for(lambda: self.sink.types() == ["heartbeat"]))

    def test_a_line_split_across_packets_is_still_read(self):
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.send("LOCAL,OBST")
        time.sleep(0.2)
        self.band.send("ACLE,120\n")
        self.assertTrue(wait_for(lambda: [e.get("distance_cm") for e in self.sink.events] == [120]))

    def test_it_never_sends_the_band_anything(self):
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar(5)
        self.band.send("LOCAL,OBSTACLE,80\n")
        self.assertTrue(wait_for(lambda: len(self.sink.events) >= 2))
        time.sleep(0.4)
        self.assertEqual(self.band.received, b"", "the bridge must only read: obstacle warnings never depend on it")

    def test_heartbeats_stop_when_the_band_goes_quiet_and_resume_when_it_comes_back(self):
        Running(self, self.sink.url, silence=0.8)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar()
        self.assertTrue(wait_for(lambda: len(self.sink.events) == 1))
        time.sleep(1.8)   # the band stays connected but says nothing: the link counts as lost
        count = len(self.sink.events)
        time.sleep(0.8)
        self.assertEqual(len(self.sink.events), count, "no heartbeat may be sent while nothing arrives from the band")
        self.band.drop()
        self.assertTrue(self.band.accepted.wait(5), "the bridge should reconnect by itself")
        self.band.lidar()
        self.assertTrue(wait_for(lambda: len(self.sink.events) == count + 1))

    def test_a_band_that_closes_the_connection_is_reconnected_to(self):
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar()
        self.assertTrue(wait_for(lambda: len(self.sink.events) == 1))
        self.band.drop()
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar()
        self.assertTrue(wait_for(lambda: len(self.sink.events) == 2))   # a fresh heartbeat on the new link

    def test_a_dead_bot_does_not_hold_up_reading_the_band(self):
        running = Running(self, "http://127.0.0.1:9/event")   # nothing listens there
        self.assertTrue(self.band.accepted.wait(5))
        start = time.time()
        for _ in range(30):
            self.band.lidar()
            self.band.send("LOCAL,OBSTACLE,90\n")
        time.sleep(0.5)
        self.assertLess(time.time() - start, 4)
        self.assertTrue(running.thread.is_alive())   # still reading: nothing blocked or crashed

    def test_the_firmware_the_team_already_flashed_has_no_local_line_so_two_close_readings_make_the_hazard(self):
        running = Running(self, self.sink.url)
        running.bridge.gap_sec = 0.4
        self.assertTrue(self.band.accepted.wait(5))
        hazards = lambda: [e for e in self.sink.events if e["type"] == "hazard"]
        self.band.send("LIDAR,300,400,31.5,1\nLIDAR,80,400,31.5,1\nLIDAR,300,400,31.5,1\n")   # one close reading, then clear: nothing
        self.band.send("LIDAR,60,50,31.5,0\nLIDAR,60,50,31.5,0\nLIDAR,300,400,31.5,1\n")      # close but invalid (weak signal): nothing
        time.sleep(0.5)
        self.assertEqual(hazards(), [])
        self.band.send("LIDAR,110,400,31.5,1\nLIDAR,100,400,31.5,1\n")                         # two valid close readings in a row
        self.assertTrue(wait_for(lambda: len(hazards()) == 1))
        self.assertEqual(hazards()[0], {"type": "hazard", "hazard": "obstacle_close", "distance_cm": 100})
        self.band.send("LIDAR,90,400,31.5,1\n" * 20)                                            # still close: the same obstacle, not twice
        time.sleep(0.8)
        self.assertEqual(len(hazards()), 1)
        self.band.send("LIDAR,300,400,31.5,1\nLIDAR,95,400,31.5,1\nLIDAR,95,400,31.5,1\n")     # the way cleared, then a new obstacle
        self.assertTrue(wait_for(lambda: len(hazards()) == 2))
        self.assertEqual(self.band.received, b"")

    def test_firmware_with_the_local_line_is_not_reported_twice_for_one_obstacle(self):
        running = Running(self, self.sink.url)
        running.bridge.gap_sec = 0.4
        self.assertTrue(self.band.accepted.wait(5))
        hazards = lambda: [e for e in self.sink.events if e["type"] == "hazard"]
        self.band.send("LIDAR,90,400,31.5,1\nLIDAR,88,400,31.5,1\nMOTOR,1\nLOCAL,OBSTACLE,88\n")   # the first obstacle: readings and the band's own line
        self.assertTrue(wait_for(lambda: len(hazards()) >= 1))
        time.sleep(0.6)
        self.assertEqual(len(hazards()), 1)
        self.band.send("LIDAR,300,400,31.5,1\n")
        time.sleep(0.5)   # past the gap
        self.band.send("LIDAR,85,400,31.5,1\nLIDAR,85,400,31.5,1\nLOCAL,OBSTACLE,85\n")   # a later obstacle: only the band's line counts now
        self.assertTrue(wait_for(lambda: len(hazards()) == 2))
        time.sleep(0.6)
        self.assertEqual(len(hazards()), 2)

    def test_the_discovery_reply_is_read_and_a_band_is_found_on_the_network(self):
        self.assertEqual(band_bridge.parse_here("BADGEBETA_HERE 34:85:18:AA:BB:CC 192.168.43.20:9999"), "192.168.43.20")
        for bad in ("", "BADGEBETA_HERE", "HELLO 1 192.168.1.2:9999", "BADGEBETA_HERE mac 300.1.1.1:9999", "BADGEBETA_HERE mac notanip:9999"):
            self.assertIsNone(band_bridge.parse_here(bad))
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)   # a fake band answering discovery
        udp.bind(("127.0.0.1", 0))
        udp.settimeout(3)
        seen = []

        def answer():
            data, addr = udp.recvfrom(256)
            seen.append(data)
            udp.sendto(b"BADGEBETA_HERE 34:85:18:AA:BB:CC 192.168.43.20:9999", addr)

        threading.Thread(target=answer, daemon=True).start()
        self.addCleanup(udp.close)
        self.assertEqual(band_bridge.discover(timeout=3, broadcast="127.0.0.1", port=udp.getsockname()[1]), "192.168.43.20")
        self.assertEqual(seen, [b"BADGEBETA_DISCOVER"])
        self.assertIsNone(band_bridge.discover(timeout=0.6, broadcast="127.0.0.1", port=9))   # nobody answers


JPEG = b"\xff\xd8" + b"fake picture bytes" + b"\xff\xd9"


class FakeCamera:
    """The band's camera server: wants the start word, then sends [4-byte length][JPEG] pictures back to back."""

    def __init__(self, frames=None):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.frames = frames or [JPEG]
        self.started = []
        self.connections = 0
        self.stop = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.connections += 1
            conn.settimeout(3)
            try:
                self.started.append(conn.recv(64))
                i = 0
                while not self.stop.is_set():
                    frame = self.frames[i % len(self.frames)]
                    conn.sendall(len(frame).to_bytes(4, "big") + frame)
                    i += 1
                    time.sleep(0.05)
            except OSError:
                pass
            finally:
                conn.close()

    def close(self):
        self.stop.set()
        self.sock.close()


class FakeModel:
    """A stand-in for llama-server: answers each picture with the next queued answer and records what it was asked."""

    def __init__(self, answers):
        self.answers, self.requests = list(answers), []
        model = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                model.requests.append((self.path, body))
                answer = model.answers.pop(0) if len(model.answers) > 1 else model.answers[0]
                data = json.dumps({"choices": [{"message": {"content": answer}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


class BandVisionTest(unittest.TestCase):
    """The optional camera AI (alerts/band_vision.py): off by default, a guess, and never trusted from one answer."""

    def setUp(self):
        self.sink = EventSink()
        self.stop = threading.Event()
        self.addCleanup(self.sink.server.shutdown)
        self.addCleanup(self.stop.set)
        self.sender = band_bridge.Sender(self.sink.url, "k3y")
        self.sender.start()

    def start(self, answers, frames=None, interval=0.15, cooldown=0.6, need=2):
        self.camera = FakeCamera(frames)
        self.addCleanup(self.camera.close)
        self.model = FakeModel(answers)
        self.addCleanup(self.model.server.shutdown)
        self.grabber = band_vision.FrameGrabber("127.0.0.1", self.stop, port=self.camera.port, wait_sec=0.2)
        self.grabber.start()
        self.vision = band_vision.Vision(self.grabber, self.sender, self.model.url, self.stop, interval=interval, need=need, cooldown=cooldown)
        self.vision.start()

    def hazards(self):
        return [e["hazard"] for e in self.sink.events if e["type"] == "hazard"]

    def test_answers_are_read_as_what_the_model_sees_and_a_repeated_list_is_not_a_sighting(self):
        for text, expected in (("vehicle", {"vehicle"}), ("Vehicle, stairs.", {"vehicle", "stairs"}), ("none", set()), ("None.", set()),
                               ("There is a car and a staircase ahead.", {"vehicle", "stairs"}), ("crowded", {"crowd"}),
                               ("no", set()), ("", set()), ("a busy street", set()),
                               ("vehicle, stairs, crowd", set())):   # the model just repeated the question
            self.assertEqual(band_vision.parse_answer(text), expected, text)

    def test_the_camera_is_asked_with_the_start_word_and_only_whole_valid_pictures_are_kept(self):
        self.start(["none"], frames=[b"\x00\x01 not a jpeg", JPEG])
        self.assertTrue(wait_for(lambda: self.grabber.latest() == JPEG))
        self.assertEqual(self.camera.started[0], b"BADGEBETA_START")   # the only thing the bridge ever sends the camera
        self.stop.set()

    def test_one_sighting_is_not_enough_two_in_a_row_tell_the_bot_once_and_it_comes_back_after_the_cooldown(self):
        self.start(["stairs", "none", "vehicle", "vehicle"])   # stairs once (ignored), then a vehicle twice, then it stays
        self.assertTrue(wait_for(lambda: self.hazards() == ["vehicle_ahead"]))
        self.assertEqual(self.sink.events[-1], {"type": "hazard", "hazard": "vehicle_ahead"})   # no position, no distance: an AI guess
        time.sleep(0.4)
        self.assertEqual(self.hazards(), ["vehicle_ahead"], "the same sighting must not be sent again inside the cooldown")
        self.assertNotIn("stairs_ahead", self.hazards())
        self.assertTrue(wait_for(lambda: self.hazards() == ["vehicle_ahead", "vehicle_ahead"]), "a vehicle that stays is told again after the cooldown")

    def test_the_picture_and_the_question_reach_the_model_the_way_llama_server_expects(self):
        self.start(["none"])
        self.assertTrue(wait_for(lambda: self.model.requests))
        path, body = self.model.requests[0]
        self.assertEqual(path, "/v1/chat/completions")
        parts = body["messages"][0]["content"]
        self.assertIn("vehicle, stairs, crowd", parts[0]["text"])
        import base64
        self.assertEqual(parts[1]["image_url"]["url"], "data:image/jpeg;base64," + base64.b64encode(JPEG).decode())
        self.assertEqual(body["temperature"], 0)

    def test_a_model_that_is_not_running_does_not_stop_anything_and_is_picked_up_when_it_starts(self):
        self.start(["vehicle"])
        self.model.server.shutdown()
        self.model.server.server_close()
        time.sleep(0.8)
        self.assertEqual(self.sink.events, [])
        self.assertTrue(self.vision.is_alive() and self.grabber.is_alive())   # nothing crashed
        # a new model server on the same port brings it back
        port = int(self.model.url.rsplit(":", 1)[1])
        revived = FakeModel(["vehicle"])
        revived.server.shutdown()
        revived.server.server_close()
        revived.server = ThreadingHTTPServer(("127.0.0.1", port), revived.server.RequestHandlerClass)
        threading.Thread(target=revived.server.serve_forever, daemon=True).start()
        self.addCleanup(revived.server.shutdown)
        self.assertTrue(wait_for(lambda: self.hazards() == ["vehicle_ahead"]))

    def test_a_dropped_camera_is_reconnected_and_stale_pictures_are_not_used(self):
        self.start(["none"])
        self.assertTrue(wait_for(lambda: self.grabber.latest() is not None))
        self.grabber.frame_at -= 60   # an old picture
        self.assertTrue(wait_for(lambda: self.grabber.latest() is not None))   # a fresh one replaces it
        self.grabber.frame_at = time.time() - 60
        self.assertIsNone(self.grabber.latest())   # nothing newer than 10 s: nothing is analysed

    def test_the_bridge_does_not_touch_the_camera_unless_asked(self):
        camera = FakeCamera()
        self.addCleanup(camera.close)
        Running(self, self.sink.url)
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar(5)
        time.sleep(0.5)
        self.assertEqual(camera.connections, 0)
        import io
        import contextlib
        text = io.StringIO()
        with contextlib.redirect_stdout(text), self.assertRaises(SystemExit):
            band_bridge.main(["--help"])
        self.assertIn("--ai ", text.getvalue())
        self.assertIn("off by default", text.getvalue())


class BandBridgeWithTheRealBotTest(unittest.TestCase):
    """The band's readings through the bridge into the real alert bot, then to a caregiver on a fake Telegram."""

    def test_the_bot_sees_the_band_online_and_a_caregiver_hears_the_obstacle_warning(self):
        tg = FakeTelegram()
        tmp = tempfile.TemporaryDirectory()
        app = Path(tmp.name) / "app"
        app.mkdir()
        (app / "index.html").write_text("<html></html>", encoding="utf-8")
        cfg = dict(alert_bot.DEFAULTS, bot_token=TOKEN, pair_code="4821", device_key="k3y", listen_port=0,
                   telegram_api=tg.url, poll_timeout_sec=1, offline_after_sec=30, auth_mode="always", app_dir=str(app),
                   guardians_file=str(Path(tmp.name) / "g.json"), settings_file=str(Path(tmp.name) / "s.json"),
                   routes_file=str(Path(tmp.name) / "r.json"), data_file=str(Path(tmp.name) / "c.json"),
                   voice_dir=str(Path(tmp.name) / "v"), route_learning=False)
        bot, server = alert_bot.start(cfg)

        def cleanup():
            bot.stop_event.set()
            server.shutdown()
            tg.server.shutdown()
            tmp.cleanup()

        self.addCleanup(cleanup)
        tg.text(1, "/start 4821", "Ana")
        self.assertTrue(wait_for(lambda: "1" in bot.caregivers))
        Running(self, f"http://127.0.0.1:{server.server_port}/event")
        self.assertTrue(self.band.accepted.wait(5))
        self.band.lidar(3)
        self.assertTrue(wait_for(lambda: bot.status_json()["last_seen"]), "the bot never heard the band")
        self.assertIsNone(bot.status_json()["fix"])   # no position invented: the band has no GPS
        self.band.send("LOCAL,OBSTACLE,90\n")
        self.assertTrue(wait_for(lambda: any("about 90 cm ahead" in t for t in tg.texts(1))))
        self.assertFalse(any(t.startswith("[TEST]") for t in tg.texts(1)), "a real band's warning must not be labelled a test")


if __name__ == "__main__":
    unittest.main(verbosity=1)
