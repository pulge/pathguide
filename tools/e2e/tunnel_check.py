"""Optional, needs internet and cloudflared: proves that a REAL tunnel does not get the "this computer skips sign-in" rule.

A tunnel connects to the bot from the computer itself, so a bot that judged "local" by the client address alone would
let the whole internet in without a code. This starts the real bot in the default "auto" mode (with a FAKE Telegram),
opens a real Cloudflare quick tunnel to it, and asks for guardian data through both doors:

    python tools/e2e/tunnel_check.py

Through this computer's own address the bot must answer 200 (no sign-in). Through the public tunnel address it must
answer 401 (a code is needed). Exit code 0 means both are right.
"""

import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "alerts"))
sys.path.insert(0, str(REPO / "alerts" / "tests"))
import alert_bot  # noqa: E402
from test_alert_bot import FakeTelegram  # noqa: E402

PORT = 8799
URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def status(url, path):
    req = urllib.request.Request(url + path, headers={"User-Agent": "Mozilla/5.0 (PathGuide tunnel check)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return None


def main():
    cloudflared = shutil.which("cloudflared")
    if not cloudflared:
        sys.exit("cloudflared was not found, so there is no tunnel to test. Install it, then run this again.")
    tmp = Path(tempfile.mkdtemp())
    tg = FakeTelegram()
    cfg = dict(alert_bot.DEFAULTS, bot_token="123:TEST", pair_code="482100", device_key="devkey", listen_port=PORT,
               telegram_api=tg.url, poll_timeout_sec=1, auth_mode="auto", app_dir="",
               guardians_file=str(tmp / "g.json"), data_file=str(tmp / "c.json"), settings_file=str(tmp / "s.json"))
    bot, server = alert_bot.start(cfg)
    tunnel = subprocess.Popen([cloudflared, "tunnel", "--url", f"http://127.0.0.1:{PORT}", "--no-autoupdate"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    found = []

    def read():
        for line in tunnel.stdout:
            m = URL.search(line)
            if m and not found:
                found.append(m.group(0))
    threading.Thread(target=read, daemon=True).start()
    ok = False
    try:
        deadline = time.time() + 45
        while not found and time.time() < deadline:
            time.sleep(0.5)
        if not found:
            sys.exit("The tunnel did not give an address within 45 seconds (is the internet reachable?).")
        public = found[0]
        print("tunnel address:", public)
        local = status(f"http://127.0.0.1:{PORT}", "/api/state")
        print(f"this computer's own address  -> {local}   (expected 200: no sign-in on this computer)")
        # the tunnel needs a moment before it routes
        outside = None
        for _ in range(40):
            outside = status(public, "/api/state")
            if outside in (200, 401, 403):
                break
            time.sleep(1.5)
        print(f"the public tunnel address    -> {outside}   (expected 401: a code is required)")
        admin = status(public, "/api/admin/overview")
        print(f"public address, Admin data   -> {admin}   (expected 401)")
        ok = local == 200 and outside == 401 and admin == 401
        print("PASS: the tunnel is treated as another computer" if ok else "FAIL: do not use auto mode behind a tunnel until this is fixed")
    finally:
        tunnel.terminate()
        try:
            tunnel.wait(timeout=5)
        except subprocess.TimeoutExpired:
            tunnel.kill()
        server.shutdown()
        server.server_close()
        bot.stop_event.set()
        tg.server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
