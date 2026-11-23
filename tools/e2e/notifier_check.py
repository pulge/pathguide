"""Proves that server/Pathguide/BotNotifier.cs (the connector for the desktop app) really works against the alert bot.

Starts the real bot with a FAKE Telegram (no real caregiver is messaged), runs the C# test program in
tools/e2e/bot_notifier_check (it uses the same BotNotifier.cs file the desktop app uses), then checks
what the bot actually received. Needs the .NET SDK (8 or newer). Standard library only.

    python tools/e2e/notifier_check.py

Exit code 0 means every check passed.
"""

import shutil
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "alerts"))
sys.path.insert(0, str(REPO / "alerts" / "tests"))
import alert_bot  # noqa: E402
from test_alert_bot import FakeTelegram  # noqa: E402

PORT = 8798
KEY = "notifier-check-device-key"


def main():
    dotnet = shutil.which("dotnet")
    if not dotnet:
        sys.exit("The .NET SDK was not found. Install it from dotnet.microsoft.com, then run this again.")
    tmp = Path(tempfile.mkdtemp())
    tg = FakeTelegram()
    cfg = dict(alert_bot.DEFAULTS, bot_token="123:TEST", pair_code="482100", device_key=KEY, listen_port=PORT,
               telegram_api=tg.url, poll_timeout_sec=1, offline_after_sec=600, app_dir="",
               guardians_file=str(tmp / "g.json"), data_file=str(tmp / "c.json"), settings_file=str(tmp / "s.json"))
    bot, server = alert_bot.start(cfg)
    results = []
    try:
        bot.caregivers["1"] = "Ana"
        bot.owner = "1"
        bot.admins.add("1")
        run = subprocess.run([dotnet, "run", "--project", str(Path(__file__).with_name("bot_notifier_check")), "--",
                              f"http://127.0.0.1:{PORT}", KEY], capture_output=True, text=True, timeout=300)
        lines = [ln for ln in run.stdout.splitlines() if ln.startswith(("PASS", "FAIL"))]
        if not lines or "DONE" not in run.stdout:
            sys.exit("The C# test program did not finish.\n" + run.stdout[-800:] + run.stderr[-800:])
        for ln in lines:
            print("C#     " + ln)
            results.append(not ln.startswith("FAIL"))

        # what the bot really received
        import time
        deadline = time.time() + 5
        while time.time() < deadline and not any(e["type"] == "sos" for e in bot.events.items):
            time.sleep(0.1)
        state = bot.app_state()
        events = list(bot.events.items)
        texts = tg.texts(1)
        checks = [
            ("the first heartbeat arrived with its position, the second (inside 5 s) was skipped",
             state["fix"] is not None and (state["fix"]["lat"], state["fix"]["lon"]) == (14.597814, 121.033723)),
            ("the bot sees a real device (no source means a real device)", state["source"] == "gps" and "gps" in bot.seen and "mock" not in bot.seen),
            ("the admin checklist now says events from the real device are OK",
             {c["id"]: c["state"] for c in bot.setup_checks(False)}["real_events"] == "ok"),
            ("the hazard and the SOS are in the feed, and nothing from the wrong key is (two separate posts may arrive in either order)",
             sorted(e["type"] for e in events) == ["hazard", "sos"]),
            ("the hazard carries its kind and distance",
             any(e["type"] == "hazard" and e["detail"] == {"hazard": "obstacle_close", "distance_cm": 90} for e in events)),
            ("the hazard and SOS events carry the position",
             all((e["lat"], e["lon"]) == (14.597814, 121.033723) for e in events)),
            ("the caregiver got the obstacle warning in Telegram, without a [TEST] tag",
             any("Obstacle warning" in t and "about 90 cm" in t and not t.startswith("[TEST]") for t in texts)),
            ("the caregiver got the SOS in Telegram", any("asking for help" in t for t in texts)),
        ]
        for name, ok in checks:
            print(("PASS " if ok else "FAIL ") + "bot:   " + name)
            results.append(ok)
        print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
    finally:
        server.shutdown()
        server.server_close()
        bot.stop_event.set()
        tg.server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0 if results and all(results) else 1)


if __name__ == "__main__":
    main()
