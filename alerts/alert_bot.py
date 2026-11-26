#!/usr/bin/env python3
"""Run the PathGuide caregiver alert bot."""

import os
import secrets
import sys
import time
from pathlib import Path

from pathguide_alerts.bot import AlertBot  # noqa: F401  (re-exported for tests and callers)
from pathguide_alerts.config import DEFAULTS, load_config
from pathguide_alerts.hints import explain, see
from pathguide_alerts.server import app_root, make_handler, start  # noqa: F401
from pathguide_alerts.telegram import Telegram, TelegramError  # noqa: F401
from pathguide_alerts.texts import TEXT  # noqa: F401
from pathguide_alerts.util import HERE, ago, log, maps_link, now_str  # noqa: F401


def main():
    cfg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "config.json"
    try:
        cfg = load_config(cfg_path)
    except (ValueError, TypeError, OSError) as e:
        sys.exit(f"Can't read config {cfg_path}: {e}. {see('T5')}")
    if not cfg["pair_code"]:
        cfg["pair_code"] = f"{secrets.randbelow(10**6):06d}"
        log(f"No pair_code set; using {cfg['pair_code']} for this run only")
    if not cfg["device_key"] and cfg["listen_host"] not in ("127.0.0.1", "localhost"):
        sys.exit(f"Set device_key when listen_host is not 127.0.0.1. {see('T5')}")

    if cfg["auth_mode"] == "off" and cfg["listen_host"] not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("PATHGUIDE_AUTH_MODE=off needs PATHGUIDE_LISTEN_HOST=127.0.0.1: with no sign-in the bot must answer only "
                 f"this computer. {see('T5')}")
    try:
        bot, server = start(cfg)
    except (OSError, ValueError, OverflowError) as e:
        sys.exit(f"Can't listen on {cfg['listen_host']}:{cfg['listen_port']}: {e}. {see('T4')}")
    if bot.telegram_enabled:
        try:
            me = bot.tg.call("getMe")
            bot.username = me.get("username")  # for the wearer's setup link
            log(f"Telegram OK: connected as @{me['username']} (the bot token works)")
        except (TelegramError, OSError) as e:
            log(f"WARNING: can't reach Telegram yet ({e}); will keep retrying. {explain(e)}")
    else:
        log("Telegram: OFF (local-only mode: no PATHGUIDE_BOT_TOKEN set; caregiver Telegram alerts are disabled)")
    base = f"http://{cfg['listen_host']}:{cfg['listen_port']}/"
    log(f"The PathGuide server posts device events to {base}event (POST only; not a page to open)")
    if app_root(cfg):
        if bot.telegram_enabled:
            log(f"Guardian app: open {base} in a browser. Send /appcode to this bot in Telegram for the sign-in code.")
        else:
            log(f"Guardian app: open {base} in a browser (local-only mode).")
    else:
        log(f"Guardian app is not built, so {base} shows nothing. Run this command: python tools/pathguide.py setup. {see('T7')}")
    log({"auto": "Guardian app sign-in: auto. This computer skips it; phones, other computers and tunnels sign in with /appcode",
         "always": "Guardian app sign-in: always. Everyone signs in with /appcode",
         "open": "Guardian app sign-in: open. Nobody signs in; anyone who opens the link is let in as the owner",
         "off": "Guardian app sign-in: OFF. The bot answers only this computer"}[cfg["auth_mode"]])
    if bot.telegram_enabled:
        if bot.caregivers:
            log("Caregivers pair by sending /start and the pair code (PATHGUIDE_PAIR_CODE in .env) to the bot in Telegram")
        else:  # only now is the code shown, because the first person has to use it
            log(f"Nobody is paired yet. In Telegram, send this bot:  /start {cfg['pair_code']}   {see('T6')}")
    if cfg["auth_mode"] in ("auto", "always") and (not bot.telegram_enabled or os.environ.get("PATHGUIDE_PRINT_LOCAL_CODE") == "1"):
        cid = bot.owner or "local"
        cname = bot.caregivers.get(cid, "Local guardian") if bot.owner else "Local guardian"
        code = bot.pairing.issue(cid, cname, local_admin=True)
        log(f"Local phone sign-in code: PG-{code}   (valid 10 min; type this into the Guardian tab on your phone)")
    if (not bot.telegram_enabled or os.environ.get("PATHGUIDE_PRINT_LOCAL_CODE") == "1") and bot.wearer.identity is None:
        wcode = bot.wearer.issue_code()
        log(f"Local wearer code: {wcode}   (valid 10 min; enter this in Wearer setup on the wearer's phone)")
    log(f"{len(bot.caregivers)} caregiver(s) already paired. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log("stopping")
        bot.stop_event.set()
        server.shutdown()


if __name__ == "__main__":
    main()
