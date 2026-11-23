"""Tests for tools/pathguide.py. Run: python tools/test_pathguide.py   (no network, no real bot, no Telegram)"""

import contextlib
import io
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pathguide  # noqa: E402


def stub_server(status, body):
    """A tiny server that answers every GET with one fixed status and JSON body."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class PathguideToolTest(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pathguide.main(list(argv))
        return code, out.getvalue()

    def test_ensure_config_fills_only_blanks(self):
        cfg, filled = pathguide.ensure_config({"bot_token": "t", "device_key": "", "pair_code": ""})
        self.assertEqual(sorted(filled), ["device_key", "pair_code"])
        self.assertGreaterEqual(len(cfg["device_key"]), 20)
        self.assertRegex(cfg["pair_code"], r"^\d{6}$")
        kept, filled = pathguide.ensure_config({"device_key": "mine", "pair_code": "ab"})
        self.assertEqual((kept["device_key"], kept["pair_code"], filled), ("mine", "ab", []))  # a short code is reported, never replaced

    def test_findings_never_contain_a_secret(self):
        cfg = {"bot_token": "123:SECRET-TOKEN", "pair_code": "42", "device_key": "SECRET-KEY"}
        text = " ".join(t for _, t in pathguide.config_findings(cfg))
        self.assertNotIn("SECRET", text)
        self.assertNotIn("42", text.replace("6 characters", ""))
        self.assertIn(pathguide.WARN, [m for m, t in pathguide.config_findings(cfg) if "short" in t])

    def test_probe_tells_a_current_bot_from_an_old_one(self):
        new = stub_server(401, {"ok": False, "error": "not signed in: get a code with /appcode in Telegram"})
        old = stub_server(404, {"ok": False, "error": "not found"})
        other = stub_server(200, {"hello": 1})
        try:
            self.assertEqual(pathguide.probe(new.server_port), "new")
            self.assertEqual(pathguide.probe(old.server_port), "old")
            self.assertEqual(pathguide.probe(other.server_port), "other")
        finally:
            for s in (new, old, other):
                s.shutdown()
        free = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        port = free.server_port
        free.server_close()
        self.assertEqual(pathguide.probe(port), "none")

    def test_the_phone_link_is_found_in_cloudflared_output(self):
        line = "2026-11-23T12:19:26Z INF |  https://heather-donald-choose-final.trycloudflare.com  |"
        self.assertEqual(pathguide.TUNNEL_URL.search(line).group(0), "https://heather-donald-choose-final.trycloudflare.com")
        self.assertIsNone(pathguide.TUNNEL_URL.search("INF Requesting new quick Tunnel on trycloudflare.com..."))

    def test_setup_creates_a_config_with_generated_keys_and_prints_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            code, out = self.run_cli("--config", str(path), "setup", "--bot-token", "999:VERY-SECRET-TOKEN", "--no-build")
            cfg = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["bot_token"], "999:VERY-SECRET-TOKEN")
        self.assertGreaterEqual(len(cfg["device_key"]), 20)
        self.assertEqual(len(cfg["pair_code"]), 6)
        self.assertNotIn("VERY-SECRET-TOKEN", out)
        self.assertNotIn(cfg["device_key"], out)
        self.assertIn("generated device_key and pair_code", out)

    def test_setup_keeps_what_is_already_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"bot_token": "t", "device_key": "keep-me", "pair_code": "123456"}), encoding="utf-8")
            self.run_cli("--config", str(path), "setup", "--no-build")
            cfg = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((cfg["device_key"], cfg["pair_code"]), ("keep-me", "123456"))

    def test_the_public_example_values_are_replaced_not_kept(self):
        example = json.loads(pathguide.EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        cfg, filled = pathguide.ensure_config(example)  # a config copied from the example, untouched
        self.assertEqual(sorted(filled), ["device_key", "pair_code"])
        self.assertNotEqual(cfg["pair_code"], example["pair_code"])
        self.assertNotEqual(cfg["device_key"], example["device_key"])
        marks = {t: m for m, t in pathguide.config_findings(example)}
        self.assertTrue(any("public example value" in t for t in marks))
        self.assertTrue(any("empty or still the example" in t for t in marks))
        self.assertTrue(any("bot_token is empty" in t for t in marks))  # the example token placeholder counts as unset

    def test_start_dry_run_changes_nothing_and_needs_a_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "none.json"
            code, out = self.run_cli("--config", str(missing), "start", "--dry-run")
            self.assertEqual(code, 1)
            self.assertIn("setup", out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
