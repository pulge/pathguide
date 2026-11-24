"""Settings. Later sources win: defaults, then config.json, then the .env file, then real environment variables.

Every setting can be given as an environment variable named PATHGUIDE_ plus the setting in capitals, for example
PATHGUIDE_BOT_TOKEN or PATHGUIDE_ACCEPT_MOCK_EVENTS=false. A blank value means "not set", so a blank line in
.env never wipes out a value from another source. The same names work in a .env file, in a cloud host's settings
page, and in a Docker file. Comments in .env must be on their own line.
"""

import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENV_FILE = REPO / ".env"

# The public example values in config.example.json. Using them as they are gives no protection.
PLACEHOLDERS = {"pair_code": "482193", "device_key": "change-this-to-a-long-random-string"}

DEFAULTS = {
    "bot_token": "",            # from @BotFather
    "pair_code": "",            # caregivers send /start <pair_code>
    "device_key": "",           # shared secret the server/ESP32 sends as X-Device-Key
    "listen_host": "127.0.0.1", # use 0.0.0.0 only if the ESP32 posts directly
    "listen_port": 8787,
    "telegram_api": "https://api.telegram.org",
    "poll_timeout_sec": 25,
    "offline_after_sec": 90,    # no event for this long -> "device offline" alert
    "sos_repeat_sec": 120,      # re-send an unacknowledged SOS this often
    "sos_max_repeats": 5,
    "live_period_sec": 3600,    # /track live-location duration
    "low_battery_pct": 20,
    "hazard_repeat_sec": 60,    # same hazard kind is sent to caregivers at most this often
    "admin_chat_ids": [],        # Telegram chat ids that are admins besides the first caregiver who paired
    "voice_dir": "voice",               # voice clips for the wearer's guided setup (tools/make_voice_prompts.py makes them)
    "route_learning": True,             # the owner's route learning switch starts on; nothing is recorded until the wearer says yes
    "routes_file": "routes.json",       # familiar routes: walks as grid cells and days, never a trail (gitignored)
    "settings_file": "settings.json",  # settings changed on the admin page (gitignored)
    "auth_mode": "auto",        # who must sign in: "auto" (not this computer), "always" (everyone), "off" (nobody; this computer only)
    "accept_mock_events": True,  # set false for real use: events marked source "mock" (fake device, tests) are refused
    "guardians_file": "guardians.json",  # signed-in guardian phones (hashes only), next to caregivers.json
    "app_dir": "../mobile/dist",  # built guardian app served at /, relative to alerts/ (empty = off)
    "watchdog_interval_sec": 2, # how often the offline / SOS-reminder checks run
    "data_file": "caregivers.json",
}

AUTH_MODES = ("auto", "always", "open", "off")
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
TRUE, FALSE = {"1", "true", "yes", "on"}, {"0", "false", "no", "off"}


def parse_env_text(text):
    """KEY=VALUE lines. Blank lines and lines starting with # are ignored; one pair of quotes around a value is removed."""
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key] = value
    return out


def read_env_file(path):
    """The settings in a .env file, or {} when there is none."""
    try:
        return parse_env_text(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}


def convert(default, text, name):
    """Turn the text of an environment variable into the type of its default (bool, int, list or text)."""
    if isinstance(default, bool):  # check bool first: bool is a kind of int
        low = text.strip().lower()
        if low in TRUE:
            return True
        if low in FALSE:
            return False
        raise ValueError(f"{name} must be true or false, not {text!r}")
    if isinstance(default, int):
        try:
            return int(text)
        except ValueError:
            raise ValueError(f"{name} must be a whole number, not {text!r}") from None
    if isinstance(default, list):
        return [part.strip() for part in text.split(",") if part.strip()]
    return text


def load_config(path, env_file=None, environ=None):
    """The settings the bot runs with. `env_file` and `environ` exist so tests do not depend on this computer."""
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    if env_file is None:
        env_file = (os.environ if environ is None else environ).get("PATHGUIDE_ENV_FILE") or ENV_FILE
    env = dict(read_env_file(env_file))
    env.update(os.environ if environ is None else environ)  # a real environment variable beats the .env file
    for key, default in DEFAULTS.items():
        name = "PATHGUIDE_" + key.upper()
        value = env.get(name)
        if value is not None and value.strip() != "":  # blank means "not set"
            cfg[key] = convert(default, value, name)
    cfg["auth_mode"] = str(cfg["auth_mode"]).strip().lower()
    if cfg["auth_mode"] not in AUTH_MODES:
        raise ValueError(f"PATHGUIDE_AUTH_MODE (auth_mode) must be auto, always, open or off, not {cfg['auth_mode']!r}")
    data_dir = (env.get("PATHGUIDE_DATA_DIR") or "").strip()
    if data_dir:  # one folder for all of the bot's own files, for a host with a lasting disk
        for key in ("data_file", "guardians_file", "settings_file", "routes_file"):
            if not (env.get("PATHGUIDE_" + key.upper()) or "").strip():
                cfg[key] = str(Path(data_dir) / Path(DEFAULTS[key]).name)
    return cfg
