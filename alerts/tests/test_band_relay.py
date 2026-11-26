#!/usr/bin/env python3
"""
Tests for alerts/band_relay.py against a fake band (telemetry on one port, audio on another, as in
docs/PROTOCOL.md sections 3 and 4) and the fake phone. No internet and no hardware needed.

    python alerts/tests/test_band_relay.py

The timings these tests print are on this computer's loopback, not on a real band and Wi-Fi.
"""

import json
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import band_relay  # noqa: E402
import fake_phone  # noqa: E402


class FakeBand:
    """Telemetry server (sends LIDAR lines, records what it is sent) and audio server (records the handshake and the clips)."""

    def __init__(self, lidar=True):
        self.motor, self.clips, self.lines = [], [], []
        self.hello_ok = False
        self.telemetry = self._listen()
        self.audio = self._listen()
        self.tel_conn = None
        self.lidar = lidar
        self.stop = False
        threading.Thread(target=self._telemetry, daemon=True).start()
        threading.Thread(target=self._audio, daemon=True).start()

    @staticmethod
    def _listen():
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        return s

    @property
    def ports(self):
        return self.telemetry.getsockname()[1], self.audio.getsockname()[1]

    def _telemetry(self):
        conn, _ = self.telemetry.accept()
        self.tel_conn = conn
        conn.settimeout(0.05)
        buf = b""
        while not self.stop:
            if self.lidar:
                try:
                    conn.sendall(b"LIDAR,250,400,31.5,1\nFLASH,0\nMOTOR,0\n")
                except OSError:
                    return
            try:
                data = conn.recv(1024)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            buf += data
            *lines, buf = buf.split(b"\n")
            for line in lines:
                self.lines.append(line.decode())
                if line.startswith(b"MOTOR,"):
                    self.motor.append((time.perf_counter(), int(line[6:])))

    def _read(self, conn, n):
        data = b""
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                raise OSError("closed")
            data += chunk
        return data

    def _audio(self):
        conn, _ = self.audio.accept()
        self.aud_conn = conn
        try:
            self.hello_ok = self._read(conn, len(band_relay.AUDIO_HELLO)) == band_relay.AUDIO_HELLO
            while True:
                length = struct.unpack(">I", self._read(conn, 4))[0]
                self.clips.append((time.perf_counter(), length, self._read(conn, length)))
        except OSError:
            return

    def say(self, text):
        self.tel_conn.sendall(text.encode())

    def close(self):
        self.stop = True
        for s in (self.telemetry, self.audio, self.tel_conn, getattr(self, "aud_conn", None)):
            try:
                if s:
                    s.close()
            except Exception:
                pass


def wait_for(test, cond, seconds=3.0, what="the condition"):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    test.fail(f"timed out waiting for {what}")


class Running:
    """A relay connected to a fake band, with its HTTP server on a free port."""

    def __init__(self, test, band, cooldown=None, hold=0.5, clips=None, connect=True):
        self.stop = threading.Event()
        tel, aud = band.ports
        self.link = band_relay.BandLink("127.0.0.1", tel, aud, self.stop, retry_sec=0.1, silence_sec=2.0)
        self.link.start()
        self.relay = band_relay.Relay(self.link, clips or band_relay.load_clips(tempfile.mkdtemp()),
                                      cooldown_sec=cooldown or {"crowd": 0.0, "spike": 0.0}, hold_sec=hold, gap_ms=20)
        self.server = band_relay.make_server(self.relay, "127.0.0.1", 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        if connect:
            wait_for(test, lambda: self.link.connected and self.link.has_audio, what="the relay to connect to the band")

    def close(self):
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()


class BandRelayTest(unittest.TestCase):
    def setUp(self):
        self.band = FakeBand()
        self.run_ = None

    def tearDown(self):
        if self.run_:
            self.run_.close()
        self.band.close()

    def start(self, **kw):
        self.run_ = Running(self, self.band, **kw)
        return self.run_

    def test_a_crowd_event_makes_three_pulses_and_a_clip_at_the_same_time_within_a_second(self):
        r = self.start()
        t0 = time.perf_counter()
        status, body = fake_phone.send("crowd", r.url)
        self.assertEqual(status, 200)
        self.assertTrue(body["sent"] and body["voice"], body)
        wait_for(self, lambda: len(self.band.motor) == 3 and len(self.band.clips) == 1, what="three pulses and one clip")
        self.assertEqual([ms for _, ms in self.band.motor], [200, 200, 200])
        first_motor, clip_at = self.band.motor[0][0], self.band.clips[0][0]
        print(f"\n  crowd on loopback: vibration {(first_motor - t0) * 1000:.1f} ms, voice {(clip_at - t0) * 1000:.1f} ms, "
              f"apart {abs(clip_at - first_motor) * 1000:.1f} ms; relay says {body['motor_ms']} and {body['voice_ms']} ms")
        self.assertLess(first_motor - t0, 1.0)
        self.assertLess(clip_at - t0, 1.0)
        self.assertLess(abs(clip_at - first_motor), 0.1)   # together, not one after the other
        self.assertTrue(self.band.hello_ok)

    def test_a_spike_event_makes_one_longer_pulse_and_a_clip(self):
        r = self.start()
        status, body = fake_phone.send("spike", r.url)
        self.assertTrue(body["sent"], body)
        wait_for(self, lambda: self.band.motor and self.band.clips, what="a pulse and a clip")
        time.sleep(0.2)
        self.assertEqual([ms for _, ms in self.band.motor], [400])

    def test_the_clip_is_in_the_bands_format(self):
        r = self.start()
        fake_phone.send("spike", r.url)
        wait_for(self, lambda: self.band.clips, what="a clip")
        _, length, pcm = self.band.clips[0]
        self.assertTrue(0 < length <= band_relay.MAX_PCM and length % 2 == 0 and len(pcm) == length)

    def test_a_second_event_of_the_same_kind_inside_the_cooldown_is_not_sent_but_the_other_kind_is(self):
        r = self.start(cooldown={"crowd": 30.0, "spike": 30.0})
        self.assertTrue(fake_phone.send("crowd", r.url)[1]["sent"])
        status, body = fake_phone.send("crowd", r.url)
        self.assertEqual((status, body["sent"], body["reason"]), (200, False, "cooldown"))
        self.assertTrue(fake_phone.send("spike", r.url)[1]["sent"])
        time.sleep(0.3)
        self.assertEqual(len(self.band.clips), 2)

    def test_the_obstacle_warning_comes_first(self):
        r = self.start(hold=0.4)
        self.band.say("LOCAL,OBSTACLE,80\n")
        wait_for(self, lambda: r.link.obstacle_active(0.4), what="the relay to notice the obstacle")
        status, body = fake_phone.send("crowd", r.url)
        self.assertEqual((body["sent"], body["reason"]), (False, "obstacle"))
        time.sleep(0.2)
        self.assertEqual((self.band.motor, self.band.clips), ([], []))
        time.sleep(0.5)   # the hold has passed
        self.assertTrue(fake_phone.send("crowd", r.url)[1]["sent"])

    def test_two_close_lidar_readings_count_as_an_obstacle_for_the_firmware_without_the_local_line(self):
        r = self.start(hold=0.4)
        self.band.say("LIDAR,90,400,31.5,1\nLIDAR,90,400,31.5,1\n")
        wait_for(self, lambda: r.link.obstacle_active(0.4), what="two close readings")
        self.assertEqual(fake_phone.send("spike", r.url)[1]["reason"], "obstacle")

    def test_bad_requests_are_refused_and_nothing_reaches_the_band(self):
        r = self.start()
        for body in (b"not json", json.dumps({"kind": "boom"}).encode(), json.dumps({}).encode(), json.dumps({"kind": 5}).encode()):
            req = fake_phone.urllib.request.Request(r.url + "/noise", data=body, headers={"Content-Type": "application/json"})
            with self.assertRaises(fake_phone.urllib.error.HTTPError) as ctx:
                fake_phone.urllib.request.urlopen(req, timeout=3)
            self.assertEqual(ctx.exception.code, 400)
        time.sleep(0.2)
        self.assertEqual((self.band.motor, self.band.clips), ([], []))

    def test_it_sends_the_band_nothing_but_motor_lines_and_clips(self):
        r = self.start()
        fake_phone.send("crowd", r.url)
        wait_for(self, lambda: len(self.band.motor) == 3, what="the pulses")
        self.assertTrue(self.band.lines and all(line.startswith("MOTOR,") for line in self.band.lines), self.band.lines)

    def test_a_band_that_is_not_connected_is_reported_not_a_crash(self):
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        port = dead.getsockname()[1]
        dead.close()
        stop = threading.Event()
        link = band_relay.BandLink("127.0.0.1", port, port, stop, retry_sec=0.1)
        link.start()
        relay = band_relay.Relay(link, band_relay.load_clips(tempfile.mkdtemp()))
        self.assertEqual(relay.trigger("crowd"), {"sent": False, "reason": "band not connected"})
        stop.set()

    def test_health_says_whether_the_band_and_its_audio_are_connected(self):
        r = self.start()
        with fake_phone.urllib.request.urlopen(r.url + "/health", timeout=3) as resp:
            self.assertEqual(json.loads(resp.read()), {"band": True, "audio": True})


class ClipTest(unittest.TestCase):
    def wav(self, rate, channels, seconds=0.5):
        path = Path(tempfile.mkdtemp()) / "x.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(struct.pack("<h", 1000) * int(rate * seconds) * channels)
        return path

    def test_a_22khz_file_becomes_12khz_mono_16_bit(self):
        pcm = band_relay.load_clip(self.wav(22050, 1))
        self.assertEqual(len(pcm) % 2, 0)
        self.assertAlmostEqual(len(pcm) / 2 / band_relay.AUDIO_RATE, 0.5, delta=0.01)

    def test_stereo_becomes_mono(self):
        pcm = band_relay.load_clip(self.wav(12000, 2))
        self.assertAlmostEqual(len(pcm) / 2 / band_relay.AUDIO_RATE, 0.5, delta=0.01)

    def test_a_missing_clip_falls_back_to_the_chime_and_says_so(self):
        clips = band_relay.load_clips(tempfile.mkdtemp())
        self.assertEqual(set(clips), {"crowd", "spike"})
        pcm, where = clips["crowd"]
        self.assertTrue(len(pcm) > 0 and len(pcm) % 2 == 0 and where.startswith("chime"))

    def test_a_present_clip_is_used(self):
        d = Path(tempfile.mkdtemp())
        (d / "crowd.wav").write_bytes(self.wav(12000, 1).read_bytes())
        pcm, where = band_relay.load_clips(d)["crowd"]
        self.assertTrue(where.endswith("crowd.wav"))

    def test_a_file_that_is_not_16_bit_pcm_is_refused(self):
        path = Path(tempfile.mkdtemp()) / "bad.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(1)
            w.setframerate(12000)
            w.writeframes(b"\x80" * 100)
        with self.assertRaises(ValueError):
            band_relay.load_clip(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
