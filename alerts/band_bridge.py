#!/usr/bin/env python3
"""
PathGuide band bridge: connects the real band (ESP32) to the alert bot, with no Windows app in between.

It reads the band's telemetry (TCP 10001, see docs/PROTOCOL.md section 4) and tells the bot:

    - a heartbeat every few seconds while the band's telemetry is arriving ("the band is alive"),
    - a hazard "obstacle_close" with the distance whenever the band says it warned the wearer
      by itself (the line LOCAL,OBSTACLE,<cm>, sent by the firmware with the on-device warning), and,
      for the firmware the research team already flashed (it has no such line), whenever two valid
      LIDAR readings in a row are at or under --close-cm (default 120, the Windows app's own
      "very close" distance).

It only ever reads from the band. It sends the band no command, so the wearer's obstacle warnings
never depend on this program, the network or Telegram. It sends no position and no battery: the
band has no GPS and reports no battery (the wearer's phone gives the position).

The band serves ONE telemetry client at a time. Do not run this while the Windows desktop app is
connected to the same band: one of them would not get the data.

Optional, off by default: --ai also reads the band's camera and asks a local vision model whether it
sees a vehicle, stairs or a crowd; caregivers then get a "possible ..." message worded as an AI
guess. See alerts/band_vision.py. It needs the AI server running (the camera accepts one client too).

Usage (from the repository folder; the helper fills in the key and address for you):
    python tools/pathguide.py band
    python tools/pathguide.py band --ip 192.168.43.20

Directly:
    python alerts/band_bridge.py --key <device key> --url http://127.0.0.1:8787/event [--ip <band ip>]

Python standard library only. Written from docs/PROTOCOL.md and the firmware source; not yet run
against a real band.
"""

import argparse
import json
import queue
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

DISCOVERY_PORT = 8888
TELEMETRY_PORT = 10001
DISCOVER = b"BADGEBETA_DISCOVER"
CLOSE_CM = 120      # the Windows app's default "very close" distance
CLOSE_READINGS = 2  # valid readings in a row, like the firmware's own debounce
HAZARD_GAP_SEC = 3.0  # the same obstacle is never reported twice inside this time, from either source
SILENCE_SEC = 5.0   # the band sends a line about every 100 ms; this long with nothing means the link is dead


def log(text):
    print(f"[band] [{time.strftime('%H:%M:%S')}] {text}", flush=True)


def parse_here(text):
    """The band's IP from its discovery reply "BADGEBETA_HERE <MAC> <IP>:9999", or None."""
    parts = str(text).strip().split()
    if len(parts) == 3 and parts[0] == "BADGEBETA_HERE" and ":" in parts[2]:
        ip = parts[2].rsplit(":", 1)[0]
        if ip.count(".") == 3 and all(p.isdigit() and int(p) < 256 for p in ip.split(".")):
            return ip
    return None


def discover(timeout=4.0, broadcast="255.255.255.255", port=DISCOVERY_PORT):
    """Ask on the local network where the band is. Returns its IP, or None."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.5)
        end = time.time() + timeout
        while time.time() < end:
            try:
                sock.sendto(DISCOVER, (broadcast, port))
                data, _ = sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                return None
            ip = parse_here(data.decode("ascii", "replace"))
            if ip:
                return ip
    finally:
        sock.close()
    return None


def parse_line(line):
    """What one telemetry line means: ("lidar", (cm or None, valid)), ("obstacle", cm) or None for anything else."""
    parts = line.strip().split(",")
    if parts[0] == "LIDAR" and len(parts) >= 5:
        try:
            cm = int(parts[1])
        except ValueError:
            cm = None
        return "lidar", (cm, parts[4].strip() == "1")
    if parts[:2] == ["LOCAL", "OBSTACLE"] and len(parts) >= 3:
        try:
            cm = int(parts[2])
        except ValueError:
            return None
        return ("obstacle", cm) if 0 <= cm <= 10000 else None
    return None


class Sender(threading.Thread):
    """Posts events to the bot on its own thread, so reading the band never waits for the network."""

    def __init__(self, url, key):
        super().__init__(daemon=True)
        self.url, self.key = url, key
        self.q = queue.Queue(maxsize=50)
        self.last_problem = 0.0

    def send(self, event):
        try:
            self.q.put_nowait(event)
        except queue.Full:
            pass   # a stuck network drops events rather than building up

    def problem(self, text):
        if time.time() - self.last_problem > 60:   # once a minute, like the Windows connector
            self.last_problem = time.time()
            log(text)

    def run(self):
        while True:
            event = self.q.get()
            req = urllib.request.Request(self.url, data=json.dumps(event).encode(),
                                         headers={"Content-Type": "application/json", "X-Device-Key": self.key})
            try:
                with urllib.request.urlopen(req, timeout=10):
                    pass
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    self.problem("the bot refused the device key (401). It must equal PATHGUIDE_DEVICE_KEY in .env: run python tools/pathguide.py band")
                else:
                    self.problem(f"the bot answered {e.code} to a {event.get('type')} event")
            except OSError as e:
                self.problem(f"cannot reach the bot at {self.url}: {e}. Is it running? python tools/pathguide.py start")


class Bridge:
    def __init__(self, sender, heartbeat_sec=5.0, silence_sec=SILENCE_SEC, close_cm=CLOSE_CM, gap_sec=HAZARD_GAP_SEC):
        self.sender, self.heartbeat_sec, self.silence_sec = sender, heartbeat_sec, silence_sec
        self.close_cm, self.gap_sec = close_cm, gap_sec
        self.last_heartbeat = 0.0
        self.warnings = 0
        self.last_hazard = 0.0
        self.close_run = 0       # valid close readings in a row
        self.armed = True        # a new obstacle needs the way to clear first
        self.local_seen = False  # this firmware says it warned by itself, so the readings are not second-guessed

    def hazard(self, cm, why):
        now = time.time()
        if now - self.last_hazard < self.gap_sec:
            return
        self.last_hazard = now
        self.warnings += 1
        self.sender.send({"type": "hazard", "hazard": "obstacle_close", "distance_cm": cm})
        log(f"{why}: obstacle at {cm} cm. Caregivers are told.")

    def close_reading(self, cm, valid):
        """For firmware without the LOCAL line: two valid readings in a row at or under the distance."""
        if not valid or cm is None or cm > self.close_cm:
            self.close_run = 0
            if valid and cm is not None:
                self.armed = True   # the way is clear again
            return
        self.close_run += 1
        if self.close_run >= CLOSE_READINGS and self.armed and not self.local_seen:
            self.armed = False
            self.hazard(cm, "the band is close to an obstacle")

    def handle(self, line):
        kind = parse_line(line)
        if not kind:
            return
        now = time.time()
        if kind[0] == "lidar":
            if now - self.last_heartbeat >= self.heartbeat_sec:
                self.last_heartbeat = now
                self.sender.send({"type": "heartbeat"})
            self.close_reading(*kind[1])
        elif kind[0] == "obstacle":
            self.local_seen = True
            self.hazard(kind[1], "the band warned the wearer")

    def read(self, sock, stop):
        """Read lines from a connected band until it goes quiet or closes. The band is never written to."""
        sock.settimeout(1.0)
        buf, quiet_since = b"", time.time()
        while not stop.is_set():
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                if time.time() - quiet_since > self.silence_sec:
                    log(f"nothing from the band for {int(self.silence_sec)} seconds: treating the link as lost")
                    return
                continue
            except OSError:
                return
            if not chunk:
                return
            quiet_since = time.time()
            buf += chunk
            if len(buf) > 65536:   # no newline for far too long: not the band's telemetry
                buf = buf[-4096:]
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                self.handle(raw.decode("ascii", "replace"))

    def run(self, host, port, stop, wait_sec=3.0):
        """Connect to the band, relay until the link drops, then try again, until stopped."""
        announced = False
        while not stop.is_set():
            try:
                sock = socket.create_connection((host, port), timeout=5)
            except OSError as e:
                if not announced:
                    log(f"cannot reach the band at {host}:{port} ({e}). Is it on the same Wi-Fi? The band accepts one telemetry "
                        f"client: close the Windows app if it is connected. Trying again every few seconds.")
                    announced = True
                stop.wait(wait_sec)
                continue
            announced = False
            log(f"connected to the band at {host}:{port}. Heartbeats go to the bot while the link is up.")
            self.last_heartbeat = 0.0
            self.close_run, self.armed, self.local_seen = 0, True, False
            try:
                self.read(sock, stop)
            finally:
                sock.close()
            if not stop.is_set():
                log("lost the band. No heartbeats are sent now, so caregivers see it as offline after the offline timeout. Reconnecting.")
                stop.wait(wait_sec)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:8787/event", help="the bot's event address")
    p.add_argument("--key", default="", help="must match PATHGUIDE_DEVICE_KEY in .env")
    p.add_argument("--ip", default="", help="the band's IP address; found automatically on the local network if left out")
    p.add_argument("--port", type=int, default=TELEMETRY_PORT, help="the band's telemetry port (default 10001)")
    p.add_argument("--heartbeat-sec", type=float, default=5.0, help="seconds between heartbeats (default 5)")
    p.add_argument("--ai", action="store_true", help="also look through the band's camera with a local vision model (off by default; a guess, not validated)")
    p.add_argument("--ai-url", default="http://127.0.0.1:8085", help="the llama.cpp server running the vision model (default http://127.0.0.1:8085)")
    p.add_argument("--ai-interval", type=float, default=5.0, help="seconds between pictures sent to the model (default 5)")
    p.add_argument("--close-cm", type=int, default=CLOSE_CM, help="for firmware without the LOCAL line: report an obstacle at or under this many cm (default 120)")
    args = p.parse_args(argv)

    stop = threading.Event()
    sender = Sender(args.url, args.key)
    sender.start()
    host = args.ip.strip()
    log(f"Band bridge -> {args.url}. It only reads from the band. Ctrl+C to stop.")
    try:
        while not host:
            log("looking for the band on the local network (the band and this PC must be on the same Wi-Fi)...")
            host = discover() or ""
            if not host:
                log("no answer from a band. Is it powered and joined to the hotspot? Or give its address: python tools/pathguide.py band --ip <band ip>")
                time.sleep(2)
        if args.ai:
            import band_vision
            grabber = band_vision.FrameGrabber(host, stop)
            grabber.start()
            band_vision.Vision(grabber, sender, args.ai_url, stop, interval=args.ai_interval).start()
            log(f"camera AI is ON: reading the band's camera and asking {args.ai_url} every {args.ai_interval:g} s. It is a guess by a small model; caregivers are told so.")
        Bridge(sender, args.heartbeat_sec, close_cm=args.close_cm).run(host, args.port, stop)
    except KeyboardInterrupt:
        stop.set()
        log("stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
