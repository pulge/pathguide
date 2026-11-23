"""Defaults and config loading (config.json, then PATHGUIDE_* environment overrides)."""

import json
import os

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
    "settings_file": "settings.json",  # settings changed on the admin page (gitignored)
    "accept_mock_events": True,  # set false for real use: events marked source "mock" (fake device, tests) are refused
    "guardians_file": "guardians.json",  # signed-in guardian phones (hashes only), next to caregivers.json
    "app_dir": "../mobile/dist",  # built guardian app served at /, relative to alerts/ (empty = off)
    "watchdog_interval_sec": 2, # how often the offline / SOS-reminder checks run
    "data_file": "caregivers.json",
}


def load_config(path):
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    for key, default in DEFAULTS.items():  # env vars override, e.g. PATHGUIDE_BOT_TOKEN
        val = os.environ.get("PATHGUIDE_" + key.upper())
        if val is not None:
            cfg[key] = type(default)(val)
    return cfg
