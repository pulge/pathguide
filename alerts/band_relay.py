#!/usr/bin/env python3
"""
PathGuide band relay: turns a "noise" event from the wearer's phone into a vibration and an English
voice alert on the band, at the same time, over the local network only (no internet, no bot, no cloud).

    wearer's phone  --POST /noise-->  this program (on the PC)  --MOTOR on TCP 10001, voice on TCP 10000-->  band

The phone's listening app decides "crowded place" or "sudden loud sound" and sends one of two kinds:

    crowd   three short pulses and the clip "Crowded area."
    spike   one longer pulse and the clip "Loud noise."

Both go out together: the vibration thread and the voice thread start at the same moment, and the
answer to the phone says how many milliseconds each took (docs/TESTING.md needs numbers, not claims).

Safety rules built in (the obstacle warning always wins, see AGENTS.md rule 1):
    - If the band said it warned about an obstacle in the last few seconds (LOCAL,OBSTACLE, or two
      close LIDAR readings in a row), the noise alert is dropped, so it never hides or shortens it.
    - Each kind has a cooldown, so a long noisy walk does not buzz the wearer all the time.
    - The only thing sent on the telemetry port is MOTOR,<ms>; the only thing sent on the audio port
      is the handshake and short clips (docs/PROTOCOL.md sections 3 and 4).

The band serves ONE client on each of those ports. This program and the Windows app (or the band
bridge, which uses the telemetry port) cannot be connected to the same band at the same time.
This is a prototype for the wearer's own network: it has no sign-in yet (decision: security later).

Usage (from the repository folder):
    python tools/pathguide.py relay            # then, on another window or the phone: python alerts/fake_phone.py crowd
    python tools/pathguide.py relay --make-clips   # make the English voice clips once (Windows voice, no internet)

Directly:
    python alerts/band_relay.py [--ip <band ip>] [--listen-port 8790]

Python standard library only. Written from docs/PROTOCOL.md and the firmware source; tested against a
fake band, never run on a real band.
"""

import argparse
import array
import json
import math
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import band_bridge

AUDIO_PORT = 10000
TELEMETRY_PORT = 10001
RELAY_PORT = 8790
AUDIO_HELLO = b"BADGE_AUDIO_V1\n"
AUDIO_RATE = 12000                 # 16-bit mono, what the band plays (docs/PROTOCOL.md section 3)
MAX_PCM = 2 * 1024 * 1024
CLIPS_DIR = Path(__file__).resolve().parent / "voice_band"
TEXT = {"crowd": "Crowded area.", "spike": "Loud noise."}
PATTERNS = {"crowd": [200, 200, 200], "spike": [400]}   # MOTOR,<ms> pulses; the firmware accepts 50 to 2000
PULSE_GAP_MS = 200
COOLDOWN_SEC = {"crowd": 30.0, "spike": 5.0}
OBSTACLE_HOLD_SEC = 3.0
CLOSE_CM = band_bridge.CLOSE_CM
CLOSE_READINGS = band_bridge.CLOSE_READINGS
SPEAK = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
         "if ($env:PG_VOICE) { try { $s.SelectVoice($env:PG_VOICE) } catch {} }; $s.Rate = 0; "
         "$s.SetOutputToWaveFile($env:PG_OUT); $s.Speak($env:PG_TEXT); $s.Dispose()")


def log(text):
    print(f"[relay] [{time.strftime('%H:%M:%S')}] {text}", flush=True)


# ---- the voice clips -------------------------------------------------------------------------------

def load_clip(path):
    """A 16-bit WAV file as 12 kHz mono 16-bit little-endian PCM, the band's format. Raises ValueError if it is not 16-bit PCM."""
    with wave.open(str(path), "rb") as w:
        channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(frames)
    if width != 2 or channels not in (1, 2) or rate <= 0:
        raise ValueError(f"{path}: needs 16-bit PCM, mono or stereo")
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % (2 * channels)])
    if sys.byteorder == "big":
        samples.byteswap()
    if channels == 2:
        samples = array.array("h", [(samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)])
    n = len(samples)
    out_n = int(n * AUDIO_RATE / rate)
    out = array.array("h")
    for i in range(out_n):
        pos = i * rate / AUDIO_RATE
        i0 = int(pos)
        i1 = min(i0 + 1, n - 1)
        frac = pos - i0
        out.append(int(samples[i0] + (samples[i1] - samples[i0]) * frac))
    if sys.byteorder == "big":
        out.byteswap()
    pcm = out.tobytes()
    return pcm[:MAX_PCM - (MAX_PCM % 2)]


def tone_clip():
    """A short two-tone chime, used when the English voice clips have not been made yet."""
    out = array.array("h")
    for freq, seconds in ((880, 0.18), (660, 0.22)):
        for i in range(int(AUDIO_RATE * seconds)):
            fade = min(1.0, i / 120, (int(AUDIO_RATE * seconds) - i) / 120)
            out.append(int(12000 * fade * math.sin(2 * math.pi * freq * i / AUDIO_RATE)))
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def load_clips(clips_dir):
    """{kind: (pcm, where it came from)} for every kind: the English clip if it exists, otherwise the chime."""
    clips = {}
    for kind in TEXT:
        path = Path(clips_dir) / f"{kind}.wav"
        try:
            clips[kind] = (load_clip(path), str(path))
        except (OSError, ValueError, EOFError, wave.Error):
            clips[kind] = (tone_clip(), "chime (no English clip yet: run python tools/pathguide.py relay --make-clips)")
    return clips


def make_clips(clips_dir, voice="Microsoft Zira Desktop"):
    """Make the English clips with the Windows voice (no internet). Returns the number made."""
    Path(clips_dir).mkdir(parents=True, exist_ok=True)
    made = 0
    for kind, text in TEXT.items():
        out = Path(clips_dir) / f"{kind}.wav"
        env = dict(os.environ, PG_VOICE=voice, PG_OUT=str(out), PG_TEXT=text)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SPEAK], capture_output=True, text=True, env=env)
        if r.returncode != 0 or not out.exists():
            log(f"could not make the '{kind}' clip: {(r.stderr or r.stdout).strip()[:200]}")
            continue
        load_clip(out)   # checks that it can be played
        made += 1
    return made


# ---- the link to the band ----------------------------------------------------------------------------

class BandLink:
    """Holds the band's telemetry (read, and MOTOR out) and audio (clips out) connections, and reconnects when either drops."""

    def __init__(self, host, telemetry_port, audio_port, stop, retry_sec=2.0, silence_sec=5.0):
        self.host, self.telemetry_port, self.audio_port = host, telemetry_port, audio_port
        self.stop, self.retry_sec, self.silence_sec = stop, retry_sec, silence_sec
        self.tel = self.aud = None
        self.tel_lock, self.aud_lock = threading.Lock(), threading.Lock()
        self.last_obstacle = 0.0
        self.close_run = 0

    def start(self):
        threading.Thread(target=self._telemetry, daemon=True).start()
        threading.Thread(target=self._audio, daemon=True).start()

    def obstacle_active(self, hold_sec):
        return time.time() - self.last_obstacle < hold_sec

    def _handle(self, line):
        what = band_bridge.parse_line(line)
        if not what:
            return
        kind, value = what
        if kind == "obstacle":
            self.last_obstacle = time.time()
        elif kind == "lidar":
            cm, valid = value
            self.close_run = self.close_run + 1 if (valid and cm is not None and cm <= CLOSE_CM) else 0
            if self.close_run >= CLOSE_READINGS:
                self.last_obstacle = time.time()

    def _telemetry(self):
        while not self.stop.is_set():
            try:
                sock = socket.create_connection((self.host, self.telemetry_port), timeout=5)
            except OSError:
                self.stop.wait(self.retry_sec)
                continue
            log(f"telemetry connected ({self.host}:{self.telemetry_port}).")
            sock.settimeout(1.0)
            with self.tel_lock:
                self.tel = sock
            buf, quiet_since = b"", time.time()
            try:
                while not self.stop.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        if time.time() - quiet_since > self.silence_sec:
                            log("nothing from the band's telemetry: treating the link as lost")
                            break
                        continue
                    if not chunk:
                        break
                    quiet_since = time.time()
                    buf = (buf + chunk)[-65536:]
                    *lines, buf = buf.split(b"\n")
                    for raw in lines:
                        self._handle(raw.decode("ascii", "replace"))
            except OSError:
                pass
            finally:
                with self.tel_lock:
                    self.tel = None
                sock.close()
            if not self.stop.is_set():
                log("lost the band's telemetry. Reconnecting.")
                self.stop.wait(self.retry_sec)

    def _audio(self):
        while not self.stop.is_set():
            try:
                sock = socket.create_connection((self.host, self.audio_port), timeout=5)
                sock.sendall(AUDIO_HELLO)
            except OSError:
                self.stop.wait(self.retry_sec)
                continue
            log(f"audio connected ({self.host}:{self.audio_port}).")
            sock.settimeout(1.0)
            with self.aud_lock:
                self.aud = sock
            try:
                while not self.stop.is_set():
                    try:
                        if not sock.recv(1024):   # the band sends nothing here; an empty read means it closed
                            break
                    except socket.timeout:
                        continue
            except OSError:
                pass
            finally:
                with self.aud_lock:
                    self.aud = None
                sock.close()
            if not self.stop.is_set():
                log("lost the band's audio. Reconnecting.")
                self.stop.wait(self.retry_sec)

    @property
    def connected(self):
        return self.tel is not None

    @property
    def has_audio(self):
        return self.aud is not None

    def send_motor(self, ms):
        with self.tel_lock:
            if not self.tel:
                return False
            try:
                self.tel.sendall(f"MOTOR,{int(ms)}\n".encode("ascii"))
                return True
            except OSError:
                self.tel = None
                return False

    def send_motor_pattern(self, on_ms, off_ms, count):
        """Send firmware R-16/R-09 multi-pulse pattern command (requires updated firmware)."""
        with self.tel_lock:
            if not self.tel:
                return False
            try:
                self.tel.sendall(f"MOTOR,{int(on_ms)},{int(off_ms)},{int(count)}\n".encode("ascii"))
                return True
            except OSError:
                self.tel = None
                return False

    def send_clip(self, pcm):
        with self.aud_lock:
            if not self.aud:
                return False
            try:
                self.aud.sendall(struct.pack(">I", len(pcm)) + pcm)
                return True
            except OSError:
                self.aud = None
                return False


# ---- the decision ------------------------------------------------------------------------------------

class Relay:
    def __init__(self, link, clips, cooldown_sec=None, hold_sec=OBSTACLE_HOLD_SEC, gap_ms=PULSE_GAP_MS):
        self.link, self.clips, self.hold_sec, self.gap_ms = link, clips, hold_sec, gap_ms
        self.cooldown_sec = dict(COOLDOWN_SEC, **(cooldown_sec or {}))
        self.last = {}
        self.lock = threading.Lock()

    def trigger(self, kind):
        """Vibration and voice together. Returns a dict that says whether it was sent and how long each part took."""
        if kind not in PATTERNS:
            raise ValueError(f"unknown kind {kind!r}; use one of {', '.join(PATTERNS)}")
        t0 = time.perf_counter()
        if not self.link.connected:
            return {"sent": False, "reason": "band not connected"}
        if self.link.obstacle_active(self.hold_sec):
            log(f"{kind} alert dropped: the band warned about an obstacle a moment ago (the obstacle warning comes first)")
            return {"sent": False, "reason": "obstacle"}
        with self.lock:
            wait = self.cooldown_sec[kind] - (time.time() - self.last.get(kind, 0.0))
            if wait > 0:
                return {"sent": False, "reason": "cooldown", "wait_sec": round(wait, 1)}
            self.last[kind] = time.time()
        result = {"sent": True, "kind": kind, "motor_ms": None, "voice_ms": None, "voice": False}
        first_motor, voice_done = threading.Event(), threading.Event()

        def vibrate():
            pulses = PATTERNS[kind]
            for i, ms in enumerate(pulses):
                if i > 0 and self.link.obstacle_active(self.hold_sec):
                    log(f"{kind} remaining vibration cancelled: local obstacle warning active")
                    return
                ok = self.link.send_motor(ms)
                if i == 0:
                    result["motor_ms"] = round((time.perf_counter() - t0) * 1000, 1) if ok else None
                    first_motor.set()
                if not ok:
                    return
                if i < len(pulses) - 1:
                    time.sleep((ms + self.gap_ms) / 1000)

        def speak():
            ok = self.link.send_clip(self.clips[kind][0])
            result["voice"] = ok
            result["voice_ms"] = round((time.perf_counter() - t0) * 1000, 1) if ok else None
            voice_done.set()

        threading.Thread(target=vibrate, daemon=True).start()
        threading.Thread(target=speak, daemon=True).start()
        first_motor.wait(2.0)
        voice_done.wait(2.0)
        log(f"{kind}: vibration after {result['motor_ms']} ms, voice after {result['voice_ms']} ms"
            + ("" if result["voice"] else " (no voice: the band's audio is not connected)"))
        return result


def make_server(relay, host, port):
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                self._reply(200, {"band": relay.link.connected, "audio": relay.link.has_audio})
            else:
                self._reply(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/noise":
                return self._reply(404, {"error": "not found"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 4096:
                    raise ValueError("body missing or too large")
                body = json.loads(self.rfile.read(size))
                kind = body["kind"]
                if not isinstance(kind, str):
                    raise ValueError("kind must be text")
                result = relay.trigger(kind)
            except (ValueError, KeyError, TypeError) as e:
                return self._reply(400, {"error": str(e)})
            self._reply(200, result)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ip", default="", help="the band's IP address; found automatically on the local network if left out")
    p.add_argument("--port-telemetry", type=int, default=TELEMETRY_PORT)
    p.add_argument("--port-audio", type=int, default=AUDIO_PORT)
    p.add_argument("--listen-host", default="0.0.0.0", help="where the phone can reach this program (default: every address on this PC's network)")
    p.add_argument("--listen-port", type=int, default=RELAY_PORT)
    p.add_argument("--clips-dir", default=str(CLIPS_DIR))
    p.add_argument("--make-clips", action="store_true", help="make the English voice clips with the Windows voice and exit")
    args = p.parse_args(argv)

    if args.make_clips:
        n = make_clips(args.clips_dir)
        log(f"made {n} of {len(TEXT)} clips in {args.clips_dir}")
        return 0 if n == len(TEXT) else 1

    stop = threading.Event()
    host = args.ip.strip()
    log("Band relay: phone noise -> vibration and voice on the band, local network only. Ctrl+C to stop.")
    try:
        while not host:
            log("looking for the band on the local network (the band, this PC and the phone must be on the same Wi-Fi)...")
            host = band_bridge.discover() or ""
            if not host:
                log("no answer from a band. Give its address: python tools/pathguide.py relay --ip <band ip>")
                time.sleep(2)
        clips = load_clips(args.clips_dir)
        for kind, (pcm, where) in clips.items():
            log(f"voice for '{kind}': {where} ({len(pcm) / 2 / AUDIO_RATE:.1f} s)")
        link = BandLink(host, args.port_telemetry, args.port_audio, stop)
        link.start()
        relay = Relay(link, clips)
        server = make_server(relay, args.listen_host, args.listen_port)
        log(f"listening for the phone on port {args.listen_port}: POST /noise with {{\"kind\": \"crowd\"}} or {{\"kind\": \"spike\"}}")
        server.serve_forever()
    except KeyboardInterrupt:
        stop.set()
        log("stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
