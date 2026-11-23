"""Minimal Telegram Bot API client. Every failure surfaces as TelegramError or OSError."""

import http.client
import json
import urllib.error
import urllib.request


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, api, token):
        self.base = f"{api.rstrip('/')}/bot{token}/"

    def call(self, method, http_timeout=15, **params):
        req = urllib.request.Request(
            self.base + method,
            data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=http_timeout) as resp:
                body = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read())
            except Exception:
                body = {"ok": False, "description": f"HTTP {e.code}"}
        except (ValueError, http.client.HTTPException) as e:
            # Not JSON (a proxy or captive-portal page) or a cut-off response. Callers only
            # expect TelegramError or OSError, so report it as one of those.
            raise TelegramError(f"bad response from Telegram: {e}") from e
        if not isinstance(body, dict) or not body.get("ok"):
            desc = body.get("description", "unknown error") if isinstance(body, dict) else "unexpected response"
            raise TelegramError(desc)
        return body.get("result")
