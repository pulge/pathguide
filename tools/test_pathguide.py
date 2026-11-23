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

    def test_telegram_check_reports_ok_a_rejected_token_and_no_connection(self):
        ok = stub_server(200, {"ok": True, "result": {"username": "mybot"}})
        bad = stub_server(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        try:
            good, text = pathguide.telegram_check("SECRET-TOKEN", api=f"http://127.0.0.1:{ok.server_port}")
            self.assertEqual((good, "@mybot" in text), (True, True))
            good, text = pathguide.telegram_check("SECRET-TOKEN", api=f"http://127.0.0.1:{bad.server_port}")
            self.assertFalse(good)
            self.assertIn("Troubleshooting T2", text)
        finally:
            ok.shutdown()
            bad.shutdown()
        free = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        port = free.server_port
        free.server_close()
        good, text = pathguide.telegram_check("SECRET-TOKEN", api=f"http://127.0.0.1:{port}")
        self.assertFalse(good)
        self.assertIn("Troubleshooting T1", text)
        self.assertNotIn("SECRET-TOKEN", text)

    def test_the_status_summary_is_read_from_the_bots_own_log_lines(self):
        st = pathguide.Status()
        for line in ["[21:56:07] Telegram OK: connected as @pathguide_test_bot (the bot token works)",
                     "[21:56:07] Guardian app: open http://127.0.0.1:8787/ in a browser.",
                     "[21:56:07] 1 caregiver(s) already paired. Ctrl+C to stop."]:
            st.feed(line)
        self.assertEqual((st.telegram[0], st.caregivers, st.app, st.done.is_set()), (True, 1, True, True))
        bad = pathguide.Status()
        bad.feed("[21:56:07] WARNING: can't reach Telegram yet (<urlopen error>); will keep retrying. See docs/RUN-AND-TEST.md, Troubleshooting T1.")
        self.assertFalse(bad.telegram[0])

    def test_noise_is_hidden_and_a_known_problem_gets_one_pointer(self):
        r = pathguide.Reporter()
        self.assertFalse(r.show("fake", "[MOCK MODE] heartbeat 14.59784,121.03377 batt 99% ok"))
        self.assertTrue(r.show("fake", "[MOCK MODE] heartbeat 14.5,121.0 batt 99% FAILED 401 {}"))
        self.assertFalse(r.show("tunnel", "2026-11-23T13:56:12Z INF precheck component=DNS"))
        self.assertTrue(r.show("tunnel", "2026-11-23T13:56:17Z ERR Failed to initialize DNS local resolver"))
        self.assertTrue(r.show("bot", "anything the bot says"))
        self.assertTrue(pathguide.Reporter(verbose=True).show("tunnel", "INF anything"))
        first = r.hint("2026-11-23T13:56:17Z ERR Failed to initialize DNS local resolver error=i/o timeout")
        self.assertIn("Troubleshooting T9", first)
        self.assertIsNone(r.hint("ERR i/o timeout again"))  # once per problem, not on every line
        self.assertIsNone(r.hint("See docs/RUN-AND-TEST.md, Troubleshooting T3 already said it"))

    def test_start_dry_run_changes_nothing_and_needs_a_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "none.json"
            code, out = self.run_cli("--config", str(missing), "start", "--dry-run")
            self.assertEqual(code, 1)
            self.assertIn("setup", out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
