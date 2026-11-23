"""Short pairing codes for the guardian app, and the sessions they create.

A paired caregiver asks the bot for a code (Telegram /appcode). The guardian types it into the
app once; the app gets a long random session token and keeps it. Codes are short so they are easy
to type, so they are guarded: they expire, work once, and are all cancelled after a few wrong
guesses.
"""

import hashlib
import json
import os
import secrets
import threading
import time

from .util import log

CODE_DIGITS = 4
CODE_TTL_SEC = 600          # a code works for 10 minutes
MAX_WRONG_GUESSES = 5       # wrong guesses while a code is waiting; then every waiting code is cancelled


def normalize(raw):
    """'PG-4821', 'pg 4821' and '4821' all mean 4821."""
    return "".join(ch for ch in str(raw) if ch.isdigit())


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class AppPairing:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.codes = {}      # code -> {"chat_id", "name", "expires"}
        self.wrong = 0
        self.sessions = self._load()   # sha256(token) -> {"chat_id", "name", "created"}

    # ---------- persistence (hashes only, never the tokens themselves) ----------
    def _load(self):
        try:
            sessions = json.loads(self.path.read_text(encoding="utf-8")).get("sessions", {})
            if not isinstance(sessions, dict):
                raise ValueError("'sessions' must be an object")
            return sessions
        except FileNotFoundError:
            return {}
        except (ValueError, AttributeError, OSError) as e:
            log(f"can't read {self.path}: {e}; guardians will need new codes")
            try:
                os.replace(self.path, self.path.with_suffix(".corrupt"))
            except OSError:
                pass
            return {}

    def _save(self):
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"sessions": self.sessions}, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            log(f"can't save {self.path}: {e} (app sign-ins are kept in memory only)")

    # ---------- codes ----------
    def _expire(self, now):
        for code in [c for c, v in self.codes.items() if v["expires"] <= now]:
            del self.codes[code]
        if not self.codes:
            self.wrong = 0

    def issue(self, chat_id, name):
        """A new code for this caregiver. Their earlier code, if any, stops working."""
        with self.lock:
            now = time.time()
            self._expire(now)
            for code in [c for c, v in self.codes.items() if v["chat_id"] == chat_id]:
                del self.codes[code]
            while True:
                code = f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}"
                if code not in self.codes:
                    break
            self.codes[code] = {"chat_id": chat_id, "name": name, "expires": now + CODE_TTL_SEC}
            return code

    def redeem(self, raw):
        """Swap a valid code for a session token. Returns (token, name), or None for a bad code."""
        with self.lock:
            now = time.time()
            self._expire(now)
            code = normalize(raw)
            entry = self.codes.get(code) if len(code) == CODE_DIGITS else None
            if entry is None:
                if self.codes:  # only guesses made while a code is waiting count
                    self.wrong += 1
                    if self.wrong >= MAX_WRONG_GUESSES:
                        self.codes.clear()
                        self.wrong = 0
                        log("app pairing codes cancelled after repeated wrong guesses")
                return None
            del self.codes[code]
            if not self.codes:
                self.wrong = 0
            token = secrets.token_urlsafe(32)
            self.sessions[_hash(token)] = {"chat_id": entry["chat_id"], "name": entry["name"],
                                           "created": int(now)}
            self._save()
            log(f"guardian app paired for {entry['name']} ({entry['chat_id']})")
            return token, entry["name"]

    # ---------- sessions ----------
    def check(self, token):
        """The session for this token ({"chat_id", "name", "created"}), or None."""
        if not token:
            return None
        with self.lock:
            session = self.sessions.get(_hash(token))
            return dict(session) if session else None

    def revoke_token(self, token):
        """Sign out one phone. Returns True if that token was signed in."""
        with self.lock:
            if self.sessions.pop(_hash(token), None) is None:
                return False
            self._save()
            return True

    def revoke_chat(self, chat_id):
        """Sign out every phone paired through this caregiver (they left the bot)."""
        with self.lock:
            gone = [h for h, s in self.sessions.items() if s["chat_id"] == chat_id]
            for h in gone:
                del self.sessions[h]
            for code in [c for c, v in self.codes.items() if v["chat_id"] == chat_id]:
                del self.codes[code]
            if gone:
                self._save()
            return len(gone)
