#!/usr/bin/env python3
"""PathGuide helper: set up, check and start the alert bot, guardian app, native listening app and Windows C# desktop server.

    python tools/pathguide.py setup                       # first time, and after pulling updates (web + native + C# desktop server)
    python tools/pathguide.py setup --android             # also build and install the Android dev app on a USB phone
    python tools/pathguide.py check                       # is everything ready? is the right bot running?
    python tools/pathguide.py start                       # bot + guardian app + Windows C# desktop server (on Windows)
    python tools/pathguide.py start --native              # one command: bot + guardian app + PC noise relay + Expo dev server + C# server
    python tools/pathguide.py start --fake-device --tunnel   # demo: simulated wearer + an HTTPS link for a phone
    python tools/pathguide.py server                      # launch only the Windows C# desktop server (Pathguide.exe)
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
import socket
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
NATIVE = REPO / "native"
SERVER_DIR = REPO / "server" / "Pathguide"
SERVER_PROJ = SERVER_DIR / "Pathguide.csproj"
BADGEV3_DIR = REPO / "server" / "BADGEv3"
SERVER_EXE = SERVER_DIR / "bin" / "x64" / "Debug" / "net8.0-windows10.0.19041.0" / "win-x64" / "Pathguide.exe"
VOICE_BAND = ALERTS / "voice_band"
RELAY_PORT = 8790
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
    out = [(OK if token_ok else TODO, "bot token is set" if token_ok else "bot_token is empty (optional: local-only mode; get a token from @BotFather for Telegram alerts)")]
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
        self.telegram = None      # (True|False|'off', text)
        self.caregivers = None
        self.app = None
        self.auth = None
        self.local_code = None
        self.wearer_code = None
        self.done = threading.Event()   # set when the bot has printed its last start-up line

    def feed(self, line):
        m = re.search(r"Telegram OK: connected as @(\S+)", line)
        if m:
            self.telegram = (True, f"connected as @{m.group(1)} (the bot token works)")
        elif "Telegram: OFF" in line:
            self.telegram = ("off", "off (local-only mode: no bot token set)")
        elif "can't reach Telegram" in line:
            self.telegram = (False, line.split("WARNING: ", 1)[-1])
        m = re.search(r"Local phone sign-in code:\s*(PG-\d+)", line)
        if m:
            self.local_code = m.group(1)
        m = re.search(r"Local wearer code:\s*(\d{6})", line)
        if m:
            self.wearer_code = m.group(1)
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
        if label == "relay":
            if "looking for the band" in line or "no answer from a band" in line:
                key = f"relay-search:{'no answer' in line}"
                if key in self.pointed:
                    return False
                self.pointed.add(key)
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


def run_npm_in(cwd, *args):
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        sys.exit("npm was not found. Install Node.js 20 or newer from nodejs.org, then run this again.")
    say(TODO, f"npm {' '.join(args)} (in {Path(cwd).name}/)")
    return subprocess.run([npm, *args], cwd=cwd).returncode == 0


def run_npm(*args):
    return run_npm_in(MOBILE, *args)


def run_npx_in(cwd, *args):
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        sys.exit("npx was not found. Install Node.js 20 or newer from nodejs.org, then run this again.")
    say(TODO, f"npx {' '.join(args)} (in {Path(cwd).name}/)")
    return subprocess.run([npx, *args], cwd=cwd).returncode == 0


def native_present():
    return (NATIVE / "package.json").is_file()


def native_deps_ready():
    installed = NATIVE / "node_modules" / ".package-lock.json"
    lock = NATIVE / "package-lock.json"
    if not installed.is_file():
        return False
    return not lock.is_file() or lock.stat().st_mtime <= installed.stat().st_mtime + 1


def native_android_ready():
    return (NATIVE / "android" / "app" / "build.gradle").is_file()


def native_apk_path():
    return NATIVE / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"


def relay_clips_ready():
    return (VOICE_BAND / "crowd.wav").is_file() and (VOICE_BAND / "spike.wav").is_file()


def is_private_ipv4(ip):
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return False
    a, b, c, d = (int(p) for p in parts)
    return all(0 <= n <= 255 for n in (a, b, c, d)) and (a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168))


def local_private_ip():
    """This PC's active private IPv4 address for the phone relay, or '' if unavailable."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
            if is_private_ipv4(ip):
                return ip
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if is_private_ipv4(ip):
                return ip
    except OSError:
        pass
    return ""


def probe_relay(port=RELAY_PORT, timeout=2):
    """Returns {'band': bool, 'audio': bool} if the noise relay is listening, else None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
            data = json.loads(r.read(4096))
        if isinstance(data, dict) and "band" in data and "audio" in data:
            return data
    except (OSError, ValueError):
        pass
    return None


def print_expo_qr(url):
    """Print a terminal QR code using Expo CLI's bundled QR module (best effort; never fails startup)."""
    node = shutil.which("node")
    qr_mod = NATIVE / "node_modules" / "expo" / "node_modules" / "@expo" / "cli" / "build" / "src" / "utils" / "qr.js"
    if not node or not qr_mod.is_file():
        return False
    code = "const { printQRCode } = require(process.argv[1]); printQRCode(process.argv[2]).print();"
    res = subprocess.run([node, "-e", code, str(qr_mod), url], cwd=NATIVE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode == 0 and res.stdout.strip():
        print(res.stdout, end="", flush=True)
        return True
    return False


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def expo_whoami():
    """Return the signed-in Expo CLI username, or '' if not signed in or unavailable."""
    if not native_deps_ready():
        return ""
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        return ""
    try:
        res = subprocess.run([npx, "expo", "whoami"], cwd=NATIVE, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    if res.returncode != 0:
        return ""
    lines = [ln.strip() for ln in ANSI_RE.sub("", res.stdout or "").splitlines() if ln.strip()]
    user = lines[-1] if lines else ""
    return "" if not user or user.lower().startswith("not logged in") else user


def setup_expo_account(action=None, interactive=None):
    """Check Expo CLI sign-in and optionally log in or register (for Expo Go on iPhone/Android).

    action: None (check and prompt if interactive), 'login', 'register', or 'skip'.
    """
    if not native_deps_ready() or action == "skip":
        return True
    user = expo_whoami()
    if user and action not in ("login", "register"):
        say(OK, f"Expo CLI signed in as {user} (use the same account in Expo Go on your phone, or sign out on both)")
        return True
    if interactive is None:
        interactive = sys.stdin.isatty()
    choice = action
    if choice is None:
        if not interactive:
            say(TODO, "Expo CLI is not signed in (needed if Expo Go on your phone is signed into an Expo account). "
                      "Run this command: python tools/pathguide.py setup --expo-login")
            return True
        say(TODO, "Expo CLI is not signed in. If Expo Go on your phone is signed into an Expo account, "
                  "sign into the same account here (or sign out in Expo Go).")
        try:
            ans = input("Expo account — [l] login, [r] register new account, [s] skip (default: s): ").strip().lower()
        except EOFError:
            ans = "s"
        choice = {"l": "login", "login": "login", "r": "register", "register": "register"}.get(ans, "skip")
    if choice == "register":
        ok = run_npx_in(NATIVE, "expo", "register")
        if ok:
            if interactive:
                try:
                    input("Finish creating your Expo account in the browser, then press Enter to sign in to Expo CLI... ")
                except EOFError:
                    pass
            ok = run_npx_in(NATIVE, "expo", "login")
        else:
            say(WARN, "could not open the Expo sign-up page. Create an account at https://expo.dev/signup, "
                      "then run this command: python tools/pathguide.py setup --expo-login")
            return False
    elif choice == "login":
        ok = run_npx_in(NATIVE, "expo", "login")
    else:
        say(TODO, "skipped Expo CLI sign-in. To sign in later, run this command: python tools/pathguide.py setup --expo-login")
        return True
    user = expo_whoami() if ok else ""
    if user:
        say(OK, f"Expo CLI signed in as {user}")
        return True
    say(WARN, "Expo CLI is still not signed in. Run this command: python tools/pathguide.py setup --expo-login")
    return False


def setup_native(build_android=False, expo_action=None):
    """Install native/ dependencies, make the relay's English voice clips, prebuild Android, and check Expo sign-in."""
    if not native_present():
        return True
    ok = True
    if not native_deps_ready():
        ok = run_npm_in(NATIVE, "install") and ok
    say(OK if native_deps_ready() else WARN,
        "the native listening app's packages are installed" if native_deps_ready() else "the native listening app's packages could not be installed")
    if not relay_clips_ready() and os.name == "nt":
        say(TODO, "making English voice clips for the band relay (alerts/voice_band/)")
        subprocess.run([sys.executable, "band_relay.py", "--make-clips"], cwd=ALERTS)
    say(OK if relay_clips_ready() else TODO,
        "relay English voice clips are ready (alerts/voice_band/)" if relay_clips_ready() else
        "relay English voice clips are missing (chime fallback will play). Run this command: python tools/pathguide.py relay --make-clips")
    if native_deps_ready() and not native_android_ready():
        ok = run_npx_in(NATIVE, "expo", "prebuild", "--platform", "android", "--no-install") and ok
    say(OK if native_android_ready() else WARN,
        "the native Android project is prebuilt (native/android/)" if native_android_ready() else "the native Android project is not prebuilt")
    if build_android and native_deps_ready():
        say(TODO, "building and installing the Android development app (needs Android SDK + USB phone or emulator)")
        ok = run_npm_in(NATIVE, "run", "android") and ok
    elif native_apk_path().is_file():
        say(OK, f"Android debug APK exists ({native_apk_path().relative_to(REPO)})")
    else:
        say(TODO, "to build and install the Android phone app over USB, run this command: python tools/pathguide.py setup --android")
    if native_deps_ready():
        ok = setup_expo_account(action=expo_action) and ok
    return ok


def node_ok():
    node = shutil.which("node")
    if not node:
        return False, "Node.js is not installed (needed to build the app): nodejs.org, version 20 or newer"
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major = int(re.match(r"v(\d+)", version).group(1)) if re.match(r"v(\d+)", version) else 0
    return major >= 20, f"Node.js {version}" + ("" if major >= 20 else " is too old: version 20 or newer is needed")


def server_present():
    return SERVER_PROJ.is_file()


def dotnet_ok():
    if os.name != "nt":
        return False, "Windows C# desktop server runs on Windows x64 only"
    dotnet = shutil.which("dotnet")
    if not dotnet:
        return False, ".NET SDK 8.0 or newer is not installed (needed to build the Windows C# desktop server): dotnet.microsoft.com/download/dotnet/8.0"
    try:
        res = subprocess.run([dotnet, "--list-sdks"], capture_output=True, text=True, timeout=15)
        versions = re.findall(r"^(\d+\.\d+\.\d+[^\s]*)", res.stdout or "", re.M)
        if not versions:
            ver = subprocess.run([dotnet, "--version"], capture_output=True, text=True, timeout=15).stdout.strip()
            versions = [ver] if ver else []
    except (OSError, subprocess.SubprocessError):
        return False, "dotnet was found but failed to report its SDK version"
    best = max(versions, key=lambda v: tuple(int(p) for p in re.findall(r"\d+", v)[:3])) if versions else ""
    major = int(best.split(".")[0]) if best and best.split(".")[0].isdigit() else 0
    return major >= 8, (f".NET SDK {best} (builds the Windows C# desktop server)" if major >= 8 else
                        f".NET SDK {best or 'unknown'} is too old: .NET SDK 8.0 or newer is needed (dotnet.microsoft.com/download/dotnet/8.0)")


def server_is_built():
    return SERVER_EXE.is_file()


def server_source_paths():
    if not SERVER_DIR.exists():
        return []
    top_files = [p for p in SERVER_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".cs", ".xaml", ".csproj", ".manifest")]
    return top_files + [SERVER_DIR / "Assets", BADGEV3_DIR]


def server_is_stale():
    if not server_is_built():
        return True
    return newest_mtime(server_source_paths()) > SERVER_EXE.stat().st_mtime


def server_runtime_models_ready():
    """Return (runtime_ok, models_ok) for llama-server.exe and SmolVLM GGUF models."""
    roots = [SERVER_EXE.parent, BADGEV3_DIR, REPO / "Pathguide" / "win-x64"]
    runtime_ok = any((r / "Runtime" / "llama.cpp-vulkan" / "llama-server.exe").is_file() for r in roots)
    models_ok = any((r / "Models").is_dir() and any((r / "Models").glob("*.gguf")) for r in roots)
    return runtime_ok, models_ok


def build_windows_server():
    dotnet = shutil.which("dotnet")
    if not dotnet:
        say(WARN, ".NET SDK was not found. Install .NET 8.0 SDK or newer from dotnet.microsoft.com/download/dotnet/8.0, then run setup again.")
        return False
    say(TODO, "dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64")
    return subprocess.run([dotnet, "build", str(SERVER_PROJ), "-p:Platform=x64"], cwd=REPO).returncode == 0


def setup_windows_server(cfg, env):
    """Ensure alert-bot.json matches .env, check .NET SDK, build Pathguide.exe when stale, and check AI runtime/models."""
    if os.name != "nt" or not server_present():
        return True
    ok = True
    state = windows_app_state(cfg)
    if state is None or state[0] != OK:
        mark, text = write_windows_app(cfg, env)
        say(mark, text)
        ok = ok and mark != WARN
    good, text = dotnet_ok()
    if not good:
        say(WARN, text)
        return False
    if server_is_stale():
        ok = build_windows_server() and ok
    built_ok = server_is_built() and not server_is_stale()
    say(OK if built_ok else WARN,
        "the Windows C# desktop server is built and up to date (Pathguide.exe)" if built_ok else
        "the Windows C# desktop server could not be built")
    rt_ok, mdl_ok = server_runtime_models_ready()
    if rt_ok and mdl_ok:
        say(OK, "local AI runtime and SmolVLM models are ready (llama-server.exe + GGUF)")
    else:
        missing = " and ".join([name for flag, name in ((rt_ok, "Runtime/"), (mdl_ok, "Models/")) if not flag])
        say(TODO, f"local AI {missing} not found in server/BADGEv3/ or Pathguide/win-x64/ (the desktop window opens, but SmolVLM AI needs those files copied from the team's Pathguide build)")
    return ok and built_ok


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
    want_server = os.name == "nt" and server_present() and not getattr(args, "no_server", False)
    if want_server:
        dn_ok, dn_text = dotnet_ok()
        say(OK if dn_ok else (TODO if args.no_build else WARN), dn_text)
        if not args.no_build:
            ok = ok and dn_ok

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
    want_tg = bool(args.bot_token or getattr(args, "telegram", False))
    if getattr(args, "no_telegram", False) and not is_blank(cfg, "bot_token"):
        update_env(env_path, {ENV_NAMES["bot_token"]: ""})
        say(OK, f"cleared PATHGUIDE_BOT_TOKEN in {env_path.name} (local-only mode; Telegram disabled)")
    elif is_blank(cfg, "bot_token") and not getattr(args, "no_telegram", False):
        token = args.bot_token or ""
        if not token and sys.stdin.isatty():
            if not want_tg:
                try:
                    ans = input("Enable optional Telegram caregiver bot? [y] yes, [n] no — local-only mode (default: n): ").strip().lower()
                except EOFError:
                    ans = "n"
                want_tg = ans in ("y", "yes")
            if want_tg:
                token = getpass.getpass("Paste the Telegram bot token from @BotFather (typing is hidden): ").strip()
        if token:
            update_env(env_path, {ENV_NAMES["bot_token"]: token})
        else:
            say(TODO, "Telegram skipped (local-only mode). To add Telegram later, run this command: python tools/pathguide.py setup --telegram")
    elif want_tg and not is_blank(cfg, "bot_token"):
        token = args.bot_token or (
            getpass.getpass("Paste the new Telegram bot token from @BotFather (typing is hidden): ").strip()
            if sys.stdin.isatty() else ""
        )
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
    env = read_env_file(env_path)
    if args.windows_app:
        mark, text = write_windows_app(cfg, env)
        say(mark, text)
        ok = ok and mark != WARN
    if args.firmware:
        mark, text = write_firmware_secrets(env, args.force)
        say(mark, text)
        ok = ok and mark != WARN

    expo_action = ("register" if getattr(args, "expo_register", False) else
                   "login" if getattr(args, "expo_login", False) else
                   "skip" if getattr(args, "no_expo_login", False) else None)
    if good and not args.no_build:
        installed = MOBILE / "node_modules" / ".package-lock.json"  # npm rewrites this file on every install
        if not installed.is_file() or (MOBILE / "package-lock.json").stat().st_mtime > installed.stat().st_mtime + 1:
            ok = run_npm("install") and ok
        if app_is_stale():
            ok = run_npm("run", "build") and ok
        say(OK if app_is_built() and not app_is_stale() else WARN, "the guardian app is built and up to date" if app_is_built() and not app_is_stale() else "the guardian app is not built")
        if not getattr(args, "no_native", False):
            ok = setup_native(build_android=getattr(args, "android", False), expo_action=expo_action) and ok
    elif good and expo_action in ("login", "register") and native_present():
        if native_deps_ready():
            ok = setup_expo_account(action=expo_action) and ok
        else:
            say(TODO, "the native listening app is not installed yet. Run this command: python tools/pathguide.py setup")
            ok = False
    if want_server and not args.no_build:
        ok = setup_windows_server(cfg, env) and ok

    state = probe(cfg.get("listen_port", 8787))
    if state == "old":
        say(WARN, "an OLD bot is still running on this port and must be restarted\n      " + STOP_HINT.format(port=cfg.get("listen_port", 8787)))
    print()
    if ok:
        if native_present():
            print("Next (bot + C# desktop server + Expo Go):         python tools/pathguide.py start --native")
            if native_apk_path().is_file():
                print("Next (Android dev build APK — background mode):   python tools/pathguide.py start --native --dev-client")
            else:
                print("Next (Android USB dev build — background mode):   python tools/pathguide.py setup --android")
            print("Next (bot + web app + C# desktop server):         python tools/pathguide.py start")
            if os.name == "nt" and server_present():
                print("Next (Windows C# desktop server only):            python tools/pathguide.py server")
        else:
            print("Next: python tools/pathguide.py start")
    else:
        print("Fix the items marked [ !! ] or [ .. ], then run this again.")
    return 0 if ok else 1


def cmd_check(args):
    bad = 0
    if not have_settings(args):
        say(TODO, f"there is no {Path(args.env).name} yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
    for mark, text in config_findings(cfg):
        say(mark, text)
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
    if os.name == "nt" and server_present():
        dn_ok, dn_text = dotnet_ok()
        say(OK if dn_ok else TODO, dn_text)
        srv_built = server_is_built()
        say(OK if srv_built and not server_is_stale() else TODO,
            "the Windows C# desktop server is built and up to date (Pathguide.exe)" if srv_built and not server_is_stale() else
            "the Windows C# desktop server is missing or older than its source. Run this command: python tools/pathguide.py setup")
        rt_ok, mdl_ok = server_runtime_models_ready()
        say(OK if (rt_ok and mdl_ok) else TODO,
            "local AI runtime and SmolVLM models are ready (llama-server.exe + GGUF)" if (rt_ok and mdl_ok) else
            "local AI Runtime/ or Models/ not found in server/BADGEv3/ or Pathguide/win-x64/ (copy from the team's Pathguide build for SmolVLM)")
    say(OK if (FIRMWARE_DIR / "secrets.h").exists() else TODO,
        "firmware secrets.h exists (the band's Wi-Fi)" if (FIRMWARE_DIR / "secrets.h").exists() else "firmware secrets.h is missing. Put the Wi-Fi name and password in .env (PATHGUIDE_WIFI_SSID and PATHGUIDE_WIFI_PASSWORD), then run this command: python tools/pathguide.py setup --firmware")
    say(OK if shutil.which("cloudflared") else TODO, "cloudflared is installed (for a phone link)" if shutil.which("cloudflared") else "cloudflared is not installed (only needed for --tunnel)")
    if native_present():
        say(OK if native_deps_ready() else TODO,
            "native listening app packages are installed (native/)" if native_deps_ready() else "native listening app packages are missing. Run this command: python tools/pathguide.py setup")
        say(OK if relay_clips_ready() else TODO,
            "relay English voice clips are ready (alerts/voice_band/)" if relay_clips_ready() else "relay English voice clips are missing. Run this command: python tools/pathguide.py relay --make-clips")
        say(OK if native_android_ready() else TODO,
            "native Android project is prebuilt (native/android/)" if native_android_ready() else "native Android project is not prebuilt. Run this command: python tools/pathguide.py setup")
        if native_apk_path().is_file():
            say(OK, f"Android debug APK is built ({native_apk_path().relative_to(REPO)})")
        else:
            say(TODO, "Android debug APK is not built yet. Connect an Android phone by USB and run this command: python tools/pathguide.py setup --android")
        if args.no_network:
            say(TODO, "Expo CLI sign-in not checked (--no-network)")
        elif native_deps_ready():
            expo_user = expo_whoami()
            if expo_user:
                say(OK, f"Expo CLI signed in as {expo_user} (match this account in Expo Go, or sign out on both)")
            else:
                say(TODO, "Expo CLI is not signed in (needed if Expo Go on your phone is signed in). Run this command: python tools/pathguide.py setup --expo-login")
        relay = probe_relay()
        pc_ip = local_private_ip()
        if relay is not None:
            say(OK, f"PC noise relay is running on port {RELAY_PORT} (band={'connected' if relay.get('band') else 'disconnected'}, audio={'connected' if relay.get('audio') else 'disconnected'})")
        else:
            addr = f"{pc_ip}:{RELAY_PORT}" if pc_ip else f"<PC Wi-Fi IP>:{RELAY_PORT}"
            say(TODO, f"PC noise relay is not running yet (phone address when started: {addr}). Run this command: python tools/pathguide.py start --native")
    return 1 if bad else 0


class Children:
    """Child processes that are stopped together when this program ends."""

    def __init__(self):
        self.procs = []

    def start(self, label, cmd, cwd, on_line=None, report=None, extra_env=None):
        env = {**os.environ, "PYTHONUNBUFFERED": "1", **(extra_env or {})}
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", env=env)
        self.procs.append((label, proc))

        def pump():
            prefix = f"[{label}] "
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    if line.startswith(prefix):
                        line = line[len(prefix):]
                    if report is None or report.show(label, line):
                        print(f"[{label}] {line}", flush=True)
                    if report is not None and (advice := report.hint(line)):
                        print(f"[hint] {advice}", flush=True)
                    if on_line:
                        on_line(line)
        threading.Thread(target=pump, daemon=True).start()
        return proc

    def stop(self):
        for label, proc in self.procs:
            if proc.poll() is None:
                if os.name == "nt" and label == "server":
                    # Graceful tree close lets WinUI's Closed handler stop child llama-server.exe cleanly
                    subprocess.run(["taskkill", "/T", "/PID", str(proc.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    proc.terminate()
        deadline = time.time() + 5
        for label, proc in self.procs:
            try:
                proc.wait(timeout=max(0.1, deadline - time.time()))
            except subprocess.TimeoutExpired:
                if os.name == "nt" and label == "server":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    proc.kill()


def cmd_start(args):
    if not have_settings(args):
        say(TODO, "no settings yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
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
    want_native = getattr(args, "native", False)
    want_dev_client = getattr(args, "dev_client", False)
    want_explicit_relay = getattr(args, "relay", False)
    want_relay = want_explicit_relay or want_native
    band_ip = (getattr(args, "band_ip", "") or "").strip()
    want_fake_band = want_relay and not band_ip and (getattr(args, "fake_band", False) or args.fake_device)
    fake_band_cmd = [sys.executable, "fake_band.py"] if want_fake_band else None
    relay_ip = "127.0.0.1" if want_fake_band else band_ip
    npm = (shutil.which("npm") or shutil.which("npm.cmd")) if want_native else None
    native_cmd = ([npm, "run", "start:dev"] if want_dev_client else [npm, "start"]) if (want_native and npm and native_present()) else None
    want_server = os.name == "nt" and server_present() and not getattr(args, "no_server", False)
    server_cmd = [str(SERVER_EXE)] if (want_server and server_is_built()) else None
    # When Pathguide.exe is running for a real band without explicit standalone relay/band-ip/fake-band,
    # Pathguide.exe owns BOTH the ESP32-S3 band ports (10000/10001) and the phone noise relay (port 8790).
    server_owns_relay = bool(server_cmd) and want_relay and not want_explicit_relay and not want_fake_band and not band_ip
    relay_cmd = [sys.executable, "band_relay.py"] + (["--ip", relay_ip] if relay_ip else []) if (want_relay and not server_owns_relay) else None
    lan_bot = want_native and cfg.get("auth_mode", "auto") != "off" and cfg.get("listen_host", "127.0.0.1") in ("127.0.0.1", "localhost")
    bot_env = {}
    if lan_bot:
        bot_env["PATHGUIDE_LISTEN_HOST"] = "0.0.0.0"
    if getattr(args, "no_telegram", False):
        bot_env["PATHGUIDE_BOT_TOKEN"] = ""
    if want_native:
        bot_env["PATHGUIDE_PRINT_LOCAL_CODE"] = "1"
    bot_env = bot_env or None
    if args.dry_run:
        print("bot:     ", " ".join(bot_cmd), "(in alerts/, LAN 0.0.0.0)" if (state == "none" and lan_bot) else "(in alerts/)" if state == "none" else "(already running, not started)")
        if args.fake_device:
            print("fake dev:", " ".join(fake_cmd[:2]), "--key <device key> ...")
        if args.tunnel:
            print("tunnel:  ", " ".join(tunnel_cmd) if tunnel_cmd else "cloudflared not found")
        if want_fake_band:
            print("fake bnd:", " ".join(fake_band_cmd), "(in alerts/)")
        if want_relay:
            if server_owns_relay:
                print(f"relay:    built into Pathguide.exe on port {RELAY_PORT} (single ESP32 band owner)")
            else:
                print("relay:   ", " ".join(relay_cmd), "(in alerts/)")
        if want_native:
            print("native:  ", " ".join(native_cmd) + " (in native/)" if native_cmd else "native/ or npm not ready")
        if want_server:
            print("server:  ", str(SERVER_EXE.relative_to(REPO)) if server_cmd else "Pathguide.exe not built yet (Run this command: python tools/pathguide.py setup)")
        return 0
    if args.tunnel and not tunnel:
        say(WARN, "cloudflared is not installed, so no phone link. Install it, or leave out --tunnel.")
    if want_native and not native_deps_ready():
        say(TODO, "the native listening app is not set up yet. Run this command: python tools/pathguide.py setup")
        return 1
    if want_server and not server_cmd:
        say(TODO, "the Windows C# desktop server is not built yet; starting without it. Run this command: python tools/pathguide.py setup")

    kids = Children()
    urls = []
    report = Reporter(verbose=args.verbose)
    try:
        if state == "none":
            bot = kids.start("bot", bot_cmd, ALERTS, on_line=report.status.feed, report=report, extra_env=bot_env)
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
        if fake_band_cmd:
            kids.start("fake-band", fake_band_cmd, ALERTS, report=report)
            time.sleep(0.4)  # let fake_band bind TCP 10000/10001 before relay connects
        if relay_cmd:
            if probe_relay() is not None:
                say(OK, f"PC noise relay is already running on port {RELAY_PORT}")
            else:
                kids.start("relay", relay_cmd, ALERTS, report=report)
        pc_ip = local_private_ip() if (want_relay or want_native) else ""
        if native_cmd:
            native_env = {
                "EXPO_PUBLIC_RELAY_PORT": str(RELAY_PORT),
                "EXPO_PUBLIC_GUARDIAN_PORT": str(port),
                **({"EXPO_PUBLIC_PC_IP": pc_ip} if pc_ip else {}),
            }
            kids.start("native", native_cmd, NATIVE, report=report, extra_env=native_env)
        if server_cmd:
            server_env = {
                "PATHGUIDE_BOT_URL": f"http://127.0.0.1:{port}",
                "PATHGUIDE_DEVICE_KEY": cfg.get("device_key", ""),
                "PATHGUIDE_RELAY_PORT": str(RELAY_PORT),
                **({"PATHGUIDE_DISABLE_NOISE_RELAY": "1"} if relay_cmd else {}),
            }
            kids.start("server", server_cmd, SERVER_EXE.parent, report=report, extra_env=server_env)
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
            elif st.telegram[0] == "off":
                print(f" Telegram:      {TODO} {st.telegram[1]}")
            else:
                print(f" Telegram:      {OK if st.telegram[0] else WARN} {st.telegram[1]}")
            if st.caregivers is not None and (st.telegram is None or st.telegram[0] != "off"):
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
        if want_native and pc_ip and (lan_bot or cfg.get("listen_host") not in ("127.0.0.1", "localhost")):
            print(f" Guardian on phone: http://{pc_ip}:{port}/   (auto-filled in the app's Guardian tab)")
        if st.local_code:
            print(f" Phone app code:    {st.local_code}   (valid 10 min; type into the Guardian tab on your phone)")
        if st.wearer_code:
            print(f" Wearer setup code: {st.wearer_code}   (valid 10 min; enter in Wearer setup on the phone)")
        if want_relay:
            addr = f"{pc_ip}:{RELAY_PORT}" if pc_ip else f"<PC Wi-Fi IP>:{RELAY_PORT}"
            print(f" Phone relay URL:   {addr}   (auto-filled in the phone app; editable)")
            if want_fake_band:
                print(" Band mode:         [SIMULATED BAND] local fake band on 127.0.0.1 (no real band)")
        if server_cmd:
            if server_owns_relay:
                print(f" Desktop server:    {OK} Pathguide.exe launched (SmolVLM AI + Response Log + BotNotifier + Phone Relay :{RELAY_PORT})")
                print(" Single band owner: click Connect ESP32 in Pathguide.exe — all AI, voice, phone noise & Guardian alerts share it")
            else:
                print(f" Desktop server:    {OK} Pathguide.exe launched (SmolVLM AI + Response Log + BotNotifier)")
                if want_relay and not want_fake_band:
                    print(" Band port note:    standalone band_relay.py owns port 8790; ESP32 accepts one client per port")
        expo_url = ""
        if want_native:
            if want_dev_client:
                metro = f"http://{pc_ip}:8081" if pc_ip else "http://<PC Wi-Fi IP>:8081"
                print(f" Android dev build: {metro}   (open the installed PathGuide Android app)")
            else:
                expo_url = f"exp://{pc_ip}:8081" if pc_ip else "exp://<PC Wi-Fi IP>:8081"
                print(f" Expo Go (phone):   {expo_url}   (scan the QR code below with iPhone Camera or Android Expo Go)")
                print(" Expo account tip:  if Expo Go asks you to sign in on PC, run this command: python tools/pathguide.py setup --expo-login")
        if st.local_code:
            print(f" Phone sign-in:     type {st.local_code} into the Guardian tab (for a new code later, run this command: python tools/pathguide.py code)")
        elif not (st.telegram and st.telegram[0] == "off"):
            print(" Then, in Telegram, send /appcode to your bot and type the 4 digits.")
        print(" Demo events:       python tools/pathguide.py send sos|hazard|battery")
        print(" Stop everything:   Ctrl+C")
        print("=" * 64)
        if want_native and not want_dev_client and pc_ip:
            print(f"\nScan with iPhone Camera or Android Expo Go -> {expo_url}\n")
            print_expo_qr(expo_url)
        while all(p.poll() is None for label, p in kids.procs if label not in ("fake", "fake-band", "relay", "native", "server")):
            time.sleep(1)
        say(WARN, "a process stopped; shutting down")
    except KeyboardInterrupt:
        print()
        say(OK, "stopping")
    finally:
        kids.stop()
    return 0


def cmd_server(args):
    """Build (if needed) and launch only the Windows C# desktop server (Pathguide.exe)."""
    if os.name != "nt":
        say(WARN, "the Windows C# desktop server runs on Windows x64 only")
        return 1
    if not server_present():
        say(WARN, f"{SERVER_PROJ.relative_to(REPO)} was not found")
        return 1
    if args.dry_run:
        if args.build or server_is_stale():
            print("build:   dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64")
        print("server: ", str(SERVER_EXE.relative_to(REPO)))
        return 0
    if args.build or server_is_stale():
        good, text = dotnet_ok()
        if not good:
            say(WARN, text)
            return 1
        if not build_windows_server():
            return 1
    if not server_is_built():
        say(WARN, "Pathguide.exe was not found after build. Run this command: python tools/pathguide.py setup")
        return 1
    say(OK, f"launching {SERVER_EXE.relative_to(REPO)} (close the window or press Ctrl+C to stop)")
    kids = Children()
    try:
        proc = kids.start("server", [str(SERVER_EXE)], SERVER_EXE.parent)
        return proc.wait()
    except KeyboardInterrupt:
        print()
        say(OK, "stopping")
        return 0
    finally:
        kids.stop()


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


def cmd_code(args):
    """Generate a phone Guardian sign-in code (PG-XXXX) or 6-digit Wearer setup code directly from this PC (no Telegram needed)."""
    if not have_settings(args):
        say(TODO, "no settings yet. Run this command: python tools/pathguide.py setup")
        return 1
    cfg = effective_config(args)
    port = cfg.get("listen_port", 8787)
    if probe(port) != "new":
        say(WARN, f"no current bot is running on port {port}. Run this command in another window first: python tools/pathguide.py start --native")
        return 1
    path = "/api/admin/wearer-code" if getattr(args, "wearer", False) else "/api/admin/app-code"
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        say(WARN, f"the server refused it ({e.code}): {e.read()[:200].decode(errors='replace')}")
        return 1
    except OSError as e:
        say(WARN, f"cannot reach the server: {e}")
        return 1
    if getattr(args, "wearer", False):
        say(OK, f"Wearer setup code: {data.get('code')}   (valid 10 min; enter in Wearer setup on the phone)")
    else:
        say(OK, f"Guardian phone sign-in code: {data.get('code')}   (valid 10 min; type into the Guardian tab on your phone)")
    return 0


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
    s = sub.add_parser("setup", help="check tools, create or complete .env, install and build the web, native and C# desktop apps")
    s.add_argument("--bot-token", help="optional BotFather token for Telegram alerts (default: local-only mode without Telegram)")
    s.add_argument("--telegram", action="store_true", help="set or update the optional Telegram BotFather token")
    s.add_argument("--no-telegram", action="store_true", help="skip the optional Telegram prompt (default: local-only mode)")
    s.add_argument("--no-build", action="store_true", help="skip npm install, dotnet build, and the web, native and desktop app builds")
    s.add_argument("--no-native", action="store_true", help="skip native/ packages, voice clips and Android prebuild")
    s.add_argument("--no-server", action="store_true", help="skip building the Windows C# desktop server (Pathguide.exe)")
    s.add_argument("--android", action="store_true", help="also build and install the Android development app onto a USB phone or emulator")
    s.add_argument("--expo-login", action="store_true", help="sign in to Expo CLI in your browser (needed if Expo Go on your phone is signed in)")
    s.add_argument("--expo-register", action="store_true", help="open Expo account sign-up in your browser, then sign in to Expo CLI")
    s.add_argument("--no-expo-login", action="store_true", help="skip the Expo account sign-in prompt")
    s.add_argument("--windows-app", action="store_true", help="also write the Windows desktop app's alert-bot.json (bot address and device key)")
    s.add_argument("--firmware", action="store_true", help="also write firmware/pathguide/secrets.h from the Wi-Fi settings in .env")
    s.add_argument("--force", action="store_true", help="with --firmware: replace an existing secrets.h")
    ck = sub.add_parser("check", help="report what is ready and what is running")
    ck.add_argument("--no-network", action="store_true", help="do not ask Telegram whether the bot token works")
    st = sub.add_parser("start", help="start the bot (guardian app), Windows C# desktop server, and optionally the native relay and dev server")
    st.add_argument("--verbose", action="store_true", help="show every line from the phone link, relay, native server and simulated wearer")
    st.add_argument("--fake-device", action="store_true", help="also run the simulated wearer")
    st.add_argument("--tunnel", action="store_true", help="also open a temporary HTTPS link for a phone (needs cloudflared)")
    st.add_argument("--relay", action="store_true", help="also start the local PC noise relay for the native listening app (port 8790)")
    st.add_argument("--native", action="store_true", help="also start the PC noise relay and Expo Go dev server (prints QR code for iPhone/Android)")
    st.add_argument("--no-server", action="store_true", help="do not launch the Windows C# desktop server (Pathguide.exe)")
    st.add_argument("--fake-band", action="store_true", help="with --relay or --native: simulate the ESP32 band locally when you have no band on hand")
    st.add_argument("--dev-client", action="store_true", help="with --native: run Expo in custom dev-client mode for the installed Android APK")
    st.add_argument("--band-ip", default="", help="with --relay or --native: the band's IP address (found automatically if left out)")
    st.add_argument("--no-telegram", action="store_true", help="start in local-only mode without connecting to Telegram (even if .env has a token)")
    st.add_argument("--dry-run", action="store_true", help="show what would run, and change nothing")
    sv = sub.add_parser("server", help="build (if needed) and launch only the Windows C# desktop server (Pathguide.exe)")
    sv.add_argument("--build", action="store_true", help="force a dotnet build before launching")
    sv.add_argument("--dry-run", action="store_true", help="show the command, and run nothing")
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
    cd = sub.add_parser("code", help="generate a Guardian phone sign-in code (PG-XXXX) or Wearer setup code without Telegram")
    cd.add_argument("--wearer", action="store_true", help="generate a 6-digit Wearer setup code instead of a PG-XXXX Guardian sign-in code")
    args = p.parse_args(argv)
    return {"setup": cmd_setup, "check": cmd_check, "start": cmd_start, "server": cmd_server, "fake": cmd_fake, "band": cmd_band, "relay": cmd_relay, "send": cmd_send, "code": cmd_code}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
