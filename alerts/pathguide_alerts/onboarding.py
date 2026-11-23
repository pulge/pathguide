"""Guided setup for the wearer's phone, written for a person who cannot see the screen.

The wearer sends /initialize and is walked through a few short steps. Every step is a short plain message with numbered
buttons ("1. ...", "2. ..."), one button per row, so a screen reader (VoiceOver, TalkBack) reads and presses them easily.
Nothing has to be typed except the 6-digit code, and even that can be a link the owner sends. If the wearer chose voice
guidance, each step is also sent as a voice message (alerts/voice/<step>.ogg, made by tools/make_voice_prompts.py, or
recorded by a person with the same file names).

The steps: welcome (voice or text) -> code (pairing) -> location (Telegram Live Location) -> routes (only if the owner
turned route learning on) -> sos (the big SOS button) -> done. State is kept in memory; only the voice choice is saved.
"""

import re

from .texts import TEXT
from .util import log

CODE = re.compile(r"^\d{6}$")
LINK = re.compile(r"^wearer-(\d{6})$")
VOICE_STEPS = ["welcome", "code", "code_help", "location", "location_help", "location_wait", "location_ok", "routes",
               "routes_yes", "routes_no", "sos", "done", "sos_confirm", "sos_cancelled"]


def labels():
    """The three persistent buttons at the bottom of the wearer's chat."""
    return [TEXT["ob_kb_sos"], TEXT["ob_kb_repeat"], TEXT["ob_kb_stop"]]


class Onboarding:
    def __init__(self, bot):
        self.bot = bot
        self.chats = {}   # chat id -> {"step": str, "voice": bool}

    # ---------- sending ----------
    def say(self, chat_id, key, step=None):
        """Send TEXT["ob_<key>"] with the numbered buttons of `step` (default: the same name), and the voice clip if wanted."""
        st = self.chats.setdefault(chat_id, {"step": "welcome", "voice": False})
        step = step or key
        rows = []
        for i in (1, 2, 3):
            label = TEXT.get(f"ob_{step}_{i}")
            if label:
                rows.append([{"text": label, "callback_data": f"ob:{step}:{i}"}])
        self.bot.send(chat_id, TEXT["ob_" + key], rows or None)
        if st["voice"] or key == "welcome":
            self.bot.send_voice(chat_id, key)

    def install_keyboard(self, chat_id):
        self.bot.send(chat_id, TEXT["ob_keyboard"], markup={"keyboard": [[{"text": t}] for t in labels()], "resize_keyboard": True, "is_persistent": True})

    # ---------- entry points ----------
    def start(self, msg):
        """/initialize: begin (or begin again) for this private chat."""
        chat_id = str(msg["chat"]["id"])
        paired = self.bot.wearer.is_wearer(msg)
        voice = bool(self.bot.wearer.identity.get("voice")) if paired else False
        self.chats[chat_id] = {"step": "welcome", "voice": voice}
        self.say(chat_id, "welcome")

    def waiting_for_code(self, chat_id):
        return self.chats.get(chat_id, {}).get("step") == "code"

    def paired(self, chat_id):
        """The code worked while onboarding (or from a link). Returns True if the guide carries on from here."""
        st = self.chats.get(chat_id)
        if st is None:
            return False
        if st["voice"]:
            self.bot.wearer.identity["voice"] = True
            self.bot._save_settings("the voice choice", wearer=self.bot.wearer.identity)
        st["step"] = "location"
        self.say(chat_id, "location")
        return True

    def location_ok(self, chat_id):
        """The first live location of a share arrived. Returns True if the guide handled it (and said what is next)."""
        st = self.chats.get(chat_id)
        if st is None or st["step"] != "location":
            return False
        self.bot.send(chat_id, TEXT["ob_location_ok"])
        if st["voice"]:
            self.bot.send_voice(chat_id, "location_ok")
        self._after_location(chat_id)
        return True

    def _after_location(self, chat_id):
        st = self.chats[chat_id]
        if self.bot.routes.enabled and self.bot.routes.consent is None:
            st["step"] = "routes"
            self.say(chat_id, "routes")
        else:
            self._to_sos(chat_id)

    def _to_sos(self, chat_id):
        self.chats[chat_id]["step"] = "sos"
        self.install_keyboard(chat_id)
        self.say(chat_id, "sos")

    # ---------- a button was pressed ----------
    def callback(self, chat_id, data):
        """Returns True if `data` was an onboarding button. Only the wearer's phone (or a chat still pairing) may press them."""
        m = re.fullmatch(r"ob:([a-z_]+):([1-3])", data or "")
        if not m:
            return False
        step, n = m.group(1), int(m.group(2))
        st = self.chats.get(chat_id)
        wearer = self.bot.wearer.identity
        if st is None or (wearer is None and step not in ("welcome", "code")) or (wearer is not None and wearer["chat_id"] != chat_id):
            return True   # not for this chat: ignore it quietly
        if step == "welcome" and n in (1, 2):
            st["voice"] = n == 1
            if wearer is not None:
                wearer["voice"] = st["voice"]
                self.bot._save_settings("the voice choice", wearer=wearer)
            st["step"] = "location" if wearer is not None else "code"
            self.say(chat_id, st["step"])
        elif step == "code":
            if n == 1:
                self.say(chat_id, "code")
            else:
                self.say(chat_id, "code_help", step="code")
        elif step == "location" and wearer is not None:
            if n == 1:
                if self.bot.wearer.overview()["sharing"]:
                    self.location_ok(chat_id)
                else:
                    self.say(chat_id, "location_wait", step="location")
            elif n == 2:
                self.say(chat_id, "location")
            else:
                self.say(chat_id, "location_help", step="location")
        elif step == "routes" and wearer is not None:
            if n == 1:
                if self.bot.routes.enabled and self.bot.routes.give_consent(wearer["name"]):
                    log("the wearer said yes to route learning")
                    self.say(chat_id, "routes_yes", step="none")
                else:
                    self.bot.send(chat_id, TEXT["routes_not_enabled"])
            else:
                self.say(chat_id, "routes_no", step="none")
            self._to_sos(chat_id)
        elif step == "sos" and wearer is not None:
            if n == 1:
                st["step"] = "done"
                self.say(chat_id, "done", step="none")
            else:
                self.say(chat_id, "sos")
        return True
