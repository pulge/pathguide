#!/usr/bin/env python3
"""Simulated PathGuide ESP32 band for local bench tests without hardware.

Speaks the real protocol on localhost (TCP 10001 telemetry + TCP 10000 audio):
  - Sends periodic clear LIDAR readings so band_relay.py stays connected.
  - Logs every MOTOR,<ms> vibration command received.
  - Accepts BADGE_AUDIO_V1 + length-prefixed 12 kHz 16-bit mono PCM clips and logs their duration.

Standard library only. Clearly prints [SIMULATED BAND] so demo output is never confused with real hardware.
"""

import argparse
import socket
import struct
import sys
import threading
import time

AUDIO_RATE = 12000


def log(msg):
    print(f"[SIMULATED BAND] [{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def recv_exact(conn, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def serve_telemetry(host, port, stop):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(2)
    srv.settimeout(0.5)
    try:
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            log(f"relay connected to telemetry port {port}")
            conn.settimeout(0.5)
            buf = b""
            next_lidar = 0.0
            try:
                while not stop.is_set():
                    now = time.monotonic()
                    if now >= next_lidar:
                        conn.sendall(b"LIDAR,250\n")
                        next_lidar = now + 0.5
                    try:
                        data = conn.recv(1024)
                    except socket.timeout:
                        continue
                    if not data:
                        break
                    buf += data
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        text = line.decode("ascii", errors="replace").strip()
                        if text.startswith("MOTOR,"):
                            parts = text.split(",")[1:]
                            if len(parts) == 3:
                                log(f"VIBRATE PATTERN on={parts[0]}ms off={parts[1]}ms count={parts[2]} ({text})")
                            else:
                                log(f"VIBRATE {parts[0]} ms ({text})")
                        elif text == "AUDIO,STOP":
                            log("AUDIO INTERRUPT requested (AUDIO,STOP)")
                        elif text:
                            log(f"command: {text}")
            except OSError:
                pass
            finally:
                conn.close()
                log("telemetry disconnected")
    finally:
        srv.close()


def serve_audio(host, port, stop):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(2)
    srv.settimeout(0.5)
    try:
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            log(f"relay connected to audio port {port}")
            conn.settimeout(2.0)
            try:
                hello = b""
                while not hello.endswith(b"\n") and len(hello) < 64:
                    ch = conn.recv(1)
                    if not ch:
                        break
                    hello += ch
                if hello.strip() != b"BADGE_AUDIO_V1":
                    log(f"unexpected audio handshake: {hello!r}")
                    continue
                conn.settimeout(0.5)
                while not stop.is_set():
                    try:
                        hdr = recv_exact(conn, 4)
                    except socket.timeout:
                        continue
                    if not hdr:
                        break
                    size = struct.unpack(">I", hdr)[0]
                    if size > 4 * 1024 * 1024:
                        log(f"rejected oversized clip ({size} bytes)")
                        break
                    conn.settimeout(5.0)
                    pcm = recv_exact(conn, size)
                    conn.settimeout(0.5)
                    if pcm is None:
                        break
                    secs = len(pcm) / (2 * AUDIO_RATE)
                    log(f"VOICE clip received: {len(pcm):,} bytes ({secs:.1f} s @ 12 kHz PCM)")
            except OSError:
                pass
            finally:
                conn.close()
                log("audio disconnected")
    finally:
        srv.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port-telemetry", type=int, default=10001)
    p.add_argument("--port-audio", type=int, default=10000)
    args = p.parse_args(argv)
    stop = threading.Event()
    t1 = threading.Thread(target=serve_telemetry, args=(args.host, args.port_telemetry, stop), daemon=True)
    t2 = threading.Thread(target=serve_audio, args=(args.host, args.port_audio, stop), daemon=True)
    t1.start()
    t2.start()
    log(f"ready on {args.host} (telemetry {args.port_telemetry}, audio {args.port_audio}). Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop.set()
        log("stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
