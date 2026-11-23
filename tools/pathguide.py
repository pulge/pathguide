#!/usr/bin/env python3
"""PathGuide helper: set up, check and start the alert bot and the guardian app.

    python tools/pathguide.py setup                       # first time, and after pulling updates
    python tools/pathguide.py check                       # is everything ready? is the right bot running?
    python tools/pathguide.py start                       # the bot, which also serves the app
    python tools/pathguide.py start --fake-device --tunnel   # demo: simulated wearer + an HTTPS link for a phone
    python tools/pathguide.py send sos|hazard|battery     # trigger a demo event on a running bot

Standard library only. It never prints your bot token or device key, and it only fills in blanks in
alerts/config.json (it never overwrites a value you set).
"""

import argparse
import getpass
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ALERTS = REPO / "alerts"
MOBILE = REPO / "mobile"
DEFAULT_CONFIG = ALERTS / "config.json"
EXAMPLE_CONFIG = ALERTS / "config.example.json"
TUNNEL_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

sys.path.insert(0, str(ALERTS))
from pathguide_alerts import hints  # noqa: E402  (the same pointers the bot prints: T1 to T9 in docs/RUN-AND-TEST.md)

OK, WARN, TODO = "[ ok ]", "[ !! ]", "[ .. ]"


def say(mark, text):
    print(f"{mark} {text}", flush=True)


# ---------------------------------------------------------------- config
def placeholders():
    """The public example values in config.example.json: using them as they are would be no protection."""
    example = read_config(EXAMPLE_CONFIG) or {}
    return {k: example[k] for k in ("bot_token", "pair_code", "device_key") if example.get(k)}


def is_blank(cfg, key, ph=None):
    """Empty, or still the example value that ships in the repository."""
    ph = placeholders() if ph is None else ph
    value = cfg.get(key)
    return not value or value == ph.get(key) or str(value).startswith("change-this")


def ensure_config(cfg):
    """Fill blanks only: a device key and a 6-digit pair code. Returns (config, list of what was filled)."""
    cfg = dict(cfg)
    ph = placeholders()
    filled = []
    if is_blank(cfg, "device_key", ph):
        cfg["device_key"] = secrets.token_urlsafe(24)
        filled.append("device_key")
    if is_blank(cfg, "pair_code", ph):
        cfg["pair_code"] = f"{secrets.randbelow(10 ** 6):06d}"
        filled.append("pair_code")
    return cfg, filled


def read_config(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def write_config(path, cfg):
    Path(path).write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def config_findings(cfg):
    """(mark, text) pairs about a config, without ever showing a secret."""
    ph = placeholders()
    token_ok = not is_blank(cfg, "bot_token", ph)
    out = [(OK if token_ok else TODO, "bot token is set" if token_ok else "bot_token is empty (get one from @BotFather)")]
    code = str(cfg.get("pair_code", ""))
    weak = is_blank(cfg, "pair_code", ph)
    short = len(code) < 6
    out.append((WARN if weak or short else OK,
                "pair code is the public example value from the repository: change it" if code and weak else
                "pair code is short: use at least 6 characters" if short else "pair code is long enough"))
    key_ok = not is_blank(cfg, "device_key", ph)
    out.append((OK if key_ok else WARN, "device key is set" if key_ok else "device_key is empty or still the example value: any device on the network could post events"))
    out.append((OK if cfg.get("listen_host", "127.0.0.1") in ("127.0.0.1", "localhost") else WARN,
                "only this computer can reach the bot (a tunnel connects locally)" if cfg.get("listen_host", "127.0.0.1") in ("127.0.0.1", "localhost") else f"the bot listens on {cfg.get('listen_host')}: anyone on the Wi-Fi can reach it"))
    return out


# ---------------------------------------------------------------- Telegram
def telegram_check(token, api="https://api.telegram.org", timeout=8):
    """(ok, text): does this bot token work from this computer? The text never contains the token."""
    try:
        with urllib.request.urlopen(f"{api.rstrip('/')}/bot{token}/getMe", timeout=timeout) as r:
            body = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read())
        except ValueError:
            body = {"ok": False, "description": f"HTTP {e.code}"}
    except (OSError, ValueError) as e:
        return False, hints.explain(str(e).replace(token, "***"))
    if isinstance(body, dict) and body.get("ok"):
        return True, f"connected as @{(body.get('result') or {}).get('username', '?')} (the bot token works)"
    return False, hints.explain(str(body.get("description", "unknown error")).replace(token, "***") if isinstance(body, dict) else "unexpected response")


class Status:
    """What the bot's own log lines say about its start-up, gathered as they go by."""

    def __init__(self):
        self.telegram = None      # (ok, text)
        self.caregivers = None
        self.app = None
        self.done = threading.Event()   # set when the bot has printed its last start-up line

    def feed(self, line):
        m = re.search(r"Telegram OK: connected as @(\S+)", line)
        if m:
            self.telegram = (True, f"connected as @{m.group(1)} (the bot token works)")
        elif "can't reach Telegram" in line:
            self.telegram = (False, line.split("WARNING: ", 1)[-1])
        m = re.search(r"(\d+) caregiver\(s\) already paired", line)
        if m:
            self.caregivers = int(m.group(1))
            self.done.set()
        if "Guardian app: open" in line:
            self.app = True
        elif "Guardian app is not built" in line:
            self.app = False


# Output of the other programs (the phone link, the simulated wearer) that deserves a pointer.
TOOL_HINTS = [
    (re.compile(r"Failed to initialize DNS|i/o timeout|failed to dial|Unable to reach the origin", re.I), "T9",
     "The phone link had a network problem. It may recover by itself; if the link does not open on your phone, stop and start again."),
    (re.compile(r"FAILED 401|bad device key"), "T5",
     "The simulated wearer's device key does not match the bot's device_key. Stop both and start again with this tool."),
    (re.compile(r"Address already in use|WinError 10048|Can't listen"), "T4", "Something else is using the bot's port."),
]


class Reporter:
    """Decides which child output is worth showing, and adds a pointer to the docs for known problems (once each)."""

    def __init__(self, verbose=False):
        self.verbose = verbose
        self.status = Status()
        self.pointed = set()

    def show(self, label, line):
        if self.verbose or label == "bot":
            return True
        if label == "tunnel":  # the phone link prints dozens of lines; only problems and the connection matter
            return " ERR " in line or " WRN " in line or "Registered tunnel connection" in line
        if label == "fake":
            return not re.search(r"heartbeat .* ok$", line)
        return True

    def hint(self, line):
        if "Troubleshooting T" in line:
            return None  # the program already pointed to the docs
        for pattern, topic, advice in TOOL_HINTS:
            if pattern.search(line) and topic not in self.pointed:
                self.pointed.add(topic)
                return f"{advice} {hints.see(topic)}"
        return None


# ---------------------------------------------------------------- what is running on the port
def probe(port, timeout=3):
    """'none' (nothing there), 'new' (a current bot), 'old' (a bot from before the guardian app), or 'other'."""
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=timeout)
        return "other"  # a 200 without signing in is not our bot
    except urllib.error.HTTPError as e:
        body = e.read()[:300]
        if e.code == 401 and b"not signed in" in body:
            return "new"
        if e.code == 404 and b"not found" in body:
            return "old"
        return "other"
    except OSError:
        return "none"


STOP_HINT = ("Stop it: press Ctrl+C in the window where it runs, or in PowerShell:\n"
             "      Get-NetTCPConnection -LocalPort {port} -State Listen | ForEach-Object {{ Stop-Process -Id $_.OwningProcess }}")


# ---------------------------------------------------------------- build the app
def newest_mtime(paths):
    times = [p.stat().st_mtime for base in paths if base.exists() for p in ([base] if base.is_file() else base.rglob("*")) if p.is_file()]
    return max(times, default=0)


def app_is_built():
    return (MOBILE / "dist" / "index.html").is_file()


def app_is_stale():
    built = (MOBILE / "dist" / "index.html")
    if not built.is_file():
        return True
    return newest_mtime([MOBILE / "src", MOBILE / "public", MOBILE / "index.html", MOBILE / "package.json"]) > built.stat().st_mtime


def run_npm(*args):
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm was not found. Install Node.js 20 or newer from nodejs.org, then run this again.")
    say(TODO, "npm " + " ".join(args))
    return subprocess.run([npm, *args], cwd=MOBILE).returncode == 0


def node_ok():
    node = shutil.which("node")
    if not node:
        return False, "Node.js is not installed (needed to build the app): nodejs.org, version 20 or newer"
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major = int(re.match(r"v(\d+)", version).group(1)) if re.match(r"v(\d+)", version) else 0
    return major >= 20, f"Node.js {version}" + ("" if major >= 20 else " is too old: version 20 or newer is needed")


# ---------------------------------------------------------------- commands
def cmd_setup(args):
    ok = True
    if sys.version_info < (3, 9):
        say(WARN, f"Python {sys.version.split()[0]} is too old: use 3.9 or newer")
        ok = False
    else:
        say(OK, f"Python {sys.version.split()[0]}")
    good, text = node_ok()
    say(OK if good else WARN, text)
    ok = ok and good

    path = Path(args.config)
    cfg = read_config(path)
    if cfg is None:
        cfg = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        say(TODO, f"creating {path}")
    if is_blank(cfg, "bot_token"):
        token = args.bot_token or getpass.getpass("Paste the bot token from @BotFather (typing is hidden): ").strip()
        cfg["bot_token"] = token
    cfg, filled = ensure_config(cfg)
    write_config(path, cfg)
    if filled:
        say(OK, "generated " + " and ".join(filled) + " (kept in config.json, which Git ignores)")
    for mark, text in config_findings(cfg):
        say(mark, text)
        ok = ok and mark != TODO

    if good and not args.no_build:
        installed = MOBILE / "node_modules" / ".package-lock.json"  # npm rewrites this file on every install
        if not installed.is_file() or (MOBILE / "package-lock.json").stat().st_mtime > installed.stat().st_mtime + 1:
            ok = run_npm("install") and ok
        if app_is_stale():
            ok = run_npm("run", "build") and ok
        say(OK if app_is_built() and not app_is_stale() else WARN, "the guardian app is built and up to date" if app_is_built() and not app_is_stale() else "the guardian app is not built")

    state = probe(cfg.get("listen_port", 8787))
    if state == "old":
        say(WARN, "an OLD bot is still running on this port and must be restarted\n      " + STOP_HINT.format(port=cfg.get("listen_port", 8787)))
    print()
    print("Next: python tools/pathguide.py start" if ok else "Fix the items marked [ !! ] or [ .. ], then run this again.")
    return 0 if ok else 1


def cmd_check(args):
    cfg = read_config(args.config)
    bad = 0
    if cfg is None:
        say(TODO, f"{args.config} does not exist. Run: python tools/pathguide.py setup")
        return 1
    for mark, text in config_findings(cfg):
        say(mark, text)
        bad += mark == TODO
    built = app_is_built()
    say(OK if built and not app_is_stale() else WARN, "the guardian app is built and up to date" if built and not app_is_stale() else "the guardian app is missing or older than its source: run setup")
    bad += not built
    port = cfg.get("listen_port", 8787)
    state = probe(port)
    meaning = {"none": (OK, f"nothing is running on port {port} yet"),
               "new": (OK, f"a current bot is running on port {port}: open http://127.0.0.1:{port}/"),
               "old": (WARN, f"an OLD bot is running on port {port} (it does not serve the app)\n      " + STOP_HINT.format(port=port)),
               "other": (WARN, f"something that is not the PathGuide bot is using port {port}")}[state]
    say(*meaning)
    bad += state in ("old", "other")
    token = cfg.get("bot_token", "")
    if args.no_network:
        say(TODO, "Telegram not checked (--no-network)")
    elif is_blank(cfg, "bot_token"):
        pass  # already reported above
    else:
        good, text = telegram_check(token, cfg.get("telegram_api", "https://api.telegram.org"))
        say(OK if good else WARN, "Telegram: " + text)
        bad += not good
    say(OK if shutil.which("cloudflared") else TODO, "cloudflared is installed (for a phone link)" if shutil.which("cloudflared") else "cloudflared is not installed (only needed for --tunnel)")
    return 1 if bad else 0


class Children:
    """Child processes that are stopped together when this program ends."""

    def __init__(self):
        self.procs = []

    def start(self, label, cmd, cwd, on_line=None, report=None):
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1"})
        self.procs.append((label, proc))

        def pump():
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    if report is None or report.show(label, line):
                        print(f"[{label}] {line}", flush=True)
                    if report is not None and (advice := report.hint(line)):
                        print(f"[hint] {advice}", flush=True)
                    if on_line:
                        on_line(line)
        threading.Thread(target=pump, daemon=True).start()
        return proc

    def stop(self):
        for _, proc in self.procs:
            if proc.poll() is None:
                proc.terminate()
        deadline = time.time() + 5
        for _, proc in self.procs:
            try:
                proc.wait(timeout=max(0.1, deadline - time.time()))
            except subprocess.TimeoutExpired:
                proc.kill()


def cmd_start(args):
    cfg = read_config(args.config)
    if cfg is None or not cfg.get("bot_token"):
        say(TODO, "no config yet. Run: python tools/pathguide.py setup")
        return 1
    port = cfg.get("listen_port", 8787)
    if not app_is_built():
        say(TODO, "the guardian app is not built. Run: python tools/pathguide.py setup")
        return 1
    state = probe(port)
    if state == "old":
        say(WARN, f"an OLD bot is running on port {port}; restart it first\n      " + STOP_HINT.format(port=port))
        return 1
    if state == "other":
        say(WARN, f"something else is using port {port}")
        return 1

    bot_cmd = [sys.executable, "alert_bot.py"] + ([args.config] if Path(args.config) != DEFAULT_CONFIG else [])
    fake_cmd = [sys.executable, "fake_device.py", "--key", cfg.get("device_key", ""), "--url", f"http://127.0.0.1:{port}/event", "--interval", "5"]
    tunnel = shutil.which("cloudflared") if args.tunnel else None
    tunnel_cmd = [tunnel, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"] if tunnel else None
    if args.dry_run:
        print("bot:     ", " ".join(bot_cmd), "(in alerts/)" if state == "none" else "(already running, not started)")
        if args.fake_device:
            print("fake dev:", " ".join(fake_cmd[:2]), "--key <device key> ...")
        if args.tunnel:
            print("tunnel:  ", " ".join(tunnel_cmd) if tunnel_cmd else "cloudflared not found")
        return 0
    if args.tunnel and not tunnel:
        say(WARN, "cloudflared is not installed, so no phone link. Install it, or leave out --tunnel.")

    kids = Children()
    urls = []
    report = Reporter(verbose=args.verbose)
    try:
        if state == "none":
            bot = kids.start("bot", bot_cmd, ALERTS, on_line=report.status.feed, report=report)
            for _ in range(60):
                time.sleep(0.5)
                if probe(port) == "new":
                    break
                if bot.poll() is not None:
                    say(WARN, "the bot stopped right away; read its message above")
                    return 1
            else:
                say(WARN, "the bot did not come up within 30 seconds")
                return 1
        else:
            say(OK, f"a current bot is already running on port {port}; starting only the extras")
        if args.fake_device:
            kids.start("fake", fake_cmd, ALERTS, report=report)
        if tunnel_cmd:
            kids.start("tunnel", tunnel_cmd, REPO, on_line=lambda ln: urls.append(m.group(0)) if (m := TUNNEL_URL.search(ln)) else None, report=report)
            for _ in range(60):
                if urls:
                    break
                time.sleep(0.5)
        if not kids.procs:
            say(OK, f"nothing to start: the bot is already running. Open http://127.0.0.1:{port}/")
            return 0
        if state == "none":
            report.status.done.wait(10)  # the bot reports Telegram just after its server is up
        print()
        print("=" * 64)
        st = report.status
        if state == "none":
            if st.telegram is None:
                print(f" Telegram:      {TODO} no answer yet: read the [bot] lines above")
            else:
                print(f" Telegram:      {OK if st.telegram[0] else WARN} {st.telegram[1]}")
            if st.caregivers is not None:
                print(f" Caregivers:    {OK if st.caregivers else TODO} " + (f"{st.caregivers} paired" if st.caregivers else
                      f"nobody paired yet: send /start and the pair code to the bot ({hints.see('T6')})"))
            if st.app is not None:
                print(f" Guardian app:  {OK if st.app else WARN} " + ("served by the bot" if st.app else f"not built ({hints.see('T7')})"))
        else:
            print(f" The bot was already running, so look at its own window for its Telegram line.")
        print(f" On this computer:  http://127.0.0.1:{port}/")
        if urls:
            print(f" On your phone:     {urls[0]}   (changes every time you start)")
        print(" Then, in Telegram, send /appcode to your bot and type the 4 digits.")
        print(" Demo events:       python tools/pathguide.py send sos|hazard|battery")
        print(" Stop everything:   Ctrl+C")
        print("=" * 64)
        while all(p.poll() is None for label, p in kids.procs if label != "fake"):
            time.sleep(1)
        say(WARN, "a process stopped; shutting down")
    except KeyboardInterrupt:
        print()
        say(OK, "stopping")
    finally:
        kids.stop()
    return 0


def cmd_send(args):
    cfg = read_config(args.config)
    if cfg is None:
        say(TODO, "no config yet. Run: python tools/pathguide.py setup")
        return 1
    route = json.loads((REPO / "tools" / "mock-route" / "route.json").read_text(encoding="utf-8"))["points"]
    lat, lon = route[3]
    base = {"lat": lat, "lon": lon, "source": "mock"}
    event = {"sos": {"type": "sos", **base},
             "hazard": {"type": "hazard", "hazard": "obstacle_close", "distance_cm": 90, **base},
             "battery": {"type": "heartbeat", "battery": 15, **base}}[args.what]
    req = urllib.request.Request(f"http://127.0.0.1:{cfg.get('listen_port', 8787)}/event", data=json.dumps(event).encode(),
                                 headers={"Content-Type": "application/json", "X-Device-Key": cfg.get("device_key", "")})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            say(OK, f"sent a {args.what} event: {r.status}")
        return 0
    except urllib.error.HTTPError as e:
        say(WARN, f"the bot refused it ({e.code}): {e.read()[:200].decode(errors='replace')}")
    except OSError as e:
        say(WARN, f"cannot reach the bot: {e}. Is it running? python tools/pathguide.py start")
    return 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="path to config.json (default: alerts/config.json)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="check tools, create or complete config.json, install and build the app")
    s.add_argument("--bot-token", help="the BotFather token (otherwise you are asked, with hidden typing)")
    s.add_argument("--no-build", action="store_true", help="skip npm install and the app build")
    ck = sub.add_parser("check", help="report what is ready and what is running")
    ck.add_argument("--no-network", action="store_true", help="do not ask Telegram whether the bot token works")
    st = sub.add_parser("start", help="start the bot (which serves the app)")
    st.add_argument("--verbose", action="store_true", help="show every line from the phone link and the simulated wearer")
    st.add_argument("--fake-device", action="store_true", help="also run the simulated wearer")
    st.add_argument("--tunnel", action="store_true", help="also open a temporary HTTPS link for a phone (needs cloudflared)")
    st.add_argument("--dry-run", action="store_true", help="show what would run, and change nothing")
    se = sub.add_parser("send", help="send a demo event to a running bot")
    se.add_argument("what", choices=["sos", "hazard", "battery"])
    args = p.parse_args(argv)
    return {"setup": cmd_setup, "check": cmd_check, "start": cmd_start, "send": cmd_send}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
