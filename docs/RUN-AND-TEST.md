---
title: "Run and test PathGuide on Windows"
type: guide
tags: [pathguide, testing, setup]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[STATUS]]"
  - "[[TESTING]]"
  - "[[HARDWARE]]"
  - "[[alerts/README]]"
---

# Run and test PathGuide on Windows

**Start with step 1.** It exercises the caregiver alerts on one PC. Step 2 adds a real phone. Steps 3 and 4 cover firmware compilation and the physical band. Step 5 covers the partial desktop server delivery and the files needed for the camera-to-voice demonstration.

## 1. Run the first test on your PC

The path between `PS` and `>` in PowerShell is the current folder. If your prompt shows `PS C:\Users\First Last\Documents\Projects\pathguide>`, run the test directly below. If you opened a new window elsewhere, first run `Set-Location -LiteralPath 'C:\Users\First Last\Documents\Projects\pathguide'` (use your own project path on another PC). If you chose the separate `pathguide-test` clone, use that folder throughout the demo. Each copy has its own local bot configuration.

```powershell
Get-Location
git status --short --branch
python --version
python .\alerts\tests\test_alert_bot.py
```

Use Python 3.9 or newer. If Windows recognizes `py` instead of `python`, use `py -3` in the Python commands. The tests use the standard library, a local fake Telegram API and temporary pairing data. You can run them offline without a bot token, a phone or a board.

**Pass:** the last lines say `Ran 7 tests` and `OK`. These cover pairing, device-event validation, location/status, SOS acknowledgement and reminders, offline/recovery and battery alerts, and live tracking. Python 3.13 can print an unclosed-socket `ResourceWarning` during cleanup. A final `FAILED` or traceback at exit needs investigation.

## 2. Get a test SOS on a phone

1. Use a test bot and a phone with Telegram. In Telegram, send `/newbot` to **@BotFather**, follow the prompts and copy the token. The PC needs internet for this step.
2. In the first PowerShell window, run the setup. It creates `.env`, asks for the BotFather token (typing is hidden), and generates a pair code and a device key.

   ```powershell
   python tools/pathguide.py setup
   ```

   Keep the default `127.0.0.1` and port `8787` for this same-PC demo. Git ignores `.env`. You can open it in Notepad afterwards to change anything (see "Where the settings live" below).

3. In that window, run the bot and leave it running.

   ```powershell
   python .\alerts\alert_bot.py
   ```

   Look for `Listening for device events on http://127.0.0.1:8787/event`. On the phone, open your new bot and send `/start YOUR_PAIR_CODE`, replacing the last word with your code. Wait for the pairing confirmation.

4. Open a second PowerShell window. Use `Get-Location` to check its folder against the full path shown in the first window before you started the bot. If they differ, use `Set-Location -LiteralPath` followed by the first window's path in quotes. Then start the fake device using that copy's saved key.

   ```powershell
   python tools/pathguide.py start --fake-device
   ```

5. In the fake-device terminal, look for `[MOCK MODE] heartbeat` ending in `ok`. The label also appears at startup and when you send a test SOS. Paired phones can receive real Telegram notifications during this demo. Press **Enter** after each fake-device key.

   **Whose location is on the map?** In this demo, `alerts/fake_device.py` sends coordinates from a preset walking route. The caregiver’s phone receives those coordinates. Neither the phone nor the laptop supplies its own GPS position. Compare `/where` with the latest heartbeat in the terminal. The pin should be near those coordinates, and `/track` follows the route even when everyone is sitting still. Showing the wearer’s actual location requires GPS readings from the wearable.

   | Where | Action | What you should see |
   |---|---|---|
   | Phone | Send `/status`, then `/where` | Online status and a location from the simulated route |
   | Fake device | Type `s` | Phone receives an SOS with a map pin and an **I'm responding** button |
   | Phone | Tap **I'm responding** | A message names the responder |
   | Fake device | Type `b` | Low-battery alert after the next heartbeat |
   | Fake device | Type `o` and leave the bot running | Offline alert after roughly 90–100 seconds with the default settings |
   | Fake device | Type `o` again after the offline alert arrives | The bot terminal prints `device back online` on the next heartbeat and the phone receives the back-online message |

6. To finish, type `q` in the fake device and press **Ctrl+C** in the bot window. If a test phone should stop receiving future alerts, send `/unpair` while the bot is still running.

If heartbeats show `401`, check that both processes use the same device key and repeat steps 3 and 4 after editing the config. For a refused connection, check the listening address in the first terminal. If heartbeats succeed but the phone stays silent, check the pairing reply, PC internet, bot log and phone notifications. More commands, including live location, are in [[alerts/README]].

## 3. Compile the firmware on the PC

1. Check the toolchain. The project has built with Arduino CLI 1.6.0 and `esp32:esp32` core 4.0.0.

   ```powershell
   arduino-cli version
   arduino-cli config get directories.data
   arduino-cli core list
   ```

   On the configured project PC, expect `C:\arduino-data` and an `esp32:esp32` row. On a new Windows PC, install Arduino CLI and open a new PowerShell. For a fresh setup, the commands below install the tested core in a space-free path. Skip them on an already configured PC. [Arduino CLI installation](https://docs.arduino.cc/arduino-cli/installation/) · [Espressif board package](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html)

   ```powershell
   arduino-cli config init
   arduino-cli config set directories.data C:/arduino-data
   arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
   arduino-cli core update-index
   arduino-cli core install esp32:esp32@4.0.0
   ```

2. On a checkout with `firmware/pathguide/secrets.example.h`, create the private header once. The example values suffice for a compile-only test. Before running on hardware, edit `SECRET_WIFI_SSID` and `SECRET_WIFI_PASS` in **secrets.h** to match the team's hotspot. Earlier firmware revisions predate this header. Check your branch if the example is missing.

   ```powershell
   if (!(Test-Path .\firmware\pathguide\secrets.h)) {
       Copy-Item .\firmware\pathguide\secrets.example.h .\firmware\pathguide\secrets.h
   }
   ```

3. Compile the active sketch. The build and Arduino data directories both need space-free paths on this PC.

   ```powershell
   arduino-cli compile --fqbn "esp32:esp32:esp32s3:PSRAM=opi,CDCOnBoot=cdc" --build-path C:/ard-build-run-guide firmware/pathguide
   $LASTEXITCODE
   ```

   **Pass:** the CLI prints sketch size and memory usage, then PowerShell prints `0`. Record the firmware as **compiled, not tested on device** until the team completes the bench check.

## 4. Test the physical band on a bench

1. The hardware tester should confirm the board and motor wiring against [[HARDWARE]]. Connect the assembled band by USB. Run `arduino-cli board list` and identify its COM port. In Arduino IDE 2.x open `firmware/pathguide/pathguide.ino`, select **ESP32S3 Dev Module**, **OPI PSRAM**, **USB CDC On Boot enabled**, and the board's port. Choose **Upload**.
2. With the hotspot **off**, power-cycle the band on the bench. Move a flat target from beyond 1.5 m to about 1 m in front of the LiDAR and hold it steady. Expect a motor pulse after two consecutive valid close readings. At default settings repeated pulses should be at least 1.5 seconds apart. Move the target away and check that pulses stop. If the motor stays silent at 1 m, record a failed check and resolve it before any walking trial.
3. Turn on the configured hotspot. Look for the band in the hotspot's connected devices, or for `Wi-Fi: connected, IP` on UART0 at 115200 baud. Switch the hotspot off for 30 seconds, repeat the obstacle check, then restore it. Expect local vibration during the outage and Wi-Fi reconnection without resetting the board.
4. Record the firmware revision, board, distance, hotspot state and observed result in [[STATUS]]. For repeated trials, timing and the pre-demo checklist, use [[TESTING]].

## 5. Build the Windows desktop server

The x64 WinUI project targets .NET 8 on Windows. The original ten files are preserved in Git tag `server-intake-20261123`. The active project retains one copy of the byte-identical main-window code-behind. Ask the team for the following items from their working PC, preserving the directory layout.

| Destination in this repo | Required handoff |
|---|---|
| `server/Pathguide/Assets/` | Original assets, including `Pathguide.ico` and `BrandLogo.png` |
| `server/BADGEv3/` | `SmolVlmClient.cs`, `SmolVlmServer.cs`, `VoiceAnnouncer.cs`, `NavigationGuardrails.cs` |
| `server/BADGEv3/Streaming/` | `StreamClient.cs`, `Esp32AudioClient.cs`, `Esp32LidarClient.cs`, `StoplightWifiClient.cs` |
| `server/BADGEv3/Runtime/` and `server/BADGEv3/Models/` | Matching runtime and model files for inference, or the team's exact versions and setup instructions |

Build check on 2026-11-23 with .NET SDK 10.0.400 reached compilation and reported CS2001 for all eight linked C# files, plus WinUI markup compiler error WMC9999. Recheck the markup error once the source and assets are restored. From the repository root on Windows, build the project. After a successful build, launch the desktop window.

```powershell
dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64
dotnet run --no-build --project server/Pathguide/Pathguide.csproj -p:Platform=x64
```

On a complete installation, start the local AI and check one saved image first. With the PC and band on the same hotspot, check a camera frame, a valid LiDAR reading and an audible alert from the band. Repeat after a hotspot interruption. The fake device in step 2 only supplies caregiver events. Use [[PROTOCOL]] and [[TESTING]] for the wearable checks.

## 6. Run the guardian app starter (mock mode)

The starter in `mobile/` is a static installable web app (Vite, TypeScript, Leaflet, OpenStreetMap tiles). It shows a simulated wearer walking the same loop as `alerts/fake_device.py`. It has no backend, no real GPS and no push yet. Needs Node.js 20 or later and an internet connection for map tiles.

```powershell
cd mobile
npm install
npm run build          # type-checks and builds to mobile/dist
npm run preview        # serves on http://localhost:4173; add ?mock=1 for the simulated wearer
```

Open `http://localhost:4173/?mock=1`. Expected: a **Mock mode** tag, a map you can pan and zoom (drag, scroll, the + and - buttons, pinch on a phone), and a blue pin that moves every 2 seconds along a dashed 405 m loop that follows Barcelona, P. Parada, J. Asinas and V. Cruz Streets. The loop is `tools/mock-route/route.json`, shared with `alerts/fake_device.py`. Regenerate it with `python tools/mock-route/fetch_route.py` (needs internet). "Last update Ns ago" counts up between fixes. Press **Stop updates**: after about 6 seconds the pin turns grey and the status line says "Showing last known position". **Resume updates** restores it. Opening the page from a phone on the same Wi-Fi works over `http://<PC IP>:4173`. Installing it to the home screen normally needs HTTPS, so that step is untested.

The panel (a bottom sheet on a phone: tap the handle to open the alerts; a floating panel on a laptop) shows the status, last update and battery, an **alert feed**, and mock buttons (Drop signal, Trigger SOS, Obstacle, Low battery). Expected:
- **Trigger SOS** turns the chip and pin red and puts a red block at the top of the panel, visible even when the phone sheet is collapsed. Tap **Acknowledge SOS**: the block goes away, the feed shows "Acknowledged by Guardian" and a "Guardian is responding" line. It works once per SOS.
- **Obstacle** adds "about 90 cm ahead". Tapping it again within 60 s adds nothing.
- **Low battery** adds "Battery is low (15%)" on the next fix (within 2 s), once.
- **Drop signal** for 6 seconds turns the chip amber ("No signal") and the pin hollow with a dashed ring; after 12 seconds it adds "Device offline". **Restore signal** adds "back online". (The real offline time is 90 s; the mock is shortened for demos.)
- Tapping an alert that has a position centers the map on it.

Other controls to try in the demo (and in live mode): the **theme button** under the zoom buttons cycles System, Light and Dark and remembers the choice. On a phone, tap or drag the grey handle at the top of the panel: it goes minimized (header only), summary, and full alerts, and an open SOS stays visible in all three. On a laptop, the chevron in the panel header minimizes and restores it.

Run the feed tests with `npm test` in `mobile/` (Node 24, no extra packages).

Checked 2026-11-23: the first screen was confirmed on an iPhone (map, pin, stale label). For the feed, `npm run build` and `npm test` (5 tests: repeat suppression, one acknowledgement per SOS, newest-first order) pass. The first screen was later rebuilt to [[GUARDIAN-DESIGN]]; see the check below.

### Run the app with mock mode off (live data from the alert bot)

Live data is the default. Simulated data appears only when the address has `?mock=1` (the demo above). If the app cannot find a guardian server it says "Cannot reach the guardian server" and offers a **Preview in Mock mode** button; it never drops into mock mode on its own, so a guardian cannot mistake a simulated wearer for the real one. In the demo, **Exit Mock mode** goes back to live data.

1. Build the app: `cd mobile && npm run build`.
2. There is no app password to set. Use a pair code of at least 6 characters (`setup` generates one), because anyone who gets paired can ask for app codes.
3. Start the bot as in step 2 (**restart it after any update: a bot that is already running keeps the old code**, and its address then answers `not found`), then the fake device in a second window: `cd alerts && python fake_device.py --key <device_key>`.
4. In Telegram, pair as in step 2 and send `/appcode`. The bot replies with a code like `PG-4821`. Open `http://localhost:8787/` on the PC (or the phone's tunnel address) and read the privacy notice in the centred dialog and tap **I understand** (once per phone). A **Sign in** step follows in the same dialog: type the 4 digits once. These two steps and the Sign out button exist only in live mode; the `?mock=1` demo has no sign-in. The phone stays signed in. Expected:
   - a **Test data** tag shows (the fake device sends `source: "mock"`; real GPS data has no tag), the chip says **Live**, and the pin walks the street loop;
   - the status line shows "Last update Ns ago" and the battery, and the mock buttons are gone;
   - in the fake device window, press `h`, `b` and `s` with Enter. Within about 4 seconds the feed shows the hazard, low battery and SOS entries. The same SOS also arrives on Telegram;
   - tap **Acknowledge SOS** in the red block: the feed shows "Acknowledged by" and your Telegram first name, the reminders stop, and Telegram caregivers get the "is responding" message;
   - pressing `o` for about 15 seconds (use `offline_after_sec` to change it; the default is 90 s) adds "Device offline", and the status line says "Device offline. Showing last known position";
   - stop the bot: the status line says "Cannot reach the server. Showing the last update";
   - tap **Sign out** (top right of the panel, next to the status chip): the Sign in dialog comes back, and the old session no longer works (the same code cannot be reused; ask `/appcode` again).
   - for real use, set `PATHGUIDE_ACCEPT_MOCK_EVENTS=false` in `.env` (or turn it off on the Admin page): the fake device then gets a 400 and cannot feed the session.
5. For a phone, put an HTTPS tunnel in front of port 8787, for example `cloudflared tunnel --url http://localhost:8787`, and open the address it prints. Anyone who has that address can load the app, but only a signed-in phone gets data. Stop the tunnel when you finish.

Checked 2026-11-23: the bot's API, short codes (expiry, single use, cancelling after 5 wrong guesses, `/unpair`, restart), acknowledgement and app hosting pass 22 automated tests. Before the code sign-in was added, `curl` against a running bot with the fake device showed the page served, a 401 without credentials, and the fake device's street position. The code entry screen has not been looked at.

Checked 2026-11-23 (design build, headless Microsoft Edge screenshots, light and dark): mock mode on a 390 px-wide phone layout (live, no signal, SOS, sheet open) and on a laptop layout; the live screen with no server (privacy notice, "Cannot reach the server"); and a full live run, where a script paired a phone with a real code, sent a position, low battery, obstacle and SOS to the real bot, and the live screens showed all of it. The app's **Acknowledge SOS** reached the bot (the SOS closed and "Ana is responding" appeared in the feed). **Not yet checked on a real phone:** touch behavior, the iPhone home-screen app, and the real-GPS case.

### Where the settings live (one file)

Everything you configure is in **one file at the top of the repository: `.env`**. It is created from `.env.example` by `python tools/pathguide.py setup`, it holds secrets, and Git never commits it. Edit it with any text editor.

| What | Where it is written | How |
|---|---|---|
| Telegram bot token, pair code, device key, port, test data, admins, data folder | `.env` | you edit it, or `setup` fills the blanks |
| The Windows desktop app: bot address and device key | `%LOCALAPPDATA%\Pathguide\alert-bot.json` | `python tools/pathguide.py setup --windows-app` writes it from `.env` |
| The band's Wi-Fi name and password | `firmware/pathguide/secrets.h` | put them in `.env`, then `python tools/pathguide.py setup --firmware` writes it (it never replaces an existing file unless you add `--force`) |
| A cloud host later | its settings page | the same `PATHGUIDE_...` names, see [[0007-deployment-and-device-integration|ADR-0007]] |

How a setting is chosen, strongest first: a real environment variable, then `.env`, then the older `alerts/config.json` if you still have one, then the built-in default. A blank value in `.env` means "not set" and never wipes out a value from a weaker source. If you already have a working `alerts/config.json`, `setup` copies its settings into `.env` (and leaves the old file as it was); after that `.env` is the file to edit.

`python tools/pathguide.py check` tells you when the Windows app's key no longer matches the bot's, which is the usual cause of "401 bad device key".

### The easy way: one helper script

```powershell
python tools/pathguide.py setup                          # first time, and after pulling updates (creates and fills .env)
python tools/pathguide.py setup --windows-app --firmware # also write the Windows app's alert-bot.json and the firmware's secrets.h from .env
python tools/pathguide.py check                          # is everything ready? is the RIGHT bot running? does Telegram accept the token?
python tools/pathguide.py start                          # the bot, which also serves the app
python tools/pathguide.py start --fake-device --tunnel   # demo: simulated wearer + an HTTPS link for a phone
python tools/pathguide.py send sos                       # also: hazard, battery (a demo event on a running bot)
```

- **setup** checks Python and Node, creates `.env` from `.env.example` if it is missing (copying the settings of an older `alerts/config.json` into it, and asking for your BotFather token with hidden typing), and fills in only the blanks: a random device key and a 6-digit pair code. The public example values (`482193` and `change-this-...`) count as blanks and are replaced. It then runs `npm install` and `npm run build` only when needed. It never prints your token or device key and never overwrites a value you set.
- **check** says what is ready and what is running on port 8787, and asks Telegram whether the bot token works (`--no-network` skips that). If an **old** bot is still running (one started before an update), it says so and prints the command to stop it.
- **start** refuses to start next to an old bot, starts the bot, prints a summary box (Telegram connected or not, how many caregivers are paired, whether the app is served), hides the noisy lines from the phone link and the simulated wearer (`--verbose` shows them), adds a pointer to Troubleshooting under known problems, optionally the simulated wearer and a temporary phone link, and prints the addresses. Ctrl+C stops everything it started.
- **What to re-run after an update:** `python tools/pathguide.py setup` (rebuilds the app if the source changed), then stop and restart the bot. Python does not reload code, so a bot that is already running keeps the old version.

### Which address do I open?

Only **`http://localhost:8787/`**, the alert bot, which serves both the app and its data. The other address in these notes, `http://localhost:4173/`, is Vite's `npm run preview` file server. It serves the same built app but has no bot behind it, so it can only show the `?mock=1` demo (and "Cannot reach the guardian server" otherwise). It is not needed for real use; the Mock mode demo is also available at `http://localhost:8787/?mock=1`.

### Test the desktop-app connector (automatic)

```powershell
python tools/e2e/notifier_check.py
```

Needs the .NET SDK. It compiles `server/Pathguide/BotNotifier.cs` (the connector for the Windows desktop app) for .NET 8, runs it against the real bot with a fake Telegram, and checks what the bot received. Expected last line: `20 passed, 0 failed`. How to hook it into the app: [[INTEGRATION]].

### Test the sign-in and admin flow (automatic)

```powershell
cd mobile; npm run build; cd ..
python tools/e2e/guardian_flow.py
```

This starts a real alert bot with a **fake** Telegram (no real caregiver is messaged), serves the built app from it, and drives the app in headless Edge or Chrome (set `PATHGUIDE_BROWSER` to use another): login page first, privacy notice, a wrong code, the right code, a reload that stays signed in, the Admin dialog (checklist, phones, test data switch, Telegram test message), Sign out, and a second guardian who is not an admin and is refused admin data. It then checks the server side. Expected last line: `44 passed, 0 failed`. A failure prints which step broke.

### Set up and check a real run (admin)

1. Pair your own Telegram first: you become the **owner**, who is always an admin (you cannot be removed, and you cannot `/unpair`). Send `/appcode`, then sign in to the app with the 4 digits. The panel header now shows an **Admin** button.
2. Open **Admin**. Work through the **Setup** list until every row says OK, except "Events from the real device", which stays To do until the PathGuide server posts real events to the bot (see `alerts/README.md`).
3. Press **Send a test message to Telegram**: every paired caregiver should receive it. This proves caregiver alerts reach Telegram.
4. For real use, turn **Accept test data** off so the fake device cannot raise alerts.
5. **Phones signed in** lists each phone; **Sign out** removes one. `/unpair` in Telegram removes all of a caregiver's phones and their admin rights (not for the owner).
6. **Caregivers** lists everyone paired in Telegram. **Make admin** gives a caregiver the Admin button too (they get a Telegram message). Only the owner sees **Remove admin**. Admins listed in `config.json` (`admin_chat_ids`) are changed there.

Checked 2026-11-23: the bot passes 37 automated tests (roles, an owner who can never be removed, admins adding admins, admin-only access, no secrets in the overview, signing out a phone, the test data switch surviving a restart, the test message), and the browser flow above passes 44 checks. Screenshots of the login page and the Admin dialog were looked at in headless Edge. **Not yet checked on a real phone.**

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

Seen as: `Set bot_token in ...`, or `Unauthorized`, or `Not Found` from Telegram.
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

Seen as: `Can't read config ...`, `can't read caregivers.json`, `can't save ...`, or the simulated wearer printing `FAILED 401`.
A settings file has a mistake. In `.env` it is usually a value that should be a number or true/false (the message names the setting); an older `alerts/config.json` can have a missing quote or extra comma (`python -c "import json; json.load(open('alerts/config.json'))"` shows the line). A damaged data file is moved aside as `*.corrupt` and the bot starts empty, so pairings must be redone. `FAILED 401` means the device key the sender uses is not the bot's `device_key`: restart both with `python tools/pathguide.py start`. `python tools/pathguide.py setup` fills in blank keys without touching what you set.

### T6 Nobody receives alerts

Seen as: `SOS: could not reach any caregiver on Telegram`, `send to ... failed`, or `Nobody is paired yet`.
Check in this order: (1) the bot says at least 1 caregiver is paired; if not, each person sends the bot `/start` and the pair code (`PATHGUIDE_PAIR_CODE` in `.env`); (2) the person pressed **Start** in the bot's chat and has not blocked it (`Forbidden`, `chat not found`); (3) the computer has internet (T1); (4) Admin, then **Send a test message to Telegram**. The Admin page's Caregivers list shows who is paired.

### T7 The app page is missing, or says it cannot reach the server

Seen as: `Guardian app is not built`, a `not found` page, or "Cannot reach the guardian server".
Run `python tools/pathguide.py setup` (it builds the app), restart the bot, and open the **root** address `http://127.0.0.1:8787/`, not `/event` (that one is for the PathGuide server, not a page). An old bot (T4) also gives `not found`. The address `http://localhost:4173/` has no bot behind it and can only show `?mock=1`.

### T8 The sign-in code does not work

Seen as: "That code did not work. Send /appcode in Telegram for a new one."
A code works once, for 10 minutes, and 5 wrong guesses cancel every waiting code. Send `/appcode` to the bot again and type the new 4 digits. If the bot answers "not paired", pair first with `/start` and the pair code. If you were the owner and `/unpair` was refused, that is on purpose.

### T9 The phone link (tunnel) has problems

Seen as: `[tunnel] ERR ... i/o timeout`, or the link does not open on the phone.
The temporary link changes every time you start, and a phone that installed the app from an old link must open the new one. A single DNS timeout line often recovers by itself: wait 30 seconds. If it stays down, stop and start again, try another network (some networks block the UDP traffic the link uses), and check that `python tools/pathguide.py check` shows `cloudflared is installed`. Run with `--verbose` to see everything the link prints.

## Keep this guide current

When a change affects setup, a command, or an expected result, update that step in the same change. Rerun it from the project root and record the date, branch/commit (including any local firmware edits), tool versions, result and remaining phone or device checks in [[STATUS]]. Keep measured results in [[TESTING]].
