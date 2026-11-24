"""Browser test of the guardian app's sign-in and admin flow, against a real alert bot.

Starts the real bot (with a FAKE Telegram, so no real caregiver gets a message), serves the built app
from it, and drives the app in headless Edge or Chrome: login page, wrong code, right code, reload,
Admin dialog, sign out, and a second guardian who is not an admin. Then it checks the server side too.
A second part runs the same app against a bot in the default "auto" sign-in mode, opened on the computer
itself: no login page, and requests that only look local (a tunnel's name, a proxy header) are refused.

    cd mobile; npm run build          # once, and after any app change
    python tools/e2e/guardian_flow.py

Needs Microsoft Edge or Google Chrome (set PATHGUIDE_BROWSER to use another). Standard library only.
Exit code 0 means every check passed.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "alerts"))
sys.path.insert(0, str(REPO / "alerts" / "tests"))
import alert_bot  # noqa: E402
from test_alert_bot import FakeTelegram  # noqa: E402

BROWSERS = [
    os.environ.get("PATHGUIDE_BROWSER", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/microsoft-edge",
]
PORT = 8796
PORT_LOCAL = 8797
PORT_NOLIVE = 8798


def find_browser():
    for path in BROWSERS:
        if path and Path(path).is_file():
            return path
    sys.exit("No Edge or Chrome found. Set PATHGUIDE_BROWSER to its full path.")


def main():
    dist = REPO / "mobile" / "dist"
    if not (dist / "index.html").is_file():
        sys.exit("mobile/dist is missing. Run these commands: cd mobile; npm run build")
    browser = find_browser()
    tmp = Path(tempfile.mkdtemp())
    app = tmp / "app"
    shutil.copytree(dist, app)
    shutil.copy(Path(__file__).with_name("guardian_flow.html"), app / "guardian_flow.html")

    tg = FakeTelegram()
    cfg = dict(alert_bot.DEFAULTS, bot_token="123:TEST", pair_code="482100", device_key="devkey", listen_port=PORT,
               telegram_api=tg.url, poll_timeout_sec=1, offline_after_sec=600, app_dir=str(app), auth_mode="always",
               guardians_file=str(tmp / "guardians.json"), data_file=str(tmp / "caregivers.json"),
               settings_file=str(tmp / "settings.json"), routes_file=str(tmp / "routes.json"))
    bot, server = alert_bot.start(cfg)
    failed = True
    try:
        # two caregivers paired in Telegram: Ana first (so Ana is the admin), then Ben
        bot.caregivers.update({"1": "Ana", "2": "Ben"})
        bot.owner = "1"
        bot.username = "pathguide_test_bot"  # so Admin can show the setup links
        bot.admins.add("1")
        route = json.loads((REPO / "tools" / "mock-route" / "route.json").read_text())["points"]
        req = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/event", headers={"Content-Type": "application/json", "X-Device-Key": "devkey"},
            data=json.dumps({"type": "heartbeat", "lat": route[3][0], "lon": route[3][1], "battery": 71, "source": "mock"}).encode())
        urllib.request.urlopen(req, timeout=10).read()

        admin_code, guest_code = bot.pairing.issue("1", "Ana"), bot.pairing.issue("2", "Ben")
        bad = "0000" if "0000" not in (admin_code, guest_code) else "1111"
        url = (f"http://127.0.0.1:{PORT}/guardian_flow.html?admin={admin_code}&guest={guest_code}&bad={bad}"
               f"&key=devkey&lat={route[3][0]}&lon={route[3][1]}")
        result = subprocess.run([browser, "--headless=new", "--disable-gpu", "--dump-dom", "--window-size=500,900",
                                 "--virtual-time-budget=150000", url], capture_output=True, text=True, timeout=300)
        dom = result.stdout
        if "RESULTS" not in dom or "DONE" not in dom:
            sys.exit("The browser did not finish the flow.\n" + dom[-600:] + result.stderr[-400:])
        lines = [ln for ln in dom.split("RESULTS", 1)[1].split("DONE", 1)[0].splitlines() if ln.startswith(("PASS", "FAIL"))]
        for ln in lines:
            print(ln)

        # what the browser cannot see: the server side of the same flow
        server_checks = [
            ("test data switched off and on again leaves it on", bot.cfg["accept_mock_events"] is True),
            ("the admin test message reached both caregivers in Telegram",
             all(any("Test message from the PathGuide admin page" in t for t in tg.texts(c)) for c in (1, 2))),
            ("the owner is still the owner and an admin; the second guardian ended as a plain caregiver",
             bot.owner == "1" and bot.is_admin("1") and not bot.is_admin("2")),
            ("only the second guardian's phone is still signed in", [p["name"] for p in bot.pairing.list_sessions()] == ["Ben"]),
            ("no session token was written to disk in the clear",
             all(len(h) == 64 for h in json.loads((tmp / "guardians.json").read_text())["sessions"])),
        ]
        for name, ok in server_checks:
            line = ("PASS " if ok else "FAIL ") + "server: " + name
            lines.append(line)
            print(line)

        # ---- part two: the default "auto" mode, opened on the computer that runs the bot
        print("\n-- auto sign-in mode, opened on this computer --")
        shutil.copy(Path(__file__).with_name("guardian_local.html"), app / "guardian_local.html")
        tg2 = FakeTelegram()
        cfg2 = dict(cfg, auth_mode="auto", listen_port=PORT_LOCAL, telegram_api=tg2.url, guardians_file=str(tmp / "g2.json"),
                    data_file=str(tmp / "c2.json"), settings_file=str(tmp / "s2.json"))
        bot2, server2 = alert_bot.start(cfg2)
        try:
            post = lambda event: urllib.request.urlopen(urllib.request.Request(
                f"http://127.0.0.1:{PORT_LOCAL}/event", data=json.dumps(event).encode(),
                headers={"Content-Type": "application/json", "X-Device-Key": "devkey"}), timeout=10).read()
            post({"type": "heartbeat", "lat": route[3][0], "lon": route[3][1], "battery": 64})  # a real device: no source
            result2 = subprocess.run([browser, "--headless=new", "--disable-gpu", "--dump-dom", "--window-size=500,900",
                                      "--virtual-time-budget=100000", f"http://127.0.0.1:{PORT_LOCAL}/guardian_local.html?key=devkey"],
                                     capture_output=True, text=True, timeout=300)
            dom2 = result2.stdout
            if "RESULTS" not in dom2 or "DONE" not in dom2:
                sys.exit("The browser did not finish the local flow.\n" + dom2[-600:] + result2.stderr[-400:])
            local_lines = [ln for ln in dom2.split("RESULTS", 1)[1].split("DONE", 1)[0].splitlines() if ln.startswith(("PASS", "FAIL"))]
            for ln in local_lines:
                print(ln)

            import http.client

            def status(headers):
                conn = http.client.HTTPConnection("127.0.0.1", PORT_LOCAL, timeout=10)
                conn.request("GET", "/api/admin/overview", headers=headers)
                code = conn.getresponse().status
                conn.close()
                return code
            acked = [e for e in bot2.events.items if e["type"] == "sos"]
            more = [
                ("the acknowledgement is recorded under \"This computer\"", bool(acked) and (acked[0]["ack"] or {}).get("by") == "This computer"),
                ("no phone session was created on disk", bot2.pairing.list_sessions() == []),
                ("a request that only LOOKS local is refused: a tunnel's public name", status({"Host": "likelihood-pretty.trycloudflare.com"}) == 401),
                ("a request that only LOOKS local is refused: Cloudflare's header", status({"Host": f"127.0.0.1:{PORT_LOCAL}", "CF-Connecting-IP": "203.0.113.9"}) == 401),
                ("a request that only LOOKS local is refused: another web page", status({"Host": f"127.0.0.1:{PORT_LOCAL}", "Origin": "http://evil.example"}) == 401),
                ("and the real local request is let in", status({"Host": f"127.0.0.1:{PORT_LOCAL}"}) == 200),
            ]
            for name, ok in more:
                line = ("PASS " if ok else "FAIL ") + "server: " + name
                local_lines.append(line)
                print(line)
            lines += local_lines
        finally:
            server2.shutdown()
            server2.server_close()
            bot2.stop_event.set()
            tg2.server.shutdown()

        # ---- part three: a bot that has heard nothing at all. Nobody is live: no pin, and the page says so
        print("\n-- nobody is live --")
        shutil.copy(Path(__file__).with_name("guardian_nolive.html"), app / "guardian_nolive.html")
        tg3 = FakeTelegram()
        cfg3 = dict(cfg, auth_mode="auto", listen_port=PORT_NOLIVE, telegram_api=tg3.url, guardians_file=str(tmp / "g3.json"),
                    data_file=str(tmp / "c3.json"), settings_file=str(tmp / "s3.json"), routes_file=str(tmp / "r3.json"))
        bot3, server3 = alert_bot.start(cfg3)
        try:
            result3 = subprocess.run([browser, "--headless=new", "--disable-gpu", "--dump-dom", "--window-size=500,900",
                                      "--virtual-time-budget=60000", f"http://127.0.0.1:{PORT_NOLIVE}/guardian_nolive.html"],
                                     capture_output=True, text=True, timeout=200)
            dom3 = result3.stdout
            if "RESULTS" not in dom3 or "DONE" not in dom3:
                sys.exit("The browser did not finish the no-one-live check.\n" + dom3[-600:] + result3.stderr[-400:])
            nolive_lines = [ln for ln in dom3.split("RESULTS", 1)[1].split("DONE", 1)[0].splitlines() if ln.startswith(("PASS", "FAIL"))]
            for ln in nolive_lines:
                print(ln)
            lines += nolive_lines
        finally:
            server3.shutdown()
            server3.server_close()
            bot3.stop_event.set()
            tg3.server.shutdown()
        failed = any(ln.startswith("FAIL") for ln in lines) or not lines
        print(f"\n{sum(l.startswith('PASS') for l in lines)} passed, {sum(l.startswith('FAIL') for l in lines)} failed")
    finally:
        server.shutdown()
        server.server_close()
        bot.stop_event.set()
        tg.server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
