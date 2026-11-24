"""Minimal Telegram Bot API client. Every failure surfaces as TelegramError or OSError."""

import http.client
import json
import re
import secrets
import urllib.error
import urllib.request
from pathlib import Path


class TelegramError(Exception):
    """An error answer from Telegram. `retry_after` is how many seconds Telegram asked us to wait (HTTP 429), or 0."""

    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after


def retry_delay(failures, err):
    """Seconds to wait before asking Telegram again: a growing pause, never shorter than the wait Telegram asked for."""
    delay = min(3 * failures, 30)
    wait = getattr(err, "retry_after", 0)
    return max(delay, min(wait + 1, 300)) if wait else delay


class Telegram:
    def __init__(self, api, token):
        self.base = f"{api.rstrip('/')}/bot{token}/"

    def call(self, method, http_timeout=15, **params):
        req = urllib.request.Request(
            self.base + method,
            data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return self._open(req, http_timeout)

    def send_file(self, method, field, path, http_timeout=60, **params):
        """Upload a file (a voice clip) with sendVoice or sendAudio. `field` is "voice" or "audio"."""
        boundary = "pathguide" + secrets.token_hex(12)
        body = b""
        for key, value in params.items():
            value = value if isinstance(value, str) else json.dumps(value)
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("utf-8")
        path = Path(path)
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8") + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(self.base + method, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        return self._open(req, http_timeout)

    def _open(self, req, http_timeout):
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
            wait = ((body.get("parameters") or {}).get("retry_after") if isinstance(body, dict) else 0) or 0
            if not wait:  # "Too Many Requests: retry after 32"
                found = re.search(r"retry after (\d+)", str(desc), re.I)
                wait = int(found.group(1)) if found else 0
            raise TelegramError(desc, retry_after=int(wait))
        return body.get("result")
