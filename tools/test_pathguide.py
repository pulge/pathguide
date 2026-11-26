"""Tests for tools/pathguide.py. Run: python tools/test_pathguide.py   (no network, no real bot, no Telegram)"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pathguide  # noqa: E402
from pathguide_alerts.config import read_env_file  # noqa: E402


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
    def setUp(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PATHGUIDE_")}
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        clean["LOCALAPPDATA"] = str(self.dir / "localappdata")  # the Windows app's folder is a temporary one
        patcher = mock.patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        firmware = mock.patch.object(pathguide, "FIRMWARE_DIR", self.dir / "firmware")
        firmware.start()
        self.addCleanup(firmware.stop)
        (self.dir / "firmware").mkdir()
        self.env = self.dir / ".env"
        self.config = self.dir / "config.json"

    def cli(self, *argv):
        """Run the helper against this test's own .env and config.json."""
        return self.run_cli("--env", str(self.env), "--config", str(self.config), *argv)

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

    def test_setup_creates_env_with_generated_keys_and_prints_no_secrets(self):
        code, out = self.cli("setup", "--bot-token", "999:VERY-SECRET-TOKEN", "--no-build")
        env = read_env_file(self.env)
        self.assertEqual(env["PATHGUIDE_BOT_TOKEN"], "999:VERY-SECRET-TOKEN")
        self.assertGreaterEqual(len(env["PATHGUIDE_DEVICE_KEY"]), 20)
        self.assertRegex(env["PATHGUIDE_PAIR_CODE"], r"^\d{6}$")
        self.assertNotIn("VERY-SECRET-TOKEN", out)
        self.assertNotIn(env["PATHGUIDE_DEVICE_KEY"], out)
        self.assertIn("generated device_key and pair_code", out)
        self.assertIn("PATHGUIDE_LISTEN_PORT=8787", self.env.read_text(encoding="utf-8"))  # the rest of the template is kept, with its comments
        self.assertIn("# PathGuide settings", self.env.read_text(encoding="utf-8"))

    def test_setup_keeps_what_is_already_set(self):
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=keep-me\nPATHGUIDE_PAIR_CODE=123456\n# my note\n", encoding="utf-8")
        self.cli("setup", "--no-build")
        env = read_env_file(self.env)
        self.assertEqual((env["PATHGUIDE_DEVICE_KEY"], env["PATHGUIDE_PAIR_CODE"]), ("keep-me", "123456"))
        self.assertIn("# my note", self.env.read_text(encoding="utf-8"))

    def test_setup_carries_an_older_config_json_into_env_and_leaves_it_alone(self):
        original = json.dumps({"bot_token": "111:FROM-OLD-CONFIG", "pair_code": "135790", "device_key": "old-real-key",
                               "listen_port": 8790, "accept_mock_events": False, "admin_chat_ids": ["5", "6"]})
        self.config.write_text(original, encoding="utf-8")
        code, out = self.cli("setup", "--no-build")
        env = read_env_file(self.env)
        self.assertEqual((env["PATHGUIDE_BOT_TOKEN"], env["PATHGUIDE_PAIR_CODE"], env["PATHGUIDE_DEVICE_KEY"]),
                         ("111:FROM-OLD-CONFIG", "135790", "old-real-key"))
        self.assertEqual((env["PATHGUIDE_LISTEN_PORT"], env["PATHGUIDE_ACCEPT_MOCK_EVENTS"], env["PATHGUIDE_ADMIN_CHAT_IDS"]), ("8790", "false", "5,6"))
        self.assertEqual(self.config.read_text(encoding="utf-8"), original)  # the old file is not touched
        self.assertNotIn("FROM-OLD-CONFIG", out)
        self.assertNotIn("generated", out)  # nothing needed generating: the old values were real

    def test_setup_does_not_carry_the_public_example_values(self):
        self.config.write_text(pathguide.EXAMPLE_CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
        self.cli("setup", "--bot-token", "1:t", "--no-build")
        env = read_env_file(self.env)
        example = json.loads(pathguide.EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        self.assertNotEqual(env["PATHGUIDE_PAIR_CODE"], example["pair_code"])
        self.assertNotEqual(env["PATHGUIDE_DEVICE_KEY"], example["device_key"])

    def test_windows_app_file_is_written_from_env_and_checked(self):
        self.cli("setup", "--bot-token", "1:t", "--no-build", "--windows-app")
        saved = json.loads((self.dir / "localappdata" / "Pathguide" / "alert-bot.json").read_text(encoding="utf-8"))
        env = read_env_file(self.env)
        self.assertEqual(saved, {"url": "http://127.0.0.1:8787", "deviceKey": env["PATHGUIDE_DEVICE_KEY"]})
        cfg = pathguide.load_config(self.config, env_file=self.env)
        self.assertEqual(pathguide.windows_app_state(cfg)[0], pathguide.OK)
        saved["deviceKey"] = "someone-changed-it"
        (self.dir / "localappdata" / "Pathguide" / "alert-bot.json").write_text(json.dumps(saved), encoding="utf-8")
        mark, text = pathguide.windows_app_state(cfg)
        self.assertEqual(mark, pathguide.WARN)
        self.assertIn("DIFFERENT", text)
        self.assertNotIn("someone-changed-it", text)  # keys are compared, never shown
        self.assertNotIn(env["PATHGUIDE_DEVICE_KEY"], text)

    def test_windows_app_file_uses_the_bot_address_from_env(self):
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=k\nPATHGUIDE_PAIR_CODE=123456\nPATHGUIDE_BOT_URL=https://pathguide.example.com\n", encoding="utf-8")
        self.cli("setup", "--no-build", "--windows-app")
        saved = json.loads((self.dir / "localappdata" / "Pathguide" / "alert-bot.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["url"], "https://pathguide.example.com")

    def test_firmware_secrets_are_written_escaped_and_never_overwritten_without_force(self):
        self.env.write_text('PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=k\nPATHGUIDE_PAIR_CODE=123456\n'
                            'PATHGUIDE_WIFI_SSID=My "Home" Wi-Fi\nPATHGUIDE_WIFI_PASSWORD=pa\\ss"word\n', encoding="utf-8")
        code, out = self.cli("setup", "--no-build", "--firmware")
        header = (self.dir / "firmware" / "secrets.h").read_text(encoding="utf-8")
        self.assertIn('#define SECRET_WIFI_SSID "My \\"Home\\" Wi-Fi"', header)
        self.assertIn('#define SECRET_WIFI_PASS "pa\\\\ss\\"word"', header)
        self.assertNotIn("pa\\ss", out)  # the password is not printed
        (self.dir / "firmware" / "secrets.h").write_text("// hand edited\n", encoding="utf-8")
        code, out = self.cli("setup", "--no-build", "--firmware")
        self.assertEqual((self.dir / "firmware" / "secrets.h").read_text(encoding="utf-8"), "// hand edited\n")
        self.assertIn("left alone", out)
        self.cli("setup", "--no-build", "--firmware", "--force")
        self.assertIn("SECRET_WIFI_SSID", (self.dir / "firmware" / "secrets.h").read_text(encoding="utf-8"))

    def test_firmware_secrets_need_both_wifi_settings(self):
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=k\nPATHGUIDE_PAIR_CODE=123456\nPATHGUIDE_WIFI_SSID=OnlyAName\n", encoding="utf-8")
        code, out = self.cli("setup", "--no-build", "--firmware")
        self.assertFalse((self.dir / "firmware" / "secrets.h").exists())
        self.assertIn("not both set", out)

    def test_the_effective_settings_follow_the_documented_order(self):
        self.config.write_text(json.dumps({"bot_token": "from-config", "listen_port": 1111}), encoding="utf-8")
        self.env.write_text("PATHGUIDE_BOT_TOKEN=from-env-file\n", encoding="utf-8")
        args = type("A", (), {"config": str(self.config), "env": str(self.env)})()
        cfg = pathguide.effective_config(args)
        self.assertEqual((cfg["bot_token"], cfg["listen_port"]), ("from-env-file", 1111))  # .env beats config.json; the rest still comes through
        with mock.patch.dict(os.environ, {"PATHGUIDE_BOT_TOKEN": "from-real-env"}):
            self.assertEqual(pathguide.effective_config(args)["bot_token"], "from-real-env")  # a real variable beats both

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

    def test_the_sign_in_mode_is_reported(self):
        for mode in ("auto", "always", "off"):
            text = " ".join(t for _, t in pathguide.config_findings({"bot_token": "t", "pair_code": "123456", "device_key": "k", "auth_mode": mode}))
            self.assertIn(f"sign-in mode is {mode}", text)
        st = pathguide.Status()
        st.feed("[22:00:00] Guardian app sign-in: auto. This computer skips it; phones, other computers and tunnels sign in with /appcode")
        self.assertEqual(st.auth, "auto")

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

    def test_band_needs_a_running_bot_never_shows_the_key_and_passes_the_ip(self):
        free = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        port = free.server_port
        free.server_close()
        self.env.write_text(f"PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=SECRET-DEVICE-KEY\nPATHGUIDE_PAIR_CODE=123456\nPATHGUIDE_LISTEN_PORT={port}\n", encoding="utf-8")
        code, out = self.cli("band", "--dry-run", "--ip", "192.168.43.20")
        self.assertEqual(code, 0)
        self.assertIn(f"127.0.0.1:{port}/event", out)
        self.assertIn("--ip 192.168.43.20", out)
        self.assertNotIn("--ai", out)   # the camera AI is off unless asked for
        code, out = self.cli("band", "--dry-run", "--ai", "--ai-url", "http://127.0.0.1:9000")
        self.assertEqual(code, 0)
        self.assertIn("--ai --ai-url http://127.0.0.1:9000", out)
        self.assertNotIn("SECRET-DEVICE-KEY", out)
        code, out = self.cli("band")  # nothing is listening on that port
        self.assertEqual(code, 1)
        self.assertIn("Run this command in another window first: python tools/pathguide.py start", out)
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=SECRET-DEVICE-KEY\nPATHGUIDE_PAIR_CODE=123456\nPATHGUIDE_BOT_URL=https://example.onrender.com/\n", encoding="utf-8")
        code, out = self.cli("band", "--dry-run")  # a hosted bot: its address is used, no local bot needed
        self.assertEqual((code, "https://example.onrender.com/event" in out), (0, True))

    def test_relay_needs_no_bot_or_settings_and_passes_the_ip(self):
        code, out = self.cli("relay", "--dry-run", "--ip", "192.168.43.20")
        self.assertEqual(code, 0)
        self.assertIn("band_relay.py --ip 192.168.43.20", out)
        code, out = self.cli("relay", "--dry-run", "--make-clips")
        self.assertEqual((code, "--make-clips" in out), (0, True))

    def test_start_native_dry_run_includes_bot_relay_and_expo(self):
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=k\nPATHGUIDE_PAIR_CODE=123456\n", encoding="utf-8")
        with mock.patch.object(pathguide, "app_is_built", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "native_present", return_value=True), \
             mock.patch.object(pathguide.shutil, "which", return_value="npm"):
            code, out = self.cli("start", "--native", "--band-ip", "192.168.43.20", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("alert_bot.py", out)
        self.assertIn("LAN 0.0.0.0", out)
        self.assertIn("band_relay.py --ip 192.168.43.20", out)
        self.assertIn("npm start (in native/)", out)
        with mock.patch.object(pathguide, "app_is_built", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "native_present", return_value=True), \
             mock.patch.object(pathguide.shutil, "which", return_value="npm"):
            code, out = self.cli("start", "--native", "--dev-client", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("npm run start:dev (in native/)", out)
        with mock.patch.object(pathguide, "app_is_built", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "native_present", return_value=True), \
             mock.patch.object(pathguide.shutil, "which", return_value="npm"):
            code, out = self.cli("start", "--fake-device", "--native", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("fake_band.py", out)
        self.assertIn("band_relay.py --ip 127.0.0.1", out)

    def test_private_ipv4_filter_rejects_loopback_and_public(self):
        for good in ("10.0.0.5", "172.16.0.1", "172.31.255.4", "192.168.43.10"):
            self.assertTrue(pathguide.is_private_ipv4(good), good)
        for bad in ("127.0.0.1", "8.8.8.8", "172.15.0.1", "172.32.0.1", "192.168.1.999", "not-an-ip"):
            self.assertFalse(pathguide.is_private_ipv4(bad), bad)

    def test_setup_expo_account_handles_signed_in_login_register_and_noninteractive(self):
        # Already signed in: reports username and does not run npx login
        out = io.StringIO()
        with mock.patch.object(pathguide, "native_deps_ready", return_value=True), \
             mock.patch.object(pathguide, "expo_whoami", return_value="demo-user"), \
             mock.patch.object(pathguide, "run_npx_in") as run_npx, \
             contextlib.redirect_stdout(out):
            self.assertTrue(pathguide.setup_expo_account(action=None, interactive=True))
        run_npx.assert_not_called()
        self.assertIn("signed in as demo-user", out.getvalue())

        # Non-interactive when logged out: never blocks on input() and prints the login command
        out = io.StringIO()
        with mock.patch.object(pathguide, "native_deps_ready", return_value=True), \
             mock.patch.object(pathguide, "expo_whoami", return_value=""), \
             mock.patch("builtins.input", side_effect=AssertionError("must not prompt non-interactively")), \
             contextlib.redirect_stdout(out):
            self.assertTrue(pathguide.setup_expo_account(action=None, interactive=False))
        self.assertIn("Run this command: python tools/pathguide.py setup --expo-login", out.getvalue())

        # Explicit --expo-login runs npx expo login
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=k\nPATHGUIDE_PAIR_CODE=123456\n", encoding="utf-8")
        with mock.patch.object(pathguide, "native_present", return_value=True), \
             mock.patch.object(pathguide, "native_deps_ready", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "expo_whoami", side_effect=["", "demo-user"]), \
             mock.patch.object(pathguide, "run_npx_in", return_value=True) as run_npx:
            code, text = self.cli("setup", "--no-build", "--expo-login")
        self.assertEqual(code, 0)
        run_npx.assert_called_once_with(pathguide.NATIVE, "expo", "login")
        self.assertIn("Expo CLI signed in as demo-user", text)

        # Explicit --expo-register runs npx expo register then npx expo login
        with mock.patch.object(pathguide, "native_present", return_value=True), \
             mock.patch.object(pathguide, "native_deps_ready", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "expo_whoami", side_effect=["", "new-user"]), \
             mock.patch.object(pathguide, "run_npx_in", return_value=True) as run_npx:
            code, text = self.cli("setup", "--no-build", "--expo-register")
        self.assertEqual(code, 0)
        self.assertEqual(run_npx.call_args_list, [
            mock.call(pathguide.NATIVE, "expo", "register"),
            mock.call(pathguide.NATIVE, "expo", "login"),
        ])
        self.assertIn("Expo CLI signed in as new-user", text)

        # Interactive prompt choice 'l' runs login; 's' skips
        out = io.StringIO()
        with mock.patch.object(pathguide, "native_deps_ready", return_value=True), \
             mock.patch.object(pathguide, "expo_whoami", side_effect=["", "prompt-user"]), \
             mock.patch("builtins.input", return_value="l"), \
             mock.patch.object(pathguide, "run_npx_in", return_value=True) as run_npx, \
             contextlib.redirect_stdout(out):
            self.assertTrue(pathguide.setup_expo_account(action=None, interactive=True))
        run_npx.assert_called_once_with(pathguide.NATIVE, "expo", "login")
        self.assertIn("Expo CLI signed in as prompt-user", out.getvalue())

    def test_fake_needs_a_running_bot_and_never_shows_the_key(self):
        free = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        port = free.server_port
        free.server_close()
        self.env.write_text(f"PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=SECRET-DEVICE-KEY\nPATHGUIDE_PAIR_CODE=123456\nPATHGUIDE_LISTEN_PORT={port}\n", encoding="utf-8")
        code, out = self.cli("fake", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn(f"127.0.0.1:{port}/event", out)
        self.assertNotIn("SECRET-DEVICE-KEY", out)
        code, out = self.cli("fake")  # nothing is listening on that port
        self.assertEqual(code, 1)
        self.assertIn("Run this command in another window first: python tools/pathguide.py start", out)

    def test_start_dry_run_changes_nothing_and_needs_a_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "none.json"
            code, out = self.run_cli("--env", str(Path(tmp) / "none.env"), "--config", str(missing), "start", "--dry-run")
            self.assertEqual(code, 1)
            self.assertIn("setup", out)

    def test_telegram_is_optional_in_setup_check_and_start(self):
        # Default setup (no flags) defaults to local-only mode without Telegram
        code, out = self.cli("setup", "--no-build")
        self.assertEqual(code, 0)
        self.assertIn("Telegram skipped (local-only mode)", out)
        env = read_env_file(self.env)
        self.assertFalse(env.get("PATHGUIDE_BOT_TOKEN"))
        self.assertGreaterEqual(len(env["PATHGUIDE_DEVICE_KEY"]), 20)
        # Interactive prompt defaults to 'n' (skip); typing 'y' asks for BotFather token
        with mock.patch.object(pathguide.sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", return_value=""), \
             mock.patch.object(pathguide.getpass, "getpass", side_effect=AssertionError("must not ask for token on default Enter")):
            code, out = self.cli("setup", "--no-build")
        self.assertEqual(code, 0)
        with mock.patch.object(pathguide.sys.stdin, "isatty", return_value=True), \
             mock.patch("builtins.input", return_value="y"), \
             mock.patch.object(pathguide.getpass, "getpass", return_value="555:INTERACTIVE-TOKEN"):
            code, out = self.cli("setup", "--no-build")
        self.assertEqual(code, 0)
        self.assertEqual(read_env_file(self.env)["PATHGUIDE_BOT_TOKEN"], "555:INTERACTIVE-TOKEN")
        self.assertNotIn("INTERACTIVE-TOKEN", out)
        # setup --no-telegram clears an existing bot token so local-only mode takes effect right away
        self.assertEqual(read_env_file(self.env)["PATHGUIDE_BOT_TOKEN"], "555:INTERACTIVE-TOKEN")
        code, out = self.cli("setup", "--no-build", "--no-telegram")
        self.assertEqual(code, 0)
        self.assertFalse(read_env_file(self.env).get("PATHGUIDE_BOT_TOKEN"))
        self.assertIn("cleared PATHGUIDE_BOT_TOKEN", out)
        with mock.patch.object(pathguide, "app_is_built", return_value=True), \
             mock.patch.object(pathguide, "app_is_stale", return_value=False), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "windows_app_state", return_value=None):
            code, out = self.cli("check", "--no-network")
        self.assertEqual(code, 0)
        self.assertIn("optional: local-only mode", out)
        with mock.patch.object(pathguide, "app_is_built", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"):
            code, out = self.cli("start", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("alert_bot.py", out)
        st = pathguide.Status()
        st.feed("[14:00:00] Telegram: OFF (local-only mode: no PATHGUIDE_BOT_TOKEN set; caregiver Telegram alerts are disabled)")
        st.feed("[14:00:00] Local phone sign-in code: PG-4821   (valid 10 min)")
        st.feed("[14:00:00] Local wearer code: 654321   (valid 10 min)")
        st.feed("[14:00:00] 0 caregiver(s) already paired. Ctrl+C to stop.")
        self.assertEqual((st.telegram[0], st.local_code, st.wearer_code, st.done.is_set()), ("off", "PG-4821", "654321", True))

    def test_windows_server_integration_in_setup_check_start_and_server_cmd(self):
        self.env.write_text("PATHGUIDE_BOT_TOKEN=t\nPATHGUIDE_DEVICE_KEY=k\nPATHGUIDE_PAIR_CODE=123456\n", encoding="utf-8")
        # start --dry-run includes Pathguide.exe by default on Windows and skips it with --no-server
        with mock.patch.object(pathguide, "app_is_built", return_value=True), \
             mock.patch.object(pathguide, "probe", return_value="none"), \
             mock.patch.object(pathguide, "server_present", return_value=True), \
             mock.patch.object(pathguide, "server_is_built", return_value=True):
            code, out = self.cli("start", "--dry-run")
            self.assertEqual(code, 0)
            if os.name == "nt":
                self.assertIn("Pathguide.exe", out)
            code, out_no = self.cli("start", "--no-server", "--dry-run")
            self.assertEqual(code, 0)
            self.assertNotIn("Pathguide.exe", out_no)
            if os.name == "nt":
                with mock.patch.object(pathguide, "native_present", return_value=True), \
                     mock.patch.object(pathguide.shutil, "which", return_value="npm"):
                    code, out_nat = self.cli("start", "--native", "--dry-run")
                self.assertEqual(code, 0)
                self.assertIn("built into Pathguide.exe on port 8790", out_nat)
                self.assertNotIn("band_relay.py", out_nat)
        # standalone server --dry-run shows build when stale and Pathguide.exe
        with mock.patch.object(pathguide, "server_present", return_value=True), \
             mock.patch.object(pathguide, "server_is_stale", return_value=True):
            code, out = self.cli("server", "--dry-run")
            if os.name == "nt":
                self.assertEqual(code, 0)
                self.assertIn("dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64", out)
                self.assertIn("Pathguide.exe", out)
        # setup_windows_server writes alert-bot.json, builds if stale, and reports AI runtime/models
        if os.name == "nt":
            out = io.StringIO()
            cfg = pathguide.load_config(self.config, env_file=self.env)
            env = read_env_file(self.env)
            with mock.patch.object(pathguide, "server_present", return_value=True), \
                 mock.patch.object(pathguide, "dotnet_ok", return_value=(True, ".NET SDK 10.0.400")), \
                 mock.patch.object(pathguide, "server_is_stale", side_effect=[True, False]), \
                 mock.patch.object(pathguide, "build_windows_server", return_value=True) as build_mock, \
                 mock.patch.object(pathguide, "server_is_built", return_value=True), \
                 mock.patch.object(pathguide, "server_runtime_models_ready", return_value=(True, True)), \
                 contextlib.redirect_stdout(out):
                self.assertTrue(pathguide.setup_windows_server(cfg, env))
            build_mock.assert_called_once()
            self.assertTrue((self.dir / "localappdata" / "Pathguide" / "alert-bot.json").is_file())
            self.assertIn("Pathguide.exe", out.getvalue())
            self.assertIn("SmolVLM models are ready", out.getvalue())


class DocsForPowerShellTest(unittest.TestCase):
    """The client runs Windows PowerShell 5.1 and the developer runs Git Bash. A command that only works in bash must not reach the docs."""

    def test_shared_docs_have_no_bash_only_commands(self):
        import re
        repo = Path(__file__).resolve().parents[1]
        files = [repo / "README.md", repo / "AGENTS.md", repo / "alerts" / "README.md", repo / ".env.example"]
        files += [p for p in (repo / "docs").rglob("*.md") if not p.name.endswith(".private.md")]
        bad = []
        for path in files:
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "&&" in line or re.match(r"\s*export \w+=", line) or "$(" in line or re.match(r"\s*\w+=\S+ (python|node|npm)\b", line):
                    bad.append(f"{path.relative_to(repo)}:{n}: {line.strip()[:90]}")
        self.assertEqual(bad, [], "these lines use bash-only syntax and fail in PowerShell 5.1 (use ';' or separate lines)")


class GuidedSetupWordsTest(unittest.TestCase):
    """The wearer's guided setup is for a person who cannot see the screen: plain words, numbered buttons, and voice clips that match."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "alerts"))
        from pathguide_alerts.texts import TEXT
        from pathguide_alerts.onboarding import VOICE_STEPS
        self.text, self.steps = TEXT, VOICE_STEPS
        self.repo = Path(__file__).resolve().parents[1]

    def test_every_numbered_button_says_its_number_first_and_everything_is_plain_text(self):
        import re
        buttons = {k: v for k, v in self.text.items() if re.fullmatch(r"ob_[a-z_]+_[1-3]", k)}
        self.assertGreaterEqual(len(buttons), 12)
        for key, label in buttons.items():
            self.assertTrue(label.startswith(key[-1] + ". "), f"{key}: '{label}' must start with its number")
        for key, value in ((k, v) for k, v in self.text.items() if k.startswith("ob_")):
            self.assertTrue(all(ord(c) < 128 for c in value), f"{key} has a symbol or emoji a screen reader would read out loud")

    def test_every_spoken_step_has_a_clip_that_matches_its_words(self):
        import hashlib
        manifest = json.loads((self.repo / "alerts" / "voice" / "manifest.json").read_text(encoding="utf-8"))
        stale = []
        for name in self.steps:
            clip = self.repo / "alerts" / "voice" / f"{name}.ogg"
            digest = hashlib.sha256(self.text["ob_" + name].encode("utf-8")).hexdigest()
            if not clip.is_file() or clip.stat().st_size < 1000 or manifest["clips"].get(name) != digest:
                stale.append(name)
        self.assertEqual(stale, [], "these clips are missing or no longer match their words: run python tools/make_voice_prompts.py")

    def test_the_wearer_texts_name_the_command_to_start(self):
        self.assertIn("/initialize", (self.repo / "docs" / "DEMO-KIT.md").read_text(encoding="utf-8"))


class RealBotProbeTest(unittest.TestCase):
    """The helper must recognise a REAL current bot in every sign-in mode. (In the default mode this computer is let in without a code, so the bot answers 200, not 401.)"""

    def test_a_real_bot_is_recognised_in_every_sign_in_mode(self):
        import tempfile
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "alerts" / "tests"))
        import alert_bot
        from test_alert_bot import FakeTelegram
        for mode in ("auto", "always", "off"):
            with tempfile.TemporaryDirectory() as d:
                tg = FakeTelegram()
                cfg = dict(alert_bot.DEFAULTS, bot_token="123:TEST", pair_code="482100", device_key="k", listen_port=0, telegram_api=tg.url,
                           poll_timeout_sec=1, auth_mode=mode, app_dir="", guardians_file=str(Path(d) / "g.json"),
                           data_file=str(Path(d) / "c.json"), settings_file=str(Path(d) / "s.json"))
                bot, server = alert_bot.start(cfg)
                try:
                    self.assertEqual(pathguide.probe(server.server_port), "new", mode)
                finally:
                    server.shutdown()
                    server.server_close()
                    bot.stop_event.set()
                    tg.server.shutdown()

    def test_somebody_elses_program_is_not_mistaken_for_the_bot(self):
        for status, body in ((200, {"hello": "world"}), (200, ["not", "a", "state"]), (500, {}), (404, {"ok": False, "error": "something else"})):
            server = stub_server(status, body)
            try:
                self.assertEqual(pathguide.probe(server.server_port), "other", (status, body))
            finally:
                server.shutdown()
                server.server_close()


class PrintedFixesTest(unittest.TestCase):
    """A message that tells a person to run something must say "Run this command" and give it, never a bare colon."""

    def test_the_desktop_app_messages_say_run_this_command(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"LOCALAPPDATA": d}):
            cfg = {"device_key": "k"}
            mark, text = pathguide.windows_app_state(cfg)  # no alert-bot.json yet
            self.assertIn("Run this command: python tools/pathguide.py setup --windows-app", text)
            target = Path(d) / "Pathguide" / "alert-bot.json"
            target.parent.mkdir()
            target.write_text("{not json", encoding="utf-8")
            self.assertIn("Run this command to write it again: python tools/pathguide.py setup --windows-app", pathguide.windows_app_state(cfg)[1])
            target.write_text(json.dumps({"deviceKey": "other"}), encoding="utf-8")
            self.assertIn("Run this command to copy the key from .env: python tools/pathguide.py setup --windows-app", pathguide.windows_app_state(cfg)[1])

    def test_no_printed_message_hides_its_command_behind_a_bare_colon(self):
        import re
        repo = Path(__file__).resolve().parents[1]
        bad = []
        for path in [repo / "tools" / "pathguide.py", repo / "alerts" / "alert_bot.py"] + list((repo / "alerts" / "pathguide_alerts").glob("*.py")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r": python tools/pathguide\.py", line) and "run this command" not in line.lower() and "Next:" not in line:
                    bad.append(f"{path.relative_to(repo)}:{n}: {line.strip()[:80]}")
        self.assertEqual(bad, [])


class DemoKitLinesTest(unittest.TestCase):
    """docs/DEMO-KIT.md tells a person which file and line to open when blocked. Those lines must still be the headings it names."""

    EXPECTED = [  # (file, line, the text that line must start with)
        ("docs/RUN-AND-TEST.md", 28, "## Start here"), ("docs/RUN-AND-TEST.md", 63, "### Checks at a glance"),
        ("docs/RUN-AND-TEST.md", 101, "### The helper script"), ("docs/RUN-AND-TEST.md", 134, "## 2. "),
        ("docs/RUN-AND-TEST.md", 153, "   **Whose location is on the map?**"), ("docs/RUN-AND-TEST.md", 169, "## 3. "),
        ("docs/RUN-AND-TEST.md", 200, "## 4. "), ("docs/RUN-AND-TEST.md", 207, "## 5. "), ("docs/RUN-AND-TEST.md", 229, "## 6. "),
        ("docs/RUN-AND-TEST.md", 258, "### 6.3 "), ("docs/RUN-AND-TEST.md", 314, "### How do I know Telegram is set up?"),
        ("docs/RUN-AND-TEST.md", 323, "### T1 "), ("docs/RUN-AND-TEST.md", 328, "### T2 "), ("docs/RUN-AND-TEST.md", 333, "### T3 "),
        ("docs/RUN-AND-TEST.md", 343, "### T4 "), ("docs/RUN-AND-TEST.md", 352, "### T5 "), ("docs/RUN-AND-TEST.md", 357, "### T6 "),
        ("docs/RUN-AND-TEST.md", 362, "### T7 "), ("docs/RUN-AND-TEST.md", 367, "### T8 "), ("docs/RUN-AND-TEST.md", 372, "### T9 "),
        ("docs/RUN-AND-TEST.md", 377, "### T10 "),
        (".env.example", 16, "# ====="), ("docs/INTEGRATION.md", 55, "## Set it up"), ("docs/TESTING.md", 74, "## 5. Pre-demo"),
        ("docs/STATUS.md", 48, "## Blocked on the team"), ("docs/STATUS.md", 63, "## Next steps"),
        ("docs/INTEGRATION.md", 128, "### The locked-screen location test"), ("AGENTS.md", 101, "5. **Keep a known-good build"), ("alerts/README.md", 35, "1. In Telegram, open **@BotFather**"),
    ]

    def test_every_line_the_kit_names_is_still_the_heading_it_names(self):
        repo = Path(__file__).resolve().parents[1]
        kit = (repo / "docs" / "DEMO-KIT.md").read_text(encoding="utf-8")
        moved = []
        for name, line, start in self.EXPECTED:
            lines = (repo / name).read_text(encoding="utf-8").splitlines()
            got = lines[line - 1] if line <= len(lines) else ""
            if not got.startswith(start):
                moved.append(f"{name} line {line}: expected '{start}', found '{got[:60]}'")
            self.assertIn(str(line), kit, f"{name} line {line} is not in docs/DEMO-KIT.md")
        self.assertEqual(moved, [], "a line named in docs/DEMO-KIT.md moved: update the kit and this list")


if __name__ == "__main__":
    unittest.main(verbosity=1)
