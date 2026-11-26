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
from .config import LOOPBACK_HOSTS
from .util import HERE, log

ACK_PATH = re.compile(r"^/api/events/([0-9]{13}-[0-9]{6})/ack$")
REVOKE_PATH = re.compile(r"^/api/admin/sessions/([0-9a-f]{10})/revoke$")
PLACE_PATH = re.compile(r"^/api/routes/places/([0-9a-f]{8})/label$")
OWNER_PATH = re.compile(r"^/api/admin/caregivers/([0-9a-f]{10})/owner$")
ADMIN_PATH = re.compile(r"^/api/admin/caregivers/([0-9a-f]{10})/admin$")
CONTENT_TYPES = {".webmanifest": "application/manifest+json", ".js": "text/javascript",
                 ".svg": "image/svg+xml", ".html": "text/html; charset=utf-8", ".css": "text/css"}


# A tunnel or proxy connects to the bot FROM this computer, so the client address alone proves nothing.
# These headers are added by proxies and tunnels (Cloudflare, nginx, cloud hosts) and never by a browser on this computer.
PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded", "via", "x-real-ip",
                 "cf-connecting-ip", "cf-ray", "cdn-loop", "true-client-ip")


def host_name(value):
    """'localhost:8787' -> 'localhost', '[::1]:8787' -> '::1', '127.0.0.1' -> '127.0.0.1'."""
    value = (value or "").strip().lower()
    if value.startswith("["):
        return value[1:].split("]", 1)[0]
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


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
                if self.command != "HEAD":   # a HEAD request gets the same headers and no body
                    self.wfile.write(body)
            except OSError:
                pass  # the sender hung up before reading the reply; nothing to do

        def _is_local(self):
            """True only for a request that really comes from a browser on this computer. Any doubt means no."""
            if self.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return False
            host = self.headers.get("Host", "")
            if host_name(host) not in LOOPBACK_HOSTS:  # a tunnel or proxy passes on its public name here
                return False
            if any(self.headers.get(name) for name in PROXY_HEADERS):
                return False
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return False  # another web page is making this request
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc.lower() != host.strip().lower():
                return False
            return True

        def _session(self):
            """Who is asking: a signed-in guardian, or (unless sign-in is always required) the person at this computer."""
            header = self.headers.get("Authorization", "")
            found = bot.pairing.check(header[7:]) if header.startswith("Bearer ") else None
            if found:
                return found
            if cfg.get("auth_mode", "auto") in ("auto", "off") and self._is_local():
                return bot.local_session()
            if cfg.get("auth_mode") == "open":   # a hosted showcase: nobody signs in, everyone is let in as the owner
                return dict(bot.local_session(), open=True)
            return None

        def _local_only(self):
            """With sign-in off, the API answers nothing but this computer. Sends 403 and returns False for anyone else."""
            if cfg.get("auth_mode") == "off" and not self._is_local():
                self._reply(403, {"ok": False, "error": "sign-in is off on this server, so it only answers the computer it runs on"})
                return False
            return True

        def _is_admin(self, session):
            return bool(session.get("local") or session.get("local_admin")) or bot.is_admin(session["chat_id"])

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
            if not self._is_admin(session):
                self._reply(403, {"ok": False, "error": "admins only"})
                return None
            return session

        def _wearer(self):
            """The paired native wearer app (Bearer token from POST /api/wearer/pair)."""
            header = self.headers.get("Authorization", "")
            token = header[7:] if header.startswith("Bearer ") else ""
            if not bot.wearer.check_app_token(token):
                self._reply(401, {"ok": False, "error": "wearer phone is not paired"})
                return False
            return True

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

        def do_HEAD(self):
            """Uptime monitors (UptimeRobot and others) check with HEAD: answer it exactly like GET, without the body."""
            self.do_GET()

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path.startswith("/api/") and not self._local_only():
                return
            if url.path == "/health":
                # Location only for a signed-in guardian: this address may be reachable from the internet.
                return self._reply(200, bot.status_json() if self._session() else {"ok": True})
            if url.path == "/api/state":
                session = self._guardian()
                if session:
                    state = bot.app_state()
                    local = bool(session.get("local"))
                    is_owner = local or session["chat_id"] == bot.owner or (bool(session.get("local_admin")) and bot.owner is None)
                    state["me"] = {"name": session["name"], "admin": self._is_admin(session), "owner": is_owner, "local": local}
                    if session.get("open"):
                        state["me"]["open"] = True
                    self._reply(200, state)
                return
            if url.path == "/api/admin/overview":
                session = self._admin()
                if session:
                    self._reply(200, bot.admin_overview(session, root is not None))
                return
            if url.path == "/api/routes":
                if self._guardian():
                    with bot.lock:
                        data = bot.routes.public()
                    self._reply(200, data)
                return
            if url.path == "/api/wearer/status":
                if self._wearer():
                    self._reply(200, bot.wearer_app_status())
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
            if path.startswith("/api/") and not self._local_only():
                return
            if path == "/api/pair":
                return self._post_pair(raw, length)
            if path.startswith("/api/wearer/"):
                return self._post_wearer(path, raw, length)
            if path.startswith("/api/admin/"):
                return self._post_admin(path, raw, length)
            if path == "/api/signout":
                session = self._guardian()
                if session is not None:  # signs out only the phone that asked; this computer has no sign-in to end
                    if not session.get("local"):
                        bot.pairing.revoke_token(self.headers.get("Authorization", "")[7:])
                    self._reply(200, {"ok": True})
                return
            place = PLACE_PATH.match(path)
            if place:
                return self._post_label(place.group(1), raw, length)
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

        def _post_wearer(self, path, raw, length):
            """Native wearer app API: pair with 6-digit wearer code, send live GPS, SOS, and route consent."""
            try:
                body = {} if length == 0 else (json.loads(raw) if length <= 4096 else None)
            except ValueError:
                body = None
            if path == "/api/wearer/pair":
                code = body.get("code") if isinstance(body, dict) else None
                name = body.get("name") if isinstance(body, dict) else None
                if not isinstance(code, str) or not code.strip():
                    return self._reply(400, {"ok": False, "error": 'send {"code": "123456"}'})
                try:
                    with bot.lock:
                        token = bot.wearer.pair_app(code, name, bot._save_settings)
                        if token is not None:
                            bot.fix = bot.fix_accuracy = bot.fix_source = None
                except OSError:
                    return self._reply(500, {"ok": False, "error": "could not save the wearer pairing; try again"})
                if token is None:
                    return self._reply(401, {"ok": False, "error": "that wearer code did not work; make a new code in Admin or restart"})
                log("paired native wearer app")
                st = bot.wearer_app_status()
                return self._send(200, "application/json", json.dumps({"ok": True, "token": token, "status": st}).encode(),
                                  {"Cache-Control": "no-store"})
            if not self._wearer():
                return
            if path == "/api/wearer/location":
                if not isinstance(body, dict):
                    return self._reply(400, {"ok": False, "error": 'send {"lat": ..., "lon": ...}'})
                fix = bot.handle_app_location(
                    body.get("lat"),
                    body.get("lon"),
                    body.get("accuracy_m"),
                    body.get("battery"),
                    body.get("charging"),
                )
                if not fix:
                    return self._reply(400, {"ok": False, "error": "invalid coordinates or accuracy"})
                return self._reply(200, {"ok": True, "status": bot.wearer_app_status()})
            if path == "/api/wearer/battery":
                if not isinstance(body, dict) or not bot.handle_app_battery(body.get("battery"), body.get("charging")):
                    return self._reply(400, {"ok": False, "error": 'send {"battery": 0..100, "charging": true|false}'})
                return self._reply(200, {"ok": True, "status": bot.wearer_app_status()})
            if path == "/api/wearer/stop-location":
                with bot.lock:
                    bot.wearer.stop()
                return self._reply(200, {"ok": True, "status": bot.wearer_app_status()})
            if path == "/api/wearer/sos":
                bot.wearer_app_sos()
                return self._reply(200, {"ok": True, "status": bot.wearer_app_status()})
            if path == "/api/wearer/routes":
                if not isinstance(body, dict):
                    return self._reply(400, {"ok": False, "error": 'send {"consent": true} or {"forget": true}'})
                with bot.lock:
                    if body.get("forget") is True:
                        bot.routes.delete_all()
                        log("wearer app deleted all learned routes")
                    elif body.get("consent") is True:
                        bot.routes.give_consent((bot.wearer.identity or {}).get("name", "Wearer"))
                        log("wearer app gave consent to learn usual routes")
                    elif body.get("consent") is False:
                        bot.routes.delete_all()
                        log("wearer app declined usual routes")
                    else:
                        return self._reply(400, {"ok": False, "error": 'send {"consent": true|false} or {"forget": true}'})
                return self._reply(200, {"ok": True, "status": bot.wearer_app_status()})
            if path == "/api/wearer/unpair":
                try:
                    with bot.lock:
                        bot.revoke_wearer()
                except OSError:
                    return self._reply(500, {"ok": False, "error": "could not remove wearer pairing"})
                return self._reply(200, {"ok": True})
            return self._reply(404, {"ok": False, "error": "not found"})

        def _post_admin(self, path, raw, length):
            session = self._admin()
            if session is None:
                return
            if path == "/api/admin/app-code":
                cid = bot.owner if (session.get("local") and bot.owner) else session["chat_id"]
                name = bot.caregivers.get(cid, session["name"]) if cid != "local" else "Local guardian"
                code = bot.pairing.issue(cid, name, local_admin=bool(session.get("local") or session.get("local_admin")))
                return self._send(200, "application/json", json.dumps({"ok": True, "code": f"PG-{code}", "expires_in": 600}).encode(),
                                  {"Cache-Control": "no-store"})
            if path in ("/api/admin/wearer-code", "/api/admin/wearer/revoke"):
                is_owner = bool(session.get("local") or session["chat_id"] == bot.owner or (session.get("local_admin") and bot.owner is None))
                if not is_owner:
                    return self._reply(403, {"ok": False, "error": "only the owner can pair or remove the wearer"})
                try:
                    with bot.lock:
                        if path.endswith("wearer-code"):
                            code = bot.wearer.issue_code()
                            result = {"ok": True, "code": code, "expires_in": 600}
                            if bot.username:   # one tap on the wearer's phone starts the guided setup with the code already filled in
                                result["link"] = f"https://t.me/{bot.username}?start=wearer-{code}"
                        else:
                            bot.revoke_wearer()
                            result = {"ok": True}
                except OSError:
                    return self._reply(500, {"ok": False, "error": "could not save the wearer; try again"})
                return self._send(200, "application/json", json.dumps(result).encode(), {"Cache-Control": "no-store"})
            if path in ("/api/admin/routes/settings", "/api/admin/routes/sample", "/api/admin/routes/delete"):
                if not (session.get("local") or session["chat_id"] == bot.owner):
                    return self._reply(403, {"ok": False, "error": "only the owner can change route learning"})
                try:
                    body = {} if length == 0 else (json.loads(raw) if length <= 4096 else None)
                except ValueError:
                    body = None
                with bot.lock:
                    status, reply = bot.admin_routes(path.rsplit("/", 1)[1], body)
                return self._reply(status, reply)
            revoke = REVOKE_PATH.match(path)
            if revoke:
                if not bot.pairing.revoke_id(revoke.group(1)):
                    return self._reply(404, {"ok": False, "error": "no such phone"})
                log(f"admin {session['name']} signed out phone {revoke.group(1)}")
                return self._reply(200, {"ok": True})
            handover = OWNER_PATH.match(path)
            if handover:
                status, message = bot.transfer_owner(session["chat_id"], handover.group(1))
                return self._reply(status, {"ok": True, "message": message} if status == 200 else {"ok": False, "error": message})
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
            if path == "/api/admin/test-event":
                try:
                    body = json.loads(raw) if 0 < length <= 4096 else None
                except ValueError:
                    body = None
                with bot.lock:
                    status, reply = bot.admin_test_event(body.get("what") if isinstance(body, dict) else None)
                return self._reply(status, reply)
            if path == "/api/admin/test-message":
                return self._reply(200, dict(bot.send_test_message(), ok=True))
            if path == "/api/admin/settings":
                try:
                    body = json.loads(raw) if 0 < length <= 4096 else None
                except ValueError:
                    body = None
                hint = 'send {"accept_mock_events": true or false} and/or {"offline_after_sec": a whole number from 30 to 3600}'
                if not isinstance(body, dict) or not body or set(body) - {"accept_mock_events", "offline_after_sec"}:
                    return self._reply(400, {"ok": False, "error": hint})
                if "accept_mock_events" in body and not isinstance(body["accept_mock_events"], bool):
                    return self._reply(400, {"ok": False, "error": hint})
                if "offline_after_sec" in body and not bot.valid_offline_after(body["offline_after_sec"]):
                    return self._reply(400, {"ok": False, "error": "offline_after_sec must be a whole number from 30 to 3600"})
                if "accept_mock_events" in body:
                    bot.set_accept_mock(body["accept_mock_events"])
                if "offline_after_sec" in body:
                    bot.set_offline_after(body["offline_after_sec"])
                return self._reply(200, {"ok": True, "settings": bot.admin_settings()})
            if path == "/api/admin/pair-code":
                if not (session.get("local") or session["chat_id"] == bot.owner):
                    return self._reply(403, {"ok": False, "error": "only the owner can change the pair code"})
                try:
                    body = {} if length == 0 else (json.loads(raw) if length <= 4096 else None)
                except ValueError:
                    body = None
                code = body.get("code") if isinstance(body, dict) else None
                code = code.strip() if isinstance(code, str) else code
                if not isinstance(body, dict) or (code is not None and not bot.valid_pair_code(code)):
                    return self._reply(400, {"ok": False, "error": "the pair code must be 6 to 32 letters or digits, and not the public example"})
                new = bot.set_pair_code(code)
                reply = {"ok": True, "code": new}
                if bot.username and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", new):   # a Telegram link can carry only these characters
                    reply["link"] = f"https://t.me/{bot.username}?start={new}"   # one tap on the caregiver's phone sends /start <code>
                return self._send(200, "application/json", json.dumps(reply).encode(), {"Cache-Control": "no-store"})
            self._reply(404, {"ok": False, "error": "not found"})

        def _post_label(self, place_id, raw, length):
            """A guardian names a frequent place (or clears the name with an empty text)."""
            if self._guardian() is None:
                return
            try:
                body = json.loads(raw) if 0 < length <= 4096 else None
            except ValueError:
                body = None
            if not isinstance(body, dict) or not isinstance(body.get("label"), str):
                return self._reply(400, {"ok": False, "error": 'send {"label": "Home"}'})
            with bot.lock:
                found = bot.routes.label_place(place_id, body["label"])
            if not found:
                return self._reply(404, {"ok": False, "error": "no such place"})
            self._reply(200, {"ok": True})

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
    if cfg.get("auth_mode") == "off" and cfg["listen_host"] not in LOOPBACK_HOSTS:
        raise ValueError("auth_mode off needs listen_host 127.0.0.1: with no sign-in the bot must answer only this computer")
    bot = AlertBot(cfg)
    server = ThreadingHTTPServer((cfg["listen_host"], int(cfg["listen_port"])), make_handler(bot))
    for target in (bot.poll_loop, bot.watchdog_loop, server.serve_forever):
        threading.Thread(target=target, daemon=True).start()
    return bot, server
