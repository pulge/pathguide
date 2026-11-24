"""
Camera AI for the band bridge. OFF unless you run the bridge with --ai.

It reads pictures from the band's camera (TCP 9999, docs/PROTOCOL.md section 2), asks a local
llama.cpp server running a vision model (the one the research team's Windows app uses: SmolVLM
on http://127.0.0.1:8085) which of "vehicle, stairs, crowd" it can clearly see, and tells the bot
a hazard "vehicle_ahead", "stairs_ahead" or "crowd_ahead" when the answer says so twice in a row.

What this is, and is not:
  - It is a GUESS by a small model, and the caregiver messages say so. It has not been checked on
    real pictures. Which hazards caregivers really want is the client's open question (Q11).
  - It never speaks to the wearer and sends the band nothing except the start word the camera
    needs. The band's own obstacle warning does not depend on it (AGENTS.md rule 1).
  - The band serves ONE camera client at a time, so the Windows app's camera view and this cannot
    run together.

Python standard library only.
"""

import base64
import json
import re
import socket
import struct
import threading
import time
import urllib.error
import urllib.request

CAMERA_PORT = 9999
START = b"BADGEBETA_START"
MAX_FRAME = 2 * 1024 * 1024
FRESH_SEC = 10.0   # a picture older than this is not analysed

PROMPT = ("This photo is from a camera worn by a blind person who is walking. "
          "Which of these dangers can you clearly see ahead: vehicle, stairs, crowd? "
          "Answer with only the words that apply, separated by commas. If none apply, answer: none.")

HAZARDS = {"vehicle": "vehicle_ahead", "stairs": "stairs_ahead", "crowd": "crowd_ahead"}
SAME_AS = {"vehicles": "vehicle", "car": "vehicle", "cars": "vehicle", "truck": "vehicle", "bus": "vehicle",
           "motorcycle": "vehicle", "jeepney": "vehicle", "tricycle": "vehicle",
           "stair": "stairs", "steps": "stairs", "staircase": "stairs", "crowded": "crowd"}

START_COMMAND = ("Start the AI server first, in PowerShell from the Pathguide app's folder: "
                 ".\\Runtime\\llama.cpp-vulkan\\llama-server.exe -m .\\Models\\SmolVLM2-500M-Video-Instruct-Q8_0.gguf "
                 "--mmproj .\\Models\\mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf --port 8085")


def log(text):
    print(f"[band] [{time.strftime('%H:%M:%S')}] camera AI: {text}", flush=True)


def parse_answer(text):
    """Which of vehicle, stairs, crowd the model's answer says it sees. An empty set means none, or an answer that cannot be trusted."""
    words = re.findall(r"[a-z]+", str(text).lower())
    if not words or "none" in words or words[0] in ("no", "nothing"):
        return set()
    found = {SAME_AS.get(w, w) for w in words} & set(HAZARDS)
    if found == set(HAZARDS):
        return set()   # a small model often repeats the list from the question: that is not a sighting
    return found


def ask_model(base_url, jpeg, timeout=60):
    """One picture to a llama.cpp server (OpenAI-style chat). Returns the model's answer text."""
    image = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": PROMPT},
                                                      {"type": "image_url", "image_url": {"url": image}}]}],
            "max_tokens": 30, "temperature": 0}
    req = urllib.request.Request(base_url.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return str(json.loads(r.read())["choices"][0]["message"]["content"])


class FrameGrabber(threading.Thread):
    """Reads the band's camera stream and keeps only the newest picture."""

    def __init__(self, host, stop, port=CAMERA_PORT, wait_sec=3.0):
        super().__init__(daemon=True)
        self.host, self.port, self.stop, self.wait_sec = host, port, stop, wait_sec
        self.frame, self.frame_at = None, 0.0
        self.lock = threading.Lock()
        self.announced = False

    def latest(self, max_age=FRESH_SEC):
        with self.lock:
            return self.frame if self.frame and time.time() - self.frame_at <= max_age else None

    @staticmethod
    def recv_exact(sock, n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise OSError("the camera closed the connection")
            buf += chunk
        return buf

    def run(self):
        while not self.stop.is_set():
            try:
                sock = socket.create_connection((self.host, self.port), timeout=5)
            except OSError as e:
                if not self.announced:
                    self.announced = True
                    log(f"cannot reach the band's camera at {self.host}:{self.port} ({e}). The camera accepts one client: close the Windows app's camera view. Trying again.")
                self.stop.wait(self.wait_sec)
                continue
            self.announced = False
            try:
                sock.settimeout(5)
                sock.sendall(START)
                while not self.stop.is_set():
                    (length,) = struct.unpack(">I", self.recv_exact(sock, 4))
                    if not 0 < length <= MAX_FRAME:
                        raise OSError("not the band's camera stream (a picture of impossible size)")
                    jpeg = self.recv_exact(sock, length)
                    if jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9":   # the band's own rule: drop pictures without both markers
                        with self.lock:
                            self.frame, self.frame_at = jpeg, time.time()
            except (OSError, struct.error):
                pass
            finally:
                sock.close()
            if not self.stop.is_set():
                self.stop.wait(self.wait_sec)


class Vision(threading.Thread):
    """Every few seconds: the newest picture to the model, and a hazard to the bot when the answer says so twice in a row."""

    def __init__(self, grabber, sender, url, stop, interval=5.0, need=2, cooldown=60.0, ask=ask_model):
        super().__init__(daemon=True)
        self.grabber, self.sender, self.url, self.stop = grabber, sender, url, stop
        self.interval, self.need, self.cooldown, self.ask = interval, need, cooldown, ask
        self.streak = {label: 0 for label in HAZARDS}
        self.sent_at = {label: 0.0 for label in HAZARDS}
        self.shown = None
        self.last_problem = 0.0

    def problem(self, text):
        if time.time() - self.last_problem > 60:   # once a minute
            self.last_problem = time.time()
            log(text)

    def step(self):
        jpeg = self.grabber.latest()
        if jpeg is None:
            return
        try:
            answer = self.ask(self.url, jpeg)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            self.problem(f"cannot get an answer from the AI at {self.url} ({e}). {START_COMMAND}")
            return
        seen = parse_answer(answer)
        if seen != self.shown:   # say what it sees only when that changes, not every few seconds
            self.shown = seen
            log("sees " + (", ".join(sorted(seen)) if seen else "nothing dangerous") + f" (the model said: {answer.strip()[:80]!r})")
        now = time.time()
        for label, kind in HAZARDS.items():
            self.streak[label] = self.streak[label] + 1 if label in seen else 0
            if self.streak[label] >= self.need and now - self.sent_at[label] >= self.cooldown:
                self.sent_at[label] = now
                self.sender.send({"type": "hazard", "hazard": kind})
                log(f"{label} twice in a row: caregivers are told it may be a {label} (an AI guess).")

    def run(self):
        while not self.stop.wait(self.interval):
            self.step()
