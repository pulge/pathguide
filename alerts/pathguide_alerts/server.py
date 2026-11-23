"""HTTP endpoint the PathGuide server/ESP32 posts device events to, and bot startup."""

import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .bot import AlertBot
from .util import log


def make_handler(bot):
    cfg = bot.cfg

    class Handler(BaseHTTPRequestHandler):
        timeout = 10  # a client that stalls mid-request can't hold a thread forever

        def _reply(self, code, obj):
            body = json.dumps(obj).encode()
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass  # the sender hung up before reading the reply; nothing to do

        def do_GET(self):
            if self.path == "/health":
                return self._reply(200, bot.status_json())
            self._reply(404, {"ok": False, "error": "not found"})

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
