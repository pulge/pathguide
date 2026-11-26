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
        self.last_seen = {}   # sha256(token) -> time of the last request (memory only)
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

    def issue(self, chat_id, name, local_admin=False):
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
            entry = {"chat_id": chat_id, "name": name, "expires": now + CODE_TTL_SEC}
            if local_admin:
                entry["local_admin"] = True
            self.codes[code] = entry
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
            sess = {"chat_id": entry["chat_id"], "name": entry["name"], "created": int(now)}
            if entry.get("local_admin"):
                sess["local_admin"] = True
            self.sessions[_hash(token)] = sess
            self._save()
            log(f"guardian app paired for {entry['name']} ({entry['chat_id']})")
            return token, entry["name"]

    # ---------- sessions ----------
    def check(self, token):
        """The session for this token ({"chat_id", "name", "created"}), or None."""
        if not token:
            return None
        with self.lock:
            h = _hash(token)
            session = self.sessions.get(h)
            if not session:
                return None
            self.last_seen[h] = time.time()
            return dict(session, id=h[:10])

    def list_sessions(self):
        """Every signed-in phone, newest sign-in first, for the admin page. Ids are short and not secret-bearing."""
        with self.lock:
            rows = [{"id": h[:10], "chat_id": s["chat_id"], "name": s["name"], "created": s["created"],
                     "last_seen_ago": (int(time.time() - self.last_seen[h]) if h in self.last_seen else None)}
                    for h, s in self.sessions.items()]
            return sorted(rows, key=lambda r: -r["created"])

    def revoke_id(self, session_id):
        """Sign out one phone by its short id (admin page). Returns True if it was signed in."""
        with self.lock:
            hits = [h for h in self.sessions if h[:10] == session_id]
            if len(session_id) != 10 or len(hits) != 1:
                return False
            del self.sessions[hits[0]]
            self.last_seen.pop(hits[0], None)
            self._save()
            return True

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
