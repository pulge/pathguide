"""HTTP endpoint the PathGuide server/ESP32 posts device events to, the guardian app API, and bot startup."""

import hmac
import json
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .bot import AlertBot
from .util import HERE, log

ACK_PATH = re.compile(r"^/api/events/([0-9]{13}-[0-9]{6})/ack$")
REVOKE_PATH = re.compile(r"^/api/admin/sessions/([0-9a-f]{10})/revoke$")
ADMIN_PATH = re.compile(r"^/api/admin/caregivers/([0-9a-f]{10})/admin$")
CONTENT_TYPES = {".webmanifest": "application/manifest+json", ".js": "text/javascript",
                 ".svg": "image/svg+xml", ".html": "text/html; charset=utf-8", ".css": "text/css"}


def app_root(cfg):
    """Folder with the built guardian app, or None when it is off or not built."""
    if not cfg.get("app_dir"):
        return None
    root = Path(cfg["app_dir"])
    root = (root if root.is_absolute() else HERE / root).resolve()
    return root if (root / "index.html").is_file() else None


def make_handler(bot):
    cfg = bot.cfg
    root = app_root(cfg)

    class Handler(BaseHTTPRequestHandler):
        timeout = 10  # a client that stalls mid-request can't hold a thread forever

        def _reply(self, code, obj):
            body = json.dumps(obj).encode()
            self._send(code, "application/json", body)

        def _send(self, code, ctype, body, extra=None):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass  # the sender hung up before reading the reply; nothing to do

        def _session(self):
            """The signed-in guardian for this request ({"chat_id", "name", ...}), or None."""
            header = self.headers.get("Authorization", "")
            return bot.pairing.check(header[7:]) if header.startswith("Bearer ") else None

        def _guardian(self):
            """The signed-in guardian. If there is none, sends a 401 and returns None."""
            session = self._session()
            if session is None:
                self._reply(401, {"ok": False, "error": "not signed in: get a code with /appcode in Telegram"})
            return session

        def _admin(self):
            """The signed-in admin. Otherwise sends 401 (not signed in) or 403 (not an admin) and returns None."""
            session = self._guardian()
            if session is None:
                return None
            if not bot.is_admin(session["chat_id"]):
                self._reply(403, {"ok": False, "error": "admins only"})
                return None
            return session

        def _static(self, path):
            if root is None:
                return self._reply(404, {"ok": False, "error": "not found"})
            rel = unquote(path).lstrip("/") or "index.html"
            target = (root / rel).resolve()
            if root != target and root not in target.parents:  # no walking out of the app folder
                return self._reply(404, {"ok": False, "error": "not found"})
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                return self._reply(404, {"ok": False, "error": "not found"})
            ctype = CONTENT_TYPES.get(target.suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._send(200, ctype, target.read_bytes(), {"Cache-Control": "no-cache"})

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/health":
                # Location only for a signed-in guardian: this address may be reachable from the internet.
                return self._reply(200, bot.status_json() if self._session() else {"ok": True})
            if url.path == "/api/state":
                session = self._guardian()
                if session:
                    state = bot.app_state()
                    state["me"] = {"name": session["name"], "admin": bot.is_admin(session["chat_id"]), "owner": session["chat_id"] == bot.owner}
                    self._reply(200, state)
                return
            if url.path == "/api/admin/overview":
                session = self._admin()
                if session:
                    self._reply(200, bot.admin_overview(session, root is not None))
                return
            if url.path == "/api/events":
                if self._guardian():
                    since = parse_qs(url.query).get("since", [""])[0]
                    self._reply(200, bot.app_events(since[:32]))
                return
            if url.path == "/event":
                return self._reply(405, {"ok": False, "error": "this address takes POST from the PathGuide device or server. The guardian app is at /"})
            if url.path.startswith("/api/"):
                return self._reply(404, {"ok": False, "error": "not found"})
            self._static(url.path)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            # Read the body BEFORE any reply, even one that rejects the request. Closing a
            # socket that still has unread request bytes makes Windows send a TCP reset, and
            # the client then sees "connection aborted" instead of the 401/400/404 status.
            try:
                raw = self.rfile.read(min(length, 4097)) if length > 0 else b""
                if length > len(raw):  # too big to accept: still drain (up to 1 MiB) so the reply gets through
                    self.rfile.read(min(length - len(raw), 1 << 20))
            except OSError:
                self.close_connection = True
                return
            path = urlsplit(self.path).path
            if path == "/api/pair":
                return self._post_pair(raw, length)
            if path.startswith("/api/admin/"):
                return self._post_admin(path, raw, length)
            if path == "/api/signout":
                if self._guardian() is not None:  # signs out only the phone that asked
                    bot.pairing.revoke_token(self.headers.get("Authorization", "")[7:])
                    self._reply(200, {"ok": True})
                return
            ack = ACK_PATH.match(path)
            if ack:
                return self._post_ack(ack.group(1))
            if self.path != "/event":
                return self._reply(404, {"ok": False, "error": "not found"})
            if cfg["device_key"] and not hmac.compare_digest(
                    self.headers.get("X-Device-Key", "").encode(), cfg["device_key"].encode()):
                return self._reply(401, {"ok": False, "error": "bad device key"})
            if length <= 0 or length > 4096:
                return self._reply(400, {"ok": False, "error": "body must be 1-4096 bytes"})
            try:
                evt = json.loads(raw)
                result = bot.handle_event(evt)
            except (ValueError, TypeError, AttributeError, OverflowError) as e:
                return self._reply(400, {"ok": False, "error": str(e)})
            except Exception as e:  # a bug must not drop the connection with no answer
                log(f"error handling event: {e!r}")
                return self._reply(500, {"ok": False, "error": "internal error"})
            if evt.get("type") != "heartbeat":
                log(f"event {evt}")
            self._reply(200, result)

        def _post_pair(self, raw, length):
            """Swap a short code from Telegram /appcode for a session token."""
            try:
                body = json.loads(raw) if 0 < length <= 4096 else None
                code = body.get("code") if isinstance(body, dict) else None
            except ValueError:
                code = None
            if not isinstance(code, str) or not code.strip():
                return self._reply(400, {"ok": False, "error": 'send {"code": "PG-1234"}'})
            result = bot.pairing.redeem(code)
            if result is None:  # same answer for wrong, expired, used or cancelled codes
                return self._reply(401, {"ok": False, "error": "that code did not work; get a new one with /appcode"})
            token, name = result
            self._send(200, "application/json", json.dumps({"ok": True, "token": token, "name": name}).encode(),
                       {"Cache-Control": "no-store"})

        def _post_admin(self, path, raw, length):
            session = self._admin()
            if session is None:
                return
            revoke = REVOKE_PATH.match(path)
            if revoke:
                if not bot.pairing.revoke_id(revoke.group(1)):
                    return self._reply(404, {"ok": False, "error": "no such phone"})
                log(f"admin {session['name']} signed out phone {revoke.group(1)}")
                return self._reply(200, {"ok": True})
            promote = ADMIN_PATH.match(path)
            if promote:
                try:
                    body = json.loads(raw) if 0 < length <= 4096 else None
                except ValueError:
                    body = None
                if not isinstance(body, dict) or not isinstance(body.get("admin"), bool):
                    return self._reply(400, {"ok": False, "error": 'send {"admin": true or false}'})
                status, message = bot.set_admin(session["chat_id"], promote.group(1), body["admin"])
                return self._reply(status, {"ok": status == 200, "message": message} if status == 200 else {"ok": False, "error": message})
            if path == "/api/admin/test-message":
                return self._reply(200, dict(bot.send_test_message(), ok=True))
            if path == "/api/admin/settings":
                try:
                    body = json.loads(raw) if 0 < length <= 4096 else None
                except ValueError:
                    body = None
                if not isinstance(body, dict) or not isinstance(body.get("accept_mock_events"), bool):
                    return self._reply(400, {"ok": False, "error": 'send {"accept_mock_events": true or false}'})
                bot.set_accept_mock(body["accept_mock_events"])
                return self._reply(200, {"ok": True, "settings": {"accept_mock_events": body["accept_mock_events"]}})
            self._reply(404, {"ok": False, "error": "not found"})

        def _post_ack(self, event_id):
            session = self._guardian()
            if session is None:
                return
            name = session["name"]  # who is acknowledging comes from the sign-in, not from the request
            event = bot.ack_from_app(event_id, name)
            if event is None:
                return self._reply(404, {"ok": False, "error": "no such SOS"})
            log(f"app acknowledged SOS event {event_id} as {name}")
            self._reply(200, {"ok": True, "event": event})

        def log_message(self, *args):  # keep the console quiet
            pass

    return Handler


def start(cfg):
    """Start the bot threads and HTTP server. Returns (bot, server)."""
    bot = AlertBot(cfg)
    server = ThreadingHTTPServer((cfg["listen_host"], int(cfg["listen_port"])), make_handler(bot))
    for target in (bot.poll_loop, bot.watchdog_loop, server.serve_forever):
        threading.Thread(target=target, daemon=True).start()
    return bot, server
