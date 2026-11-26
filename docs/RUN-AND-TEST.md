---
title: "Run and test PathGuide on Windows"
type: guide
tags: [pathguide, testing, setup]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[STATUS]]"
  - "[[TESTING]]"
  - "[[HARDWARE]]"
  - "[[INTEGRATION]]"
  - "[[GUARDIAN-DESIGN]]"
  - "[[alerts/README]]"
---

# Run and test PathGuide on Windows

| I want to... | Go to |
|---|---|
| run everything on one PC with a simulated wearer | **Start here**, just below |
| see which checks exist and what they should print | **Checks at a glance** |
| get a test SOS on a phone | section 2 |
| compile the firmware, or test the physical band | sections 3 and 4 |
| build the Windows desktop app, or connect it to the bot | section 5 and [[INTEGRATION]] |
| use the guardian app: demo, live data, sign-in, admin | section 6 |
| something went wrong | section 7, Troubleshooting |

## Start here: ten minutes, one PC

You need Windows with **Python 3.9+**, **Node.js 20+**, and **.NET 8.0 SDK+** (for the Windows C# desktop server), internet (for Telegram and the map), and a phone with Telegram.

1. In Telegram, send `/newbot` to **@BotFather**, follow the prompts, and keep the token it gives you.
2. From the repository folder, run the setup. It checks Python, Node.js and .NET SDK, creates `.env`, writes `alert-bot.json`, builds the guardian app, sets up `native/`, and builds the Windows C# desktop server (`Pathguide.exe`).

   ```powershell
   python tools/pathguide.py setup
   ```

3. Start the bot with a simulated wearer (on Windows this also launches `Pathguide.exe`; add `--no-server` to skip it). It prints a summary box for Telegram, caregivers, the app and the desktop server.

   ```powershell
   python tools/pathguide.py start --fake-device
   ```

4. Pair your phone: open your bot in Telegram and send `/start <pair code>`, typing the 6 digits in place of `<pair code>` with no brackets (for example `/start 123456`). The bot prints the code while nobody is paired, and it is in `.env` as `PATHGUIDE_PAIR_CODE`.
5. Open **`http://127.0.0.1:8787/`** on this PC. In the default sign-in mode the computer that runs the bot goes straight to the map (see "Do I have to sign in?" below). To see it on a phone, add `--tunnel` to the command in step 3, open the address it prints, send `/appcode` to the bot and type the 4 digits.
6. Make something happen from a second window: `python tools/pathguide.py send sos` (also `hazard` and `battery`), or `python tools/pathguide.py fake` for the keyboard version of the simulated wearer.
7. Stop everything with **Ctrl+C**.

### Do I have to sign in?

Set by `PATHGUIDE_AUTH_MODE` in `.env`. The default, `auto`, asks for a code only from phones and other computers.

| You open the app from | `auto` (default) | `always` | `off` |
|---|---|---|---|
| the computer that runs the bot, at `http://127.0.0.1:8787/` | no sign-in; shown as **This computer**, acting as the owner | a code is needed | no sign-in |
| a phone or another computer, including through a tunnel or a cloud host | a code from `/appcode` | a code is needed | refused |

- **What counts as "this computer":** the request comes from the loopback address **and** carries the host name `127.0.0.1` or `localhost` **and** none of the marks of a tunnel or proxy (`X-Forwarded-For`, `CF-Connecting-IP` and the like) **and** is not from another web page. A tunnel connects to the bot from the computer itself, so the address alone proves nothing: this was tested with a real Cloudflare tunnel, which gets the sign-in prompt (`python tools/e2e/tunnel_check.py`).
- Use **`open`** on a hosted showcase where nobody should have to sign in: everyone who opens the link is let in as the owner. Use **`always`** on a cloud host that holds real data. Use **`off`** only on a computer nobody else can reach: the bot then refuses everything that is not from this computer, and will not start if it listens on the network.
- A phone that signed in with a code is its own person (its Telegram name) even in `auto` mode. Only requests without a sign-in become "This computer".

### Checks at a glance

| Check | Command | Expected last lines | Needs |
|---|---|---|---|
| Alert bot, guardian API, admin, sign-in modes, settings | `python alerts/tests/test_alert_bot.py` | `Ran 87 tests` and `OK` | Python |
| The helper script | `python tools/test_pathguide.py` | `Ran 36 tests` and `OK` | Python |
| The guardian app's own logic | `cd mobile; npm test` | `pass 9`, `fail 0` | Node 24 |
| Guardian app in a browser: login, admin tabs, sign-out, and local mode | `python tools/e2e/guardian_flow.py` | `104 passed, 0 failed` | the app built (`setup` does it), Edge or Chrome |
| The Windows app's connector, noise relay & response log | `python tools/e2e/notifier_check.py`; `python tools/e2e/response_log_check.py` | `20 passed, 0 failed` and `24 passed, 0 failed` | the .NET SDK |
| A real tunnel does not get the "this computer" rule | `python tools/e2e/tunnel_check.py` | `PASS: the tunnel is treated as another computer` | internet, `cloudflared` (optional) |
| Firmware compiles | the `arduino-cli compile` command in section 3 | exit code `0` | Arduino CLI |
| Hotspot-off obstacle vibration | by hand, section 4 | the motor pulses at about 1 m | the band |

Python 3.13 can print an unclosed-socket `ResourceWarning` during test cleanup (REFACTOR A-04). A final `FAILED` or a traceback at exit needs investigation. The band bridge has its own check: `python alerts/tests/test_band_bridge.py` ends with `Ran 19 tests` and `OK`, and the band relay (phone noise to the band) has `python alerts/tests/test_band_relay.py`, which ends with `Ran 15 tests` and `OK`.

### Where the settings live (one file)

Everything you configure is in **one file at the top of the repository: `.env`**. `python tools/pathguide.py setup` creates it from `.env.example`; it holds secrets, and Git never commits it. Edit it with any text editor.

| What | Where it ends up | How |
|---|---|---|
| Telegram token, pair code, device key, port, sign-in mode, test data, admins, data folder | `.env` | you edit it, or `setup` fills the blanks |
| The Windows desktop app: bot address and device key | `%LOCALAPPDATA%\Pathguide\alert-bot.json` | `python tools/pathguide.py setup --windows-app` writes it from `.env` |
| The band's Wi-Fi name and password | `firmware/pathguide/secrets.h` | put them in `.env`, then `python tools/pathguide.py setup --firmware` writes it (it never replaces an existing file without `--force`) |
| A cloud host later | its settings page | the same `PATHGUIDE_...` names, see [[0007-deployment-and-device-integration|ADR-0007]] |

**For a local demo you edit one line.** The template `.env.example` is already set to the demo defaults (the sign-in mode `auto`, the bot listening only on this computer, the simulated wearer accepted), so after `setup` the only value that came from you is the token:

```
PATHGUIDE_BOT_TOKEN=<from @BotFather>
PATHGUIDE_PAIR_CODE=<generated>
PATHGUIDE_DEVICE_KEY=<generated>
```

The template says which of its values you supply, which `setup` generates, which are demo defaults, and what to change for a real band (`PATHGUIDE_ACCEPT_MOCK_EVENTS=false`) or a cloud host (`PATHGUIDE_AUTH_MODE=always`, `PATHGUIDE_LISTEN_HOST=0.0.0.0`, `PATHGUIDE_DATA_DIR`).

How a setting is chosen, strongest first: a real environment variable, then `.env`, then an older `alerts/config.json` if you still have one, then the built-in default. A blank value in `.env` means "not set" and never wipes out a value from a weaker source. If you already have a working `alerts/config.json`, `setup` copies its settings into `.env` and leaves the old file as it was; after that `.env` is the file to edit. Every setting is a variable named `PATHGUIDE_` plus the setting in capitals (the full list is `.env.example`).

### The helper script

```powershell
python tools/pathguide.py setup                          # first time, and after pulling updates (web + native + C# desktop server)
python tools/pathguide.py setup --windows-app --firmware # also write alert-bot.json and firmware/pathguide/secrets.h (--no-server skips C# build)
python tools/pathguide.py check                          # is everything ready? .NET SDK, Pathguide.exe, bot, and Telegram
python tools/pathguide.py start                          # bot + guardian app + Windows C# desktop server (--no-server skips Pathguide.exe)
python tools/pathguide.py start --fake-device --tunnel   # plus a simulated wearer and an HTTPS link for a phone
python tools/pathguide.py server                         # launch only the Windows C# desktop server (Pathguide.exe; builds if stale)
python tools/pathguide.py send sos                       # also: hazard, battery (or `python tools/pathguide.py fake` for interactive keys)
```

- **setup** checks Python, Node.js and .NET 8+ SDK, creates `.env` if missing, fills in blank keys, syncs `%LOCALAPPDATA%\Pathguide\alert-bot.json`, runs `npm install`/`npm run build` for `mobile/` and `native/`, and builds `server/Pathguide/Pathguide.csproj` (`Pathguide.exe`) on Windows unless `--no-server` or `--no-build` is passed. It never prints secrets or overwrites values you set.
- **check** reports what is ready on port 8787, `.NET SDK` and `Pathguide.exe` build status, local AI `Runtime/` + `Models/`, whether `alert-bot.json` matches `.env`, and Telegram (`--no-network` skips that). It spots an **old** bot and prints the stop command.
- **start** refuses to start next to an old bot, starts the bot, launches `Pathguide.exe` on Windows (unless `--no-server` is passed), optionally starts the simulated wearer, phone relay, native Expo server and tunnel, and prints a summary box. Ctrl+C stops everything it started (including `Pathguide.exe` and child `llama-server.exe`).
- **server** builds (if stale or `--build`) and launches only the Windows C# desktop server (`Pathguide.exe`). **fake** runs the interactive simulated wearer (`s` SOS, `o` offline, `b` low battery, `h` hazard, `q` quit).
- **After an update:** run `setup` (rebuilds web, native and C# server if their sources changed), then stop and restart with `start`. Python does not reload code, so a bot already running keeps the old version.

## 1. Run the first test on your PC

The path between `PS` and `>` in PowerShell is the current folder. If your prompt shows `PS C:\Users\First Last\Documents\Projects\pathguide>`, run the test directly below. If you opened a window elsewhere, first run `Set-Location -LiteralPath 'C:\Users\First Last\Documents\Projects\pathguide'` (use your own project path). Each copy of the project has its own `.env`.

```powershell
Get-Location
git status --short --branch
python --version
python .\alerts\tests\test_alert_bot.py
```

Use Python 3.9 or newer (if Windows knows `py` but not `python`, use `py -3`). The tests use the standard library, a local fake Telegram and temporary data: no bot token, phone or board needed, and no internet.

**Pass:** the last lines say `Ran 87 tests` and `OK`. They cover pairing, device-event validation, SOS acknowledgement and reminders, offline and recovery, battery and hazard alerts, live tracking, the guardian app's API (sign-in codes, sessions, admin and the owner rules, test data, the sign-in modes) and the settings loader. The other checks are in the table above.

## 2. Get a test SOS on a phone

1. Create the test bot and run `python tools/pathguide.py setup`, as in "Start here" steps 1 and 2.
2. In the first PowerShell window, start the bot and leave it running:

   ```powershell
   python tools/pathguide.py start
   ```

   Look for the summary box: **Telegram connected**, and the line `Nobody is paired yet`. On the phone, open your bot and send `/start <pair code>` (the 6 digits in place of `<pair code>`, no brackets). Wait for the pairing confirmation. The first person to pair becomes the **owner** (always an admin).

3. Open a second PowerShell window in the same folder (check with `Get-Location`). Start the simulated wearer there:

   ```powershell
   python tools/pathguide.py fake
   ```

4. In the fake-device window, look for `[MOCK MODE] heartbeat` lines ending in `ok`. Paired phones can receive real Telegram notifications during this demo. Press **Enter** after each key.

   **Whose location is on the map?** In this demo, `alerts/fake_device.py` sends coordinates from a preset walking route along real streets. The caregiver's phone receives those coordinates. Neither the phone nor the laptop supplies its own GPS position, so `/track` follows the route even when everyone is sitting still. **For a real wearer the location comes from the wearer's own phone, through Telegram Live Location, because the band has no GPS.** The owner opens **Admin > Caregivers > Wearer's phone > Make a wearer code**. The Admin page also shows a setup link: open it on the wearer's phone and tap Start, or have them send the bot `/initialize` and type the 6 digits when asked. A guided chat then walks them through it with numbered buttons (press 1 or 2) and optional voice messages, and puts a big SOS button at the bottom of the chat. By hand, they can send `/wearer <code>` (their 6-digit number in place of `<code>`, no brackets), then in the same chat tap Attach > Location > **Share My Live Location** (not "Send My Current Location", which is one pin) and allow precise and background location in the phone's settings. The map then follows that phone, the pin says so, and the band's connection is shown separately, so a moving phone never hides a disconnected band. `/sos` from that phone raises an SOS (the band has no SOS button yet), `/stoplocation` stops the sharing, `/unwearer` disconnects the phone and clears the position, and the owner can remove it from Admin. **Real-phone result:** the developer confirmed on 2026-11-26 that the location keeps updating with the screen locked and that route learning works, with no problems. Not recorded: how often Telegram sends updates, and the battery cost.

   | Where | Action | What you should see |
   |---|---|---|
   | Phone | Send `/status`, then `/where` | Online status and a location from the simulated route |
   | Fake device | Type `s` | The phone receives an SOS with a map pin and an **I'm responding** button |
   | Phone | Tap **I'm responding** | A message names the responder |
   | Fake device | Type `b` | A low-battery alert after the next heartbeat |
   | Fake device | Type `h` | A "[TEST] Obstacle warning" message. A second one within 60 s is held back |
   | Fake device | Type `o` and leave the bot running | An offline alert after about 90 to 100 seconds |
   | Fake device | Type `o` again after the offline alert | `device back online` in the bot window and the back-online message on the phone |

5. To finish, type `q` in the fake device and press **Ctrl+C** in the bot window. To stop a test phone receiving alerts, send `/unpair` while the bot is running (the owner cannot unpair until they hand ownership on with `/makeowner`).

If the fake device prints `FAILED 401`, see Troubleshooting T5. If heartbeats succeed but the phone stays silent, see T6. More commands, including live location, are in [[alerts/README]].

## 3. Compile the firmware on the PC

1. Check the toolchain. The project has built with Arduino CLI 1.6.0 and `esp32:esp32` core 4.0.0.

   ```powershell
   arduino-cli version
   arduino-cli config get directories.data
   arduino-cli core list
   ```

   On the configured project PC, expect `C:\arduino-data` and an `esp32:esp32` row. On a new Windows PC, install Arduino CLI and open a new PowerShell. For a fresh setup, the commands below install the tested core in a space-free path (a space in the Windows user name breaks the core's link step). Skip them on an already configured PC. [Arduino CLI installation](https://docs.arduino.cc/arduino-cli/installation/) · [Espressif board package](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html)

   ```powershell
   arduino-cli config init
   arduino-cli config set directories.data C:/arduino-data
   arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
   arduino-cli core update-index
   arduino-cli core install esp32:esp32@4.0.0
   ```

2. Create the private Wi-Fi header once. Put `PATHGUIDE_WIFI_SSID` and `PATHGUIDE_WIFI_PASSWORD` in `.env`, then run `python tools/pathguide.py setup --firmware`. (By hand instead: copy `firmware/pathguide/secrets.example.h` to `secrets.h` and edit the two values.) The example values suffice for a compile-only test; before running on hardware they must match the team's hotspot. `secrets.h` is gitignored.

3. Compile the active sketch. The build and Arduino data directories both need space-free paths on this PC.

   ```powershell
   arduino-cli compile --fqbn "esp32:esp32:esp32s3:PSRAM=opi,CDCOnBoot=cdc" --build-path C:/ard-build-run-guide firmware/pathguide
   $LASTEXITCODE
   ```

   **Pass:** the CLI prints sketch size and memory usage, then PowerShell prints `0`. Record the firmware as **compiled, not tested on device** until the team completes the bench check.

## 4. Test the physical band on a bench

1. The hardware tester confirms the board and motor wiring against [[HARDWARE]]. Connect the assembled band by USB. Run `arduino-cli board list` and identify its COM port. In Arduino IDE 2.x open `firmware/pathguide/pathguide.ino`, select **ESP32S3 Dev Module**, **OPI PSRAM**, **USB CDC On Boot enabled**, and the board's port. Choose **Upload**.
2. With the hotspot **off**, power-cycle the band on the bench. Move a flat target from beyond 1.5 m to about 1 m in front of the LiDAR and hold it steady. Expect a motor pulse after two consecutive valid close readings. At default settings repeated pulses are at least 1.5 seconds apart. Move the target away and check that pulses stop. If the motor stays silent at 1 m, record a failed check and resolve it before any walking trial.
3. Turn on the configured hotspot. Look for the band in the hotspot's connected devices, or for `Wi-Fi: connected, IP` on UART0 at 115200 baud. Switch the hotspot off for 30 seconds, repeat the obstacle check, then restore it. Expect local vibration during the outage and Wi-Fi reconnection without resetting the board. To send the band's readings and obstacle warnings to caregivers without the Windows app, run `python tools/pathguide.py band` in a second window: it only reads from the band, and the band serves one telemetry client at a time. Add `--ai` for the optional camera AI (steps in [[DEMO-KIT]]).
4. Record the firmware revision, board, distance, hotspot state and observed result in [[STATUS]]. For repeated trials, timing and the pre-demo checklist, use [[TESTING]].

## 5. Build the Windows desktop server

The x64 WinUI project targets .NET 8 on Windows (install **.NET 8.0 SDK or newer**). The original ten files are preserved in Git tag `server-intake-20261123` and `backups/server-before-refactor-20261126-090242/`. On 2026-11-26, all eight missing `BADGEv3` service files and UI assets were recovered from the read-only `Pathguide/win-x64/Pathguide.dll` into `server/BADGEv3/` and `server/Pathguide/Assets/` (discrepancies `D-1`–`D-6` recorded in [[REFACTOR]]), and the **Real-Time Response Log** (`ResponseSessionLogger.cs` + **Export CSV**) was added.

| Destination in this repo | Status |
|---|---|
| `server/Pathguide/Assets/` | Restored (`Pathguide.ico` and `BrandLogo.png`) |
| `server/BADGEv3/` | Restored (`SmolVlmClient.cs`, `SmolVlmServer.cs`, `VoiceAnnouncer.cs`, `NavigationGuardrails.cs`) |
| `server/BADGEv3/Streaming/` | Restored (`StreamClient.cs`, `Esp32AudioClient.cs`, `Esp32LidarClient.cs`, `StoplightWifiClient.cs`) |
| `server/BADGEv3/Runtime/` and `Models/` (or gitignored `Pathguide/win-x64/`) | Required locally for SmolVLM2 inference (~1.4 GB, gitignored; `Pathguide.csproj` copies whichever exists) |

**Recommended:** `python tools/pathguide.py setup` checks the .NET SDK, syncs `alert-bot.json`, and builds `Pathguide.exe` automatically; `python tools/pathguide.py start` (and `start --native`) launches it automatically (`--no-server` skips it), or run `python tools/pathguide.py server` for the desktop app alone. Direct .NET commands from the repo root also work:

```powershell
dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64
dotnet run --no-build --project server/Pathguide/Pathguide.csproj -p:Platform=x64
```

Build check on 2026-11-26 with .NET SDK 10.0.400 succeeded with **0 warnings, 0 errors**, producing runnable `Pathguide.exe` with `Assets/`, `Runtime/llama.cpp-vulkan/llama-server.exe`, and `Models/SmolVLM*-Q8_0.gguf`, and `python tools/e2e/response_log_check.py` passed (**24/24**, covering the response log and built-in `:8790` phone noise relay). On a complete installation, start the local AI, verify one saved image, and check live camera, LiDAR, voice, flashlight, phone-noise relay and stoplight equivalence on the real ESP32-S3 band + ESP32-C3 stoplight (still pending hardware test). Use [[PROTOCOL]] and [[TESTING]] for the wearable checks.

**Connecting the desktop app to the bot & phone noise relay:** `BotNotifier.cs` (`notifier_check.py` **20/20**) and `NoiseRelayServer.cs` (TCP `8790`, same `/health` + `/noise` contract as `band_relay.py`, obstacle-priority enforced) are now **wired directly into `MainWindow.xaml.cs`**. `python tools/pathguide.py setup` writes `%LOCALAPPDATA%\Pathguide\alert-bot.json` automatically on Windows, and `python tools/pathguide.py start --native` delegates port `8790` to `Pathguide.exe` so clicking **Connect ESP32** once shares the single physical band across AI, voice, auto-flashlight, response logs, phone mic alerts, and Guardian heartbeat/obstacle alerts with zero port conflict. Full details: [[INTEGRATION]] and [[DEMO-KIT]].

## 6. Run the guardian app

`mobile/` is an installable web app (Vite, TypeScript, Leaflet, OpenStreetMap tiles), built to `mobile/dist` and **served by the alert bot** at `http://127.0.0.1:8787/`. Design: [[GUARDIAN-DESIGN]]. It needs an internet connection for the map tiles.

### 6.1 The Mock mode demo (no bot needed)

Open `http://127.0.0.1:8787/?mock=1` (or, without the bot, run `cd mobile; npm run preview` and open `http://localhost:4173/?mock=1`). Expected:

- a **Mock mode** tag, a map you can pan and zoom (drag, scroll, the + and - buttons, pinch on a phone), and a blue pin that moves every 2 seconds along a dashed 405 m loop through Barcelona, P. Parada, J. Asinas and V. Cruz Streets. The loop is `tools/mock-route/route.json`, shared with the simulated wearer (regenerate it with `python tools/mock-route/fetch_route.py`, which needs internet);
- the panel (a bottom sheet on a phone, a floating panel on a laptop) shows the status, last update and battery, an alert feed, and mock buttons. **Trigger SOS** turns the chip and pin red and puts a red block at the top of the panel, visible even when the phone sheet is collapsed; **Acknowledge SOS** clears it and adds "Acknowledged by Guardian". **Obstacle** adds "about 90 cm ahead" (a repeat within 60 s adds nothing). **Low battery** adds an alert within 2 s. **Drop signal** turns the chip amber and the pin hollow after 6 s, and adds "Device offline" after 12 s; **Restore signal** adds "back online" (the real offline time is 90 s, shortened here for demos);
- the **theme button** under the zoom buttons cycles System, Light and Dark and remembers the choice. On a phone, tap or drag the grey handle: the panel goes minimized (header only), summary, and full alerts, and an open SOS stays visible in all three. On a laptop the chevron in the panel header minimizes and restores it;
- tapping an alert that has a position centers the map on it. **Exit Mock mode** returns to live data.

### 6.2 The live app

Start the bot as in "Start here" and open `http://127.0.0.1:8787/`.

- **On the computer that runs the bot** (default `auto` mode): no login page. The app opens on the map, with a **This computer** tag, no Sign out button, and an **Admin** button.
- **On a phone or another computer:** a centered dialog shows the privacy notice (tap **I understand**, once per phone), then **Sign in**. Send `/appcode` to the bot in Telegram, then type the 4 digits. A code works once, for 10 minutes, and 5 wrong guesses cancel every waiting code. The phone then stays signed in; **Sign out** is in the panel header. A tunnel link changes every time you start, so open the new one.
- With `--fake-device` running, a **Simulated wearer** tag shows (and the test buttons under Alerts: Trigger SOS, Obstacle, Low battery, for an admin) (the simulated wearer sends `source: "mock"`; real data has no tag), the chip says **Live**, and the pin walks the street loop.

Expected when you make things happen (`python tools/pathguide.py send hazard`, `battery`, `sos`, or the `fake` keys):

- within about 4 seconds the feed shows the hazard, low-battery and SOS entries. The same SOS also arrives on Telegram;
- **Acknowledge SOS** in the red block records who acknowledged (your Telegram first name for a signed-in phone, "This computer" locally), stops the reminders and tells every caregiver in Telegram. Acknowledging from Telegram clears the same SOS in the app;
- stopping the wearer for `PATHGUIDE_OFFLINE_AFTER_SEC` seconds (default 90) adds "Device offline" and the status line says so;
- stopping the bot makes the status line say "Cannot reach the server. Showing the last update". If the bot was never there, the app says "Cannot reach the guardian server" and offers **Preview in Mock mode**. It never drops into mock mode by itself, so a guardian cannot mistake a simulated wearer for the real one;
- for real use, set `PATHGUIDE_ACCEPT_MOCK_EVENTS=false` in `.env` (or turn **Accept test data** off on the Admin page): the simulated wearer then gets a 400 and cannot raise alerts.

### 6.3 Admin: set up and check a real run

1. Pair your own Telegram first: you become the **owner**, who is always an admin (you cannot be removed or `/unpair` until you hand ownership to another caregiver with `/makeowner` or **Make owner** in Admin). Open the app: on the bot's own computer you are in already; on a phone, send `/appcode` and sign in. The panel header shows **Admin**.
2. Open **Admin**. The **Setup** tab opens first. Work through its checklist until every row says OK, except "Events from the real device", which stays To do until the PathGuide server posts real events to the bot ([[INTEGRATION]]). The **Sign-in** row tells you which mode is active. Setup also explains which settings stay in `.env`.
3. Select **Device**, then press **Send a test message to Telegram**: every paired caregiver should receive it. This proves caregiver alerts reach Telegram.
4. For real use, turn **Accept test data** off in **Device**.
5. Select **Caregivers**. **Phones signed in** lists each phone; **Sign out** removes one. `/unpair` in Telegram removes all of a caregiver's phones and their admin rights (not for the owner).
6. **Device > Offline warning** sets how many seconds without a signal before caregivers are told the band is offline (30 to 3600, default 90). **Caregivers > Pair code** (owner only) makes a new code for new caregivers and shows it once; people already paired stay paired. Both are saved in `settings.json` in the data folder, so they last across restarts and win over `.env` until you delete that file.
7. The **Caregivers** tab lists everyone paired. **Make admin** gives a caregiver the Admin button (they get a Telegram message). Only the owner sees **Remove admin**. Admins listed in `PATHGUIDE_ADMIN_CHAT_IDS` are changed in `.env`.

The tabs and **Close** button stay visible while a section scrolls. Use Left/Right arrows on a tab to switch sections, Home/End to jump to the first/last tab, and Tab to enter the selected section. Escape closes Admin and returns focus to its button. Reopening starts at Setup.

**What is changed on the Admin page, and what stays in `.env`.** The page only changes what is safe to change while the bot runs and that means the same thing on a laptop and on a cloud host. Anything that decides who can reach the bot, or that holds a secret, stays in `.env` (or the host's settings page) and needs a restart, so a mistake on a web page can never lock you out or open the bot to the network.

| Setting | Where | Why |
|---|---|---|
| Test data (`PATHGUIDE_ACCEPT_MOCK_EVENTS`) | Admin page | Safe live switch. Local demo: on. Real band or cloud: off. |
| Offline warning (`PATHGUIDE_OFFLINE_AFTER_SEC`) | Admin page | Safe live number, 30 to 3600. |
| Pair code (`PATHGUIDE_PAIR_CODE`) | Admin page, owner only (also `.env`) | Useful on a cloud host where you cannot edit files, and to replace a code that leaked. Shown once, never listed. |
| Extra admins | Admin page (**Make admin**), or `PATHGUIDE_ADMIN_CHAT_IDS` | Already live. Admins from `.env` are changed there. |
| Telegram token (`PATHGUIDE_BOT_TOKEN`) | `.env` / host settings only | A secret. The page only says set or not set. |
| Device key (`PATHGUIDE_DEVICE_KEY`) | `.env` / host settings only | A secret shared with the Windows app. |
| Sign-in mode (`PATHGUIDE_AUTH_MODE`) | `.env` / host settings only | A wrong value from a web page could lock everyone out or let everyone in. Local demo: `auto`. Cloud: `always`. |
| Address and port (`PATHGUIDE_LISTEN_HOST`, `PATHGUIDE_LISTEN_PORT`) | `.env` / host settings only | Decide who can reach the bot, and take effect at start. Local: `127.0.0.1`. Cloud: `0.0.0.0`. |
| Data folder (`PATHGUIDE_DATA_DIR`) | `.env` / host settings only | Where the bot keeps its own files. Cloud: the lasting disk. |
| Windows app address (`PATHGUIDE_BOT_URL`) | `.env`, local only | Used by `setup --windows-app` on the laptop that runs the desktop app. |
| Band Wi-Fi (`PATHGUIDE_WIFI_SSID`, `PATHGUIDE_WIFI_PASSWORD`) | `.env`, local only, never on a host | Used by `setup --firmware` on the computer that flashes the band. |

### 6.4 The automatic checks for the app

```powershell
cd mobile; npm test; cd ..                       # the feed logic and the error hints (9 tests)
python tools/e2e/guardian_flow.py                # the app in a real browser against a real bot
python tools/e2e/notifier_check.py               # the Windows app's connector against a real bot
python tools/e2e/tunnel_check.py                 # optional: a real tunnel must NOT get the "this computer" rule
```

- **`guardian_flow.py`** starts a real bot with a **fake** Telegram (no real caregiver is messaged), serves the built app from it, and drives the app in headless Edge or Chrome (set `PATHGUIDE_BROWSER` to use another). Part one is `always` mode: login page first, privacy notice, a wrong code, the right code, a reload that stays signed in, the Admin tabs (keyboard navigation, fixed header, checklist, phones, caregivers with Make admin and Remove admin, test data switch, Telegram test message), Sign out, and a second guardian who is not an admin and is refused admin data. Part two is `auto` mode opened on the computer: no login page, the **This computer** tag, no Sign out, the Admin Sign-in row, an SOS acknowledged with no sign-in, and requests that only look local (a tunnel's name, a proxy header, another web page) being refused. Expected last line: `78 passed, 0 failed`.
- **`notifier_check.py`** compiles `BotNotifier.cs` for .NET 8, runs it against the real bot and checks both sides. Expected: `20 passed, 0 failed`.
- **`tunnel_check.py`** opens a real Cloudflare quick tunnel to a bot in `auto` mode and asks for guardian data through both doors: this computer's address must answer 200, the public tunnel address 401.

### 6.5 What has been checked, and what has not

Admin tabs rechecked on 2026-11-24: frontend build, 78 browser checks, and 21 helper tests. Visually checked all three tabs at phone and desktop widths in dark/light themes; new captures are in `screenshots/admin-tabs/` and `screenshots/pathguide-showcase/`. No real phone or band was used. Earlier full checks on 2026-11-23 used Windows, Python 3.13, Node 24, .NET SDK 10 building for .NET 8, headless Microsoft Edge:

- **Automated:** the totals in "Checks at a glance" all pass. The real tunnel check passes: this computer 200, the public address 401 for state and for admin data.
- **Real services:** Telegram accepts the bot token from this PC. On a real phone, pairing, SOS acknowledgement, the offline warning and the back-online message were confirmed earlier with the simulated wearer.
- **Looked at in screenshots (light and dark, phone-width and laptop layouts):** the mock demo in its states (live, no signal, SOS, sheet open), the login page, the Admin dialog, and a live run in which a script paired a phone and the bot's SOS, obstacle and low-battery events appeared in the app.
- **Confirmed by the developer on the PC:** the live app opens, sign-in with a Telegram code works, and the Admin button shows.

**Not checked:** the app on a real phone (touch drag of the handle, the iPhone home-screen app, the code box on a phone keyboard); real GPS; the low-battery and hazard messages on a real Telegram phone; the connector's hooks inside a real build of the desktop app (blocked on the missing files, S-01); anything with the physical band; the colour contrast values in the design.

## 7. Troubleshooting

The bot and the helper print a pointer such as `See docs/RUN-AND-TEST.md, Troubleshooting T3`. Find the heading with that id below. The ids never change, even when the text around them does.

### How do I know Telegram is set up?

Four checks, from weakest to strongest:

1. `python tools/pathguide.py check` prints `Telegram: connected as @yourbot (the bot token works)`. The token is valid and this computer can reach Telegram.
2. When the bot starts it prints `Telegram OK: connected as @yourbot`, and the helper repeats it in its summary box.
3. The bot prints `N caregiver(s) already paired`. A number above 0 means someone has paired.
4. **Admin, then Send a test message to Telegram** says `Sent to 2 of 2 caregivers` and the message appears on the phones. This is the only check that proves a message is really delivered.

### T1 Cannot reach Telegram

Seen as: `WARNING: can't reach Telegram yet`, or `getUpdates failed: <urlopen error ...>`.
Causes: no internet, a Wi-Fi sign-in page (captive portal), DNS or a firewall. Open `https://api.telegram.org` in a browser: it should answer with a short line of text. The bot keeps retrying with longer waits, so it recovers on its own when the network returns. The band's own obstacle warning never depends on any of this.

### T2 The bot token is missing or Telegram rejected it

Seen as: `Set PATHGUIDE_BOT_TOKEN in .env ...`, or `Unauthorized`, or `Not Found` from Telegram.
The token is empty, mistyped, or was regenerated. In Telegram open **@BotFather**, choose your bot, copy the token again, and paste it into `.env` as `PATHGUIDE_BOT_TOKEN=` (no spaces, no quotes needed). Or run `python tools/pathguide.py setup`, which asks for it with hidden typing. Then restart the bot.

### T3 Another program is using the same bot token

Seen as: `Conflict: terminated by other getUpdates request`.
Telegram lets only one program read a bot's messages. An old window running `alert_bot.py`, a second `pathguide.py start`, or a cloud copy is still alive. Find and stop all but one:

```powershell
Get-CimInstance Win32_Process -Filter "name='python.exe'" | Where-Object { $_.CommandLine -like '*alert_bot*' } | Select-Object ProcessId, CommandLine
Stop-Process -Id <ProcessId>
```

### T4 The port is already in use, or an old bot is running

Seen as: `Can't listen on 127.0.0.1:8787`, or the address shows `{"ok": false, "error": "not found"}`.
A bot started before an update keeps running the old code. `python tools/pathguide.py check` says so. Stop it, then start again:

```powershell
Get-NetTCPConnection -LocalPort 8787 -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess }
```

### T5 A config or data file problem

Seen as: `Can't read config ...`, `can't read caregivers.json`, `can't save ...`, `PATHGUIDE_AUTH_MODE=off needs ...`, or the simulated wearer printing `FAILED 401`.
A settings file has a mistake. In `.env` it is usually a value that should be a number or true/false (the message names the setting); an older `alerts/config.json` can have a missing quote or extra comma (`python -c "import json; json.load(open('alerts/config.json'))"` shows the line). A damaged data file is moved aside as `*.corrupt` and the bot starts empty, so pairings must be redone. `PATHGUIDE_AUTH_MODE=off` needs `PATHGUIDE_LISTEN_HOST=127.0.0.1`. `FAILED 401` means the device key the sender uses is not the bot's `PATHGUIDE_DEVICE_KEY`: restart both with `python tools/pathguide.py start`, and for the Windows app run `python tools/pathguide.py setup --windows-app`. `setup` fills in blank keys without touching what you set.

### T6 Nobody receives alerts

Seen as: `SOS: could not reach any caregiver on Telegram`, `send to ... failed`, or `Nobody is paired yet`.
Check in this order: (1) the bot says at least 1 caregiver is paired; if not, each person sends the bot `/start` and the pair code (`PATHGUIDE_PAIR_CODE` in `.env`); (2) the person pressed **Start** in the bot's chat and has not blocked it (`Forbidden`, `chat not found`); (3) the computer has internet (T1); (4) Admin, then **Send a test message to Telegram**. The Admin page's Caregivers list shows who is paired.

### T7 The app page is missing, or says it cannot reach the server

Seen as: `Guardian app is not built`, a `not found` page, or "Cannot reach the guardian server".
Run `python tools/pathguide.py setup` (it builds the app), restart the bot, and open the **root** address `http://127.0.0.1:8787/`, not `/event` (that one is for the PathGuide server, not a page). An old bot (T4) also gives `not found`. The address `http://localhost:4173/` has no bot behind it and can only show `?mock=1`. A page that says "Sign-in is turned off on this server" means the bot is in `off` mode and you are not on its own computer (T10).

### T8 The sign-in code does not work

Seen as: "That code did not work. Send /appcode in Telegram for a new one."
A code works once, for 10 minutes, and 5 wrong guesses cancel every waiting code. Send `/appcode` to the bot again and type the new 4 digits. If the bot answers "not paired", pair first with `/start` and the pair code. If you were the owner and `/unpair` was refused, that is on purpose.

### T9 The phone link (tunnel) has problems

Seen as: `[tunnel] ERR ... i/o timeout`, or the link does not open on the phone.
The temporary link changes every time you start, and a phone that installed the app from an old link must open the new one. A single DNS timeout line often recovers by itself: wait 30 seconds. If it stays down, stop and start again, try another network (some networks block the UDP traffic the link uses), and check that `python tools/pathguide.py check` shows `cloudflared is installed`. Run with `--verbose` to see everything the link prints.

### T10 I am asked to sign in when I should not be, or not asked when I should

Seen as: a login page on the computer that runs the bot, or an app that opens straight to the map somewhere you expected a code.
On the bot's own computer you skip sign-in only in `auto` or `off` mode, and only when you open **`http://127.0.0.1:8787/`** (or `localhost`). A login page there means you used the computer's network address or another name, came through a tunnel or proxy, or the mode is `always`. A phone or another computer is never skipped in `auto`. The bot prints its mode at start (`Guardian app sign-in: ...`), the Admin checklist has a **Sign-in** row, and `python tools/pathguide.py check` shows it. If you ever see a phone or a tunnel skip sign-in in `auto` mode, stop and run `python tools/e2e/tunnel_check.py`, and set `PATHGUIDE_AUTH_MODE=always` until it is understood.

### T11 Telegram says "Too Many Requests"

Seen as: `getUpdates failed: Too Many Requests: retry after 32`.

Telegram answered, so the internet works: it is asking this bot token to slow down. The bot now waits as long as Telegram names, so leave it alone for a minute.

1. Stop every other copy that uses this token: another computer, the hosted copy on Render, a Docker container, a second window. A token should run in one place.
2. Close this bot (Ctrl+C), wait one minute, and start it once: `python tools/pathguide.py start`.
3. Do not restart it again and again: each start asks Telegram for the bot's details and for new messages, and many starts in a minute cause this.
4. If it says `timed out` before this, see T1.

## Keep this guide current

When a change affects setup, a command, or an expected result, update that step in the same change. Rerun it from the project root and record the date, branch/commit (including any local firmware edits), tool versions, result and remaining phone or device checks in [[STATUS]] and in section 6.5 here. Keep measured response-time results in [[TESTING]]. The numbers in "Checks at a glance" are real totals; if a suite grows, change them here too.

## 8. Expo native listening app (2026-11-26 addition)

Build and local bench instructions are in [[NATIVE-APP]]. This separate `native/` app uses Expo, TypeScript and NativeWind, with a Kotlin Android microphone service. Earlier section 6 still describes the existing web app. One-command setup (`python tools/pathguide.py setup`; add `--android` with a USB-connected phone to install the APK) now prepares both the guardian web app and the native listening app (including `alerts/voice_band/` clips and Android prebuild), and `python tools/pathguide.py start --native` starts the bot, guardian app, PC noise relay (port 8790) and native Expo dev server together in one window. Standalone relay commands (`python tools/pathguide.py relay` and `python alerts/fake_phone.py crowd`) still work too. Stop the Windows band app and band bridge before using the relay.

From the repository root:

```powershell
Set-Location native
npm.cmd ci
npm.cmd run typecheck
npm.cmd test
npm.cmd run export:android
npm.cmd run test:engine
```

Expected: TypeScript exits 0, 5 Node checks pass, an Android JavaScript bundle exports, and 21 Kotlin engine/HTTP checks pass. The engine command also needs JDK 21 and Kotlin CLI 2.1.20+; setup is in [[NATIVE-APP]]. A JavaScript export is not an APK. Use `npm.cmd run android` with the Android SDK and an authorized USB-connected phone for a development build. Expo Go is a screen preview only. No Android phone was available for this session; locked-screen operation and one-second physical-output latency remain unverified. The latest native compilation result is at the end of [[STATUS]].
