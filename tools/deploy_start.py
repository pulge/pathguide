"""Start the bot and the simulated wearer together, for a hosted run (the container uses this).

    python tools/deploy_start.py

It is the same flow as `python tools/pathguide.py start --fake-device`, without a keyboard or a .env file: the settings come
from environment variables (PATHGUIDE_BOT_TOKEN, PATHGUIDE_DEVICE_KEY, PATHGUIDE_AUTH_MODE, ...). A host that names the port in
PORT (Render, Heroku and others) is followed. If the bot stops, this stops, so the host restarts it.
PATHGUIDE_FAKE_DEVICE=false leaves the simulated wearer out (to move it yourself with `python tools/pathguide.py send position 14.61 121.05`).
"""

import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ALERTS = REPO / "alerts"


def up(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3)
        return True
    except urllib.error.HTTPError:
        return True   # any answer means it is listening
    except OSError:
        return False


def main():
    port = os.environ.get("PORT") or os.environ.get("PATHGUIDE_LISTEN_PORT") or "8787"
    env = {**os.environ, "PATHGUIDE_LISTEN_PORT": port, "PYTHONUNBUFFERED": "1"}
    env.setdefault("PATHGUIDE_LISTEN_HOST", "0.0.0.0")
    env.setdefault("PATHGUIDE_AUTH_MODE", "open")
    key = env.get("PATHGUIDE_DEVICE_KEY", "")
    bot = subprocess.Popen([sys.executable, str(ALERTS / "alert_bot.py")], cwd=ALERTS, env=env)
    fake = None
    try:
        for _ in range(120):
            if bot.poll() is not None:
                return bot.returncode or 1
            if up(port):
                break
            time.sleep(0.5)
        want_fake = env.get("PATHGUIDE_FAKE_DEVICE", "true").strip().lower() not in ("0", "false", "no", "off")
        print(f"[deploy] the bot is listening on port {port}" + ("; starting the simulated wearer" if want_fake else "; the simulated wearer is off"), flush=True)
        while bot.poll() is None:
            if want_fake and (fake is None or fake.poll() is not None):
                fake = subprocess.Popen([sys.executable, "fake_device.py", "--key", key, "--url", f"http://127.0.0.1:{port}/event", "--interval", "3"],
                                        cwd=ALERTS, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            time.sleep(5)
        return bot.returncode or 1
    finally:
        for child in (fake, bot):
            if child is not None and child.poll() is None:
                child.terminate()


if __name__ == "__main__":
    sys.exit(main())
