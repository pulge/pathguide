#!/usr/bin/env python3
"""PathGuide helper: set up, check and start the alert bot and the guardian app.

    python tools/pathguide.py setup                       # first time, and after pulling updates
    python tools/pathguide.py check                       # is everything ready? is the right bot running?
    python tools/pathguide.py start                       # the bot, which also serves the app
    python tools/pathguide.py start --fake-device --tunnel   # demo: simulated wearer + an HTTPS link for a phone
    python tools/pathguide.py fake                        # the simulated wearer, with the keyboard: s o b h q
    python tools/pathguide.py send sos|hazard|battery     # trigger a demo event on a running bot
    python tools/pathguide.py send position 14.61 121.05  # put the simulated wearer at a latitude and longitude

Standard library only. It never prints your bot token or device key, and it only fills in blanks in
.env (it only fills in blanks, and never overwrites a value you set).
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
ENV_FILE = REPO / ".env"
ENV_EXAMPLE = REPO / ".env.example"
FIRMWARE_DIR = REPO / "firmware" / "pathguide"
SIGN_IN_TEXT = {
    "auto": "this computer skips sign-in; phones, other computers and tunnels sign in with /appcode",
    "always": "everyone signs in with /appcode, even on this computer",
    "off": "no sign-in, and the bot answers only this computer",
    "open": "nobody signs in: anyone who opens the link is let in as the owner",
}
TUNNEL_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

sys.path.insert(0, str(ALERTS))
from pathguide_alerts import hints  # noqa: E402  (the same pointers the bot prints: T1 to T9 in docs/RUN-AND-TEST.md)
from pathguide_alerts.config import load_config, read_env_file  # noqa: E402  (the loader the bot itself uses)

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


ENV_NAMES = {key: "PATHGUIDE_" + key.upper() for key in
             ("bot_token", "pair_code", "device_key", "listen_host", "listen_port", "admin_chat_ids", "accept_mock_events", "offline_after_sec")}


def effective_config(args):
    """The settings the bot will really use: defaults, config.json, .env, then real environment variables."""
    return load_config(Path(args.config), env_file=Path(args.env))


def have_settings(args):
    return Path(args.env).exists() or Path(args.config).exists()


def update_env(path, updates):
    """Set NAME=value lines in a .env file, keeping every other line and every comment as it is."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    pending = dict(updates)
    for i, line in enumerate(lines):
        if "=" in line and not line.lstrip().startswith("#"):
            key = line.split("=", 1)[0].strip().removeprefix("export ").strip()
            if key in pending:
                lines[i] = f"{key}={pending.pop(key)}"
    lines += [f"{key}={value}" for key, value in pending.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def migrate_from_config_json(config_path):
    """Settings in an older alerts/config.json that are worth carrying into .env. Never the public example values."""
    old = read_config(config_path) or {}
    ph = placeholders()
    out = {}
    for key, name in ENV_NAMES.items():
        value = old.get(key)
        if value in (None, "", []) or (key in ("bot_token", "pair_code", "device_key") and is_blank(old, key, ph)):
            continue
        out[name] = ",".join(map(str, value)) if isinstance(value, list) else str(value).lower() if isinstance(value, bool) else str(value)
    return out


# ---- the two files that live outside the repository's own settings
def windows_app_file():
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Pathguide" / "alert-bot.json" if base else None


def write_windows_app(cfg, env):
    target = windows_app_file()
    if target is None:
        return WARN, "this is not Windows, so there is no folder for the desktop app's alert-bot.json"
    url = (env.get("PATHGUIDE_BOT_URL") or "").strip() or f"http://127.0.0.1:{cfg.get('listen_port', 8787)}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"url": url, "deviceKey": cfg.get("device_key", "")}, indent=2) + "\n", encoding="utf-8")
    return OK, f"wrote {target} for the Windows desktop app (it holds the device key: keep it private)"


def windows_app_state(cfg):
    """(mark, text) about the desktop app's alert-bot.json. Keys are compared, never shown. None if not on Windows."""
    target = windows_app_file()
    if target is None:
        return None
    if not target.exists():
        return TODO, "the Windows desktop app does not send alerts yet. Run this command: python tools/pathguide.py setup --windows-app"
    try:
        saved = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return WARN, f"{target} cannot be read. Run this command to write it again: python tools/pathguide.py setup --windows-app"
    if saved.get("deviceKey") == cfg.get("device_key"):
        return OK, "the Windows desktop app's alert-bot.json has the bot's device key"
    return WARN, "the Windows desktop app's alert-bot.json has a DIFFERENT device key, so its alerts would be refused (401). Run this command to copy the key from .env: python tools/pathguide.py setup --windows-app"


def write_firmware_secrets(env, force=False):
    ssid, password = (env.get("PATHGUIDE_WIFI_SSID") or "").strip(), env.get("PATHGUIDE_WIFI_PASSWORD") or ""
    target = FIRMWARE_DIR / "secrets.h"
    if not ssid or not password:
        return WARN, "PATHGUIDE_WIFI_SSID and PATHGUIDE_WIFI_PASSWORD are not both set in .env, so secrets.h was not written"
    if target.exists() and not force:
        return WARN, f"{target.name} already exists and was left alone (add --force to replace it)"
    esc = lambda text: text.replace("\\", "\\\\").replace('"', '\\"')
    target.write_text("// Written by tools/pathguide.py from .env. Git ignores this file so the Wi-Fi password never reaches the repo.\n"
                      "#pragma once\n"
                      f'#define SECRET_WIFI_SSID "{esc(ssid)}"\n'
                      f'#define SECRET_WIFI_PASS "{esc(password)}"\n', encoding="utf-8")
    return OK, f"wrote {target.name} for the firmware (Wi-Fi name and password from .env)"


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
    mode = str(cfg.get("auth_mode", "auto"))
    out.append((OK, f"sign-in mode is {mode}: {SIGN_IN_TEXT.get(mode, '?')}"))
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
        self.auth = None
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
        m = re.search(r"Guardian app sign-in: (\w+)", line)
        if m:
            self.auth = m.group(1).lower()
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
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=timeout) as r:
            body = r.read(65536)
        # In the default sign-in mode this computer needs no sign-in, so a current bot answers 200 with its state
        # (it always has "server_ts" and "me"). Any other 200 is somebody else's program.
        try:
            data = json.loads(body)
        except ValueError:
            return "other"
        return "new" if isinstance(data, dict) and "server_ts" in data and "me" in data else "other"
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

    env_path = Path(args.env)
    if not env_path.exists():
        shutil.copy(ENV_EXAMPLE, env_path)
        say(TODO, f"created {env_path.name} from {ENV_EXAMPLE.name}")
        carried = migrate_from_config_json(Path(args.config))
        if carried:
            update_env(env_path, carried)
            say(OK, f"copied {len(carried)} setting(s) from the older {Path(args.config).name} into {env_path.name}; "
                    f"{env_path.name} now wins and {Path(args.config).name} is left as it was")
    cfg = effective_config(args)
    if is_blank(cfg, "bot_token"):
        token = args.bot_token or getpass.getpass("Paste the bot token from @BotFather (typing is hidden): ").strip()
        if token:
            update_env(env_path, {ENV_NAMES["bot_token"]: token})
    cfg = effective_config(args)
    fresh, filled = ensure_config(cfg)
    if filled:
        update_env(env_path, {ENV_NAMES[k]: fresh[k] for k in filled})
        say(OK, "generated " + " and ".join(filled) + f" (kept in {env_path.name}, which Git ignores; the bot shows the pair code while nobody is paired)")
    cfg = effective_config(args)
    for mark, text in config_findings(cfg):
        say(mark, text)
        ok = ok and mark != TODO
    env = read_env_file(env_path)
    if args.windows_app:
        mark, text = write_windows_app(cfg, env)
        say(mark, text)
        ok = ok and mark != WARN
    if args.firmware:
        mark, text = write_firmware_secrets(env, args.force)
        say(mark, text)
        ok = ok and mark != WARN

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
    bad = 0
    if not have_settings(args):
        say(TODO, f"there is no {Path(args.env).name} yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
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
    app_state = windows_app_state(cfg)
    if app_state:
        say(*app_state)
        bad += app_state[0] == WARN
    say(OK if (FIRMWARE_DIR / "secrets.h").exists() else TODO,
        "firmware secrets.h exists (the band's Wi-Fi)" if (FIRMWARE_DIR / "secrets.h").exists() else "firmware secrets.h is missing. Put the Wi-Fi name and password in .env (PATHGUIDE_WIFI_SSID and PATHGUIDE_WIFI_PASSWORD), then run this command: python tools/pathguide.py setup --firmware")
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
    cfg = effective_config(args)
    if is_blank(cfg, "bot_token"):
        say(TODO, "no bot token yet. Run this command: python tools/pathguide.py setup")
        return 1
    os.environ["PATHGUIDE_ENV_FILE"] = str(Path(args.env).resolve())  # the bot we start reads the same .env
    port = cfg.get("listen_port", 8787)
    if not app_is_built():
        say(TODO, "the guardian app is not built. Run this command: python tools/pathguide.py setup")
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
            if st.auth:
                print(f" Sign-in:       {OK} {st.auth}: {SIGN_IN_TEXT.get(st.auth, '')}")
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


def cmd_fake(args):
    """The simulated wearer in this window, so its keys work: s = SOS, o = offline, b = low battery, h = hazard, q = quit."""
    if not have_settings(args):
        say(TODO, "no settings yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
    port = cfg.get("listen_port", 8787)
    cmd = [sys.executable, "fake_device.py", "--key", cfg.get("device_key", ""), "--url", f"http://127.0.0.1:{port}/event",
           "--interval", str(args.interval)]
    if args.dry_run:
        print("fake dev:", " ".join(cmd[:2]), "--key <device key> --url", cmd[5], "--interval", cmd[7])
        return 0
    if probe(port) != "new":
        say(WARN, f"no current bot is running on port {port}. Run this command in another window first: python tools/pathguide.py start")
        return 1
    return subprocess.call(cmd, cwd=ALERTS)


def cmd_band(args):
    """The real band's telemetry into the bot, in this window (no Windows app needed). Only reads from the band."""
    if not have_settings(args):
        say(TODO, "no settings yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
    env = read_env_file(Path(args.env)) if Path(args.env).exists() else {}
    port = cfg.get("listen_port", 8787)
    base = (env.get("PATHGUIDE_BOT_URL") or "").strip().rstrip("/") or f"http://127.0.0.1:{port}"
    cmd = [sys.executable, "band_bridge.py", "--key", cfg.get("device_key", ""), "--url", base + "/event"]
    if args.ip:
        cmd += ["--ip", args.ip]
    if args.ai:
        cmd += ["--ai"] + (["--ai-url", args.ai_url] if args.ai_url else [])
    if args.dry_run:
        print("band:", " ".join(cmd[:2]), "--key <device key> --url", cmd[5], *cmd[6:])
        return 0
    if base == f"http://127.0.0.1:{port}" and probe(port) != "new":
        say(WARN, f"no current bot is running on port {port}. Run this command in another window first: python tools/pathguide.py start")
        return 1
    say(OK, "reading the band and telling the bot. The band accepts one telemetry client: close the Windows app if it is connected. Ctrl+C stops it.")
    return subprocess.call(cmd, cwd=ALERTS)


def cmd_relay(args):
    """The wearer's phone noise to the band: vibration and an English voice alert together, local network only. Needs no bot and no settings."""
    cmd = [sys.executable, "band_relay.py"]
    if args.make_clips:
        cmd.append("--make-clips")
    elif args.ip:
        cmd += ["--ip", args.ip]
    if args.dry_run:
        print("relay:", " ".join(cmd))
        return 0
    if not args.make_clips:
        say(OK, "the relay listens for the wearer's phone on this PC's network and sends vibration and a voice alert to the band. "
                "The band accepts one client per port: close the Windows app and stop the band command first. Ctrl+C stops it.")
    return subprocess.call(cmd, cwd=ALERTS)


def cmd_send(args):
    if not have_settings(args):
        say(TODO, "no settings yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
    route = json.loads((REPO / "tools" / "mock-route" / "route.json").read_text(encoding="utf-8"))["points"]
    lat, lon = route[3]
    base = {"lat": lat, "lon": lon, "source": "mock"}
    coords = list(getattr(args, "coords", []) or [])
    if args.what == "position":
        if len(coords) != 2 or not (-90 <= coords[0] <= 90 and -180 <= coords[1] <= 180):
            say(WARN, "send position needs a latitude and a longitude. Run this command: python tools/pathguide.py send position 14.61 121.05")
            return 1
        base = {"lat": coords[0], "lon": coords[1], "source": "mock"}
    event = {"sos": {"type": "sos", **base},
             "hazard": {"type": "hazard", "hazard": "obstacle_close", "distance_cm": 90, **base},
             "battery": {"type": "heartbeat", "battery": 15, **base},
             "position": {"type": "heartbeat", **base}}[args.what]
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
    p.add_argument("--env", default=str(ENV_FILE), help="path to the .env file (default: .env in the repository folder)")
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="path to an older config.json, still read if present (default: alerts/config.json)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="check tools, create or complete .env, install and build the app")
    s.add_argument("--bot-token", help="the BotFather token (otherwise you are asked, with hidden typing)")
    s.add_argument("--no-build", action="store_true", help="skip npm install and the app build")
    s.add_argument("--windows-app", action="store_true", help="also write the Windows desktop app's alert-bot.json (bot address and device key)")
    s.add_argument("--firmware", action="store_true", help="also write firmware/pathguide/secrets.h from the Wi-Fi settings in .env")
    s.add_argument("--force", action="store_true", help="with --firmware: replace an existing secrets.h")
    ck = sub.add_parser("check", help="report what is ready and what is running")
    ck.add_argument("--no-network", action="store_true", help="do not ask Telegram whether the bot token works")
    st = sub.add_parser("start", help="start the bot (which serves the app)")
    st.add_argument("--verbose", action="store_true", help="show every line from the phone link and the simulated wearer")
    st.add_argument("--fake-device", action="store_true", help="also run the simulated wearer")
    st.add_argument("--tunnel", action="store_true", help="also open a temporary HTTPS link for a phone (needs cloudflared)")
    st.add_argument("--dry-run", action="store_true", help="show what would run, and change nothing")
    fk = sub.add_parser("fake", help="run the simulated wearer in this window (keys: s o b h q)")
    fk.add_argument("--interval", type=float, default=5, help="seconds between heartbeats (default 5)")
    fk.add_argument("--dry-run", action="store_true", help="show the command, and run nothing")
    bd = sub.add_parser("band", help="connect the real band to the bot in this window (reads only; no Windows app needed)")
    bd.add_argument("--ip", default="", help="the band's IP address (found automatically on the local network if left out)")
    bd.add_argument("--ai", action="store_true", help="also look through the band's camera with the local vision model (off by default; a guess)")
    bd.add_argument("--ai-url", default="", help="with --ai: the vision model's address (default http://127.0.0.1:8085)")
    bd.add_argument("--dry-run", action="store_true", help="show the command, and run nothing")
    rl = sub.add_parser("relay", help="phone noise to the band: vibration and an English voice alert, local network only (needs no bot)")
    rl.add_argument("--ip", default="", help="the band's IP address (found automatically on the local network if left out)")
    rl.add_argument("--make-clips", action="store_true", help="make the English voice clips with the Windows voice, then stop")
    rl.add_argument("--dry-run", action="store_true", help="show the command, and run nothing")
    se = sub.add_parser("send", help="send a demo event to a running bot")
    se.add_argument("what", choices=["sos", "hazard", "battery", "position"])
    se.add_argument("coords", nargs="*", type=float, help="with position: the latitude and the longitude")
    args = p.parse_args(argv)
    return {"setup": cmd_setup, "check": cmd_check, "start": cmd_start, "fake": cmd_fake, "band": cmd_band, "relay": cmd_relay, "send": cmd_send}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
