---
title: "Integrating the Windows desktop app with the alert bot and guardian app"
type: guide
tags: [pathguide, integration, server, alerts]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[ARCHITECTURE]]"
  - "[[PROTOCOL]]"
  - "[[0007-deployment-and-device-integration]]"
  - "[[RUN-AND-TEST]]"
  - "[[STATUS]]"
---

# Integrating the Windows desktop app with the alert bot and guardian app

## What the desktop app is

Read from `server/Pathguide/MainWindow.xaml.cs`, `Pathguide.csproj` and `UserPreferences.cs`:

- A WinUI 3 desktop program on .NET 8 for 64-bit Windows. It runs the AI model on the laptop and uses no internet itself.
- It connects to the band over TCP (camera, LiDAR, optional audio) after finding it, and to a separate stoplight device (its saved default port is 10002).
- Every `AnalysisIntervalSeconds` (default 3 s) it analyzes the newest frame. When a valid LiDAR reading is at or below `LidarSafeDistanceCm` (default 120 cm) it speaks "Obstacle very close... Stop" and forces an analysis, then stays quiet about proximity for 10 s.
- Its window code sends no `MOTOR` or `FLASH` command, but the linked `Esp32LidarClient` does: the client's compiled Windows app (the ignored `Pathguide/` folder at the repo root, received 2026-11-24, read-only) contains `BADGEv3.Streaming.Esp32LidarClient`, and its strings include `FLASH,0`, `FLASH,1` and `MOTOR,`. So the app is a second client of the band's telemetry port, and the band serves only one.
- The delivered window code has no GPS, SOS button handling or caregiver link. This patch adds the caregiver link for heartbeat and obstacle events; it does not add a location source or physical SOS support.

From the client's compiled Windows app (the ignored `Pathguide/` folder at the repo root, received 2026-11-24, read-only): it is a published build with no source (the `.cs` files are still missing), it uses discovery on UDP 8888 with camera 9999, audio 10000 and LiDAR and control 10001, it starts `llama-server.exe` from a llama.cpp Vulkan runtime, and it has no code that posts to the alert bot. Not confirmed, because the `BADGEv3` source files are missing: which AI runtime sits behind `SmolVlmServer` (a local llama.cpp server is a good guess), and the exact hotspot setup.

## How it connects

```
 band (ESP32)                 Windows laptop                                     caregivers
 camera, LiDAR  --Wi-Fi/TCP-->  Pathguide.exe (the desktop app)
 speaker       <--TCP---------  ├─ model, voice, LiDAR rule (unchanged, all local)
                                └─ BotNotifier  --HTTP POST /event-->  alert bot  ──>  Telegram
                                      (outbound only, never waits)         │
                                                                           └──>  guardian app (login, map, alerts, Admin)
```

The integration is **one outbound HTTP call**: `POST <bot address>/event` with the header `X-Device-Key` and a small JSON body ([[PROTOCOL]] sections 5 and 6.1). No port is opened on the laptop, so it works through the phone hotspot. The bot can be on the same laptop (`http://127.0.0.1:8787`) or in the cloud ([[0007-deployment-and-device-integration|ADR-0007]]); only the address changes.

`server/Pathguide/BotNotifier.cs` is the whole client. It is inert unless a device key is configured, never throws, never waits for the bot, drops events if the bot is down, and reports a problem once a minute. The wearer's voice and obstacle warnings do not depend on it ([[AGENTS]] rule 1).

## What is sent today, and what is not

| Event | Sent when | State |
|---|---|---|
| `heartbeat` | on every LiDAR reading, at most every 5 s | **ready**. It means "the band is alive and the laptop link is up". It carries no position yet |
| `hazard` `obstacle_close` with the distance | when the app speaks its "very close" warning | **ready**. Repeats inside 60 s are held back by the bot |
| position, battery | needs firmware to send `GPS,...` and `BATT,...` lines | **not yet**: firmware and the missing `Esp32LidarClient` must carry them. Then call `_bot?.Heartbeat(lat, lon, battery)` |
| `sos` | needs firmware to send `SOS` when the button is pressed | **not yet**: same. Then call `_bot?.Sos(lat, lon, battery)` |

The AI answer, the stoplight state and the camera are not sent. Which hazards caregivers should hear about is an open client question (Q11).

## Set it up

**The short version for the band and the app (Wi-Fi, upload, hook patch, build) is in [[DEMO-KIT]], "Next: connect the real band".** **Handoff status (2026-11-24):** the isolated C# connector passes 20 checks against the real Python bot with fake Telegram, and the hook patch still passes `git apply --check` against the delivered window code. The full desktop app remains unbuilt here because BADGEv3, assets, runtime and model files are missing. This is an integration package awaiting an on-site acceptance run, not a verified complete installation.

**No GPS on this prototype:** confirmed by the user on 2026-11-24. The current patch calls `Heartbeat()` without coordinates or battery. A clean bot receiving that event reports a connected device with no position; the app says "No one is live" (chip: Not live) and draws no wearer pin. The basemap's initial area is a default view, not a detected location. Demo coordinates come from `tools/mock-route/route.json`, used by the fake device and browser mock mode. OpenStreetMap supplies the map tiles, not the wearer's location. The location comes from the wearer's phone instead: the owner pairs it from Admin and the wearer shares Telegram Live Location with the bot, which is separate from this connector and does not need the desktop app (ADR-0008, [[PROTOCOL]] 6.7). Neither the hotspot nor the camera supplies a location, and opening the guardian app on a caregiver's phone does not locate the wearer.

**Before moving from demo to real use:** stop the fake device and turn off **Admin > Device > Accept test data**. Turning it off removes a simulated position and battery, and a real heartbeat never inherits a simulated position (fixed 2026-11-24, REFACTOR A-08, covered by tests). A restart still clears the in-memory feed of demo alerts. Do not reopen the browser-only `?mock=1` demo for a real run.

1. Make sure the device key is set in `.env` (`python tools/pathguide.py setup` generates one). Start the bot.
2. On the laptop that runs `Pathguide.exe`, run `python tools/pathguide.py setup --windows-app`. It writes `%LOCALAPPDATA%\Pathguide\alert-bot.json` from `.env`, and `python tools/pathguide.py check` later warns if the two keys stop matching. By hand, that file looks like this:

   ```json
   { "url": "http://127.0.0.1:8787", "deviceKey": "the PATHGUIDE_DEVICE_KEY from .env" }
   ```

   (Or set the environment variables `PATHGUIDE_BOT_URL` and `PATHGUIDE_DEVICE_KEY`.) If the bot runs on another computer, put its address in `.env` as `PATHGUIDE_BOT_URL` before running setup.
3. Add the hooks to the window code. They are five small additions, saved as a patch that has been checked to apply cleanly:

   ```powershell
   git apply server/Pathguide/alert-bot-hooks.patch
   ```

   They add a field, one line in the constructor, one in the LiDAR callback, one in the proximity response, and one in `Shutdown`.
4. Build and run the app (this needs the missing `BADGEv3`, assets and model files, see [[RUN-AND-TEST]] section 5). Connect the band.
5. Check it: sign in to the guardian app as the owner, open **Admin > Setup**. The row **Events from the real device** changes from To do to OK; **Device** shows the time of the last real event. This proves event delivery, not GPS availability. Walk the LiDAR toward an object: a Telegram message "Obstacle warning" arrives (without a `[TEST]` tag).
6. Stop band telemetry and check that the bot, while still running, sends the offline alert after the configured timeout. Restore telemetry and check recovery. Disconnect the bot and check that the band's local warnings and the desktop app's voice still work. Real position, measured battery and a physical SOS are separate acceptance items, currently unavailable in the delivered telemetry.

## What has been tested

- `python tools/e2e/notifier_check.py` compiles the same `BotNotifier.cs` for .NET 8 (warnings are errors), runs it against the **real bot** with a fake Telegram, and checks both sides. Result on 2026-11-23: 20 of 20 pass. It proves: events and positions arrive; a second heartbeat inside 5 s is skipped; the bot treats them as a real device; the Admin check turns OK; the caregiver gets the obstacle and SOS messages; posting returns in milliseconds; 50 events to a dead bot return at once and are reported once; a wrong key is reported once and the key is never logged; the notifier is off without a key.
- `git apply --check` passes for the patch against `MainWindow.xaml.cs` as received.

**Not tested:** the patch inside a real build of the app (the build is blocked on the missing files), and anything with the physical band. The first real run with the team's files is the first test of the three hooks in place.

## If something does not work

| You see | Meaning |
|---|---|
| The app's status line says "Caregiver alerts: the alert bot answered 401 ... bad device key" | `deviceKey` in `alert-bot.json` is not the bot's `device_key`. [[RUN-AND-TEST]] Troubleshooting T5 |
| "... the alert bot is not reachable" | the bot is not running, or the address is wrong. Troubleshooting T4 and T7 |
| "... answered 400 ... mock events are turned off" | something is sending `source: "mock"`. The desktop app never does; check for a simulated wearer |
| Nothing shows and no message | no `alert-bot.json` and no environment variables, so the notifier is off on purpose |
| Admin still says "To do" for real events | no heartbeat has arrived in 10 minutes: is the band connected to the app? |

## Other ways in, if the team's source cannot be rebuilt

The band could post `heartbeat` and `sos` to the bot over HTTPS by itself. That is a firmware change and a flash, and it removes the laptop link as the "alive" signal. Treat it as the fallback, not the plan. **Available now without their files:** `alerts/band_bridge.py` (`python tools/pathguide.py band`) reads the band's telemetry on TCP 10001 and sends the bot a `heartbeat` while it arrives and a `hazard` for each `LOCAL,OBSTACLE` or, when the firmware has none, when two valid readings in a row are at or under 120 cm. The team's shared `Sketch.ino` and `Camera.h` (Google Drive, checked 2026-11-24) are identical to the as-received firmware we imported (`baseline-20261123`), so the band they flashed most likely has no `LOCAL,OBSTACLE` line. It only reads, sends no position or battery, and the band accepts one telemetry client, so it cannot run beside the desktop app. With the optional camera AI (`python tools/pathguide.py band --ai`, off by default) it also reads the band's camera and asks the local vision model, and sends `vehicle_ahead`, `stairs_ahead` or `crowd_ahead` (an AI guess; the camera accepts one client too). The bridge and web app were confirmed working with the real band by the developer on 2026-11-26; the camera AI has not been validated on real pictures.

## Handoff confidence and the checks still to run (2026-11-24)

**What is solid.** The alert bot, the guardian app, the Windows app connector (20 checks against the real bot) and the wearer's phone logic (against a fake Telegram) pass their automated tests. Real Telegram was confirmed on a phone for pairing, SOS acknowledgement, offline and back online.

**What depends on the team.** The connection from the band to the bot goes through their desktop app. The connector and its five hook lines are tested, but have never been built into their app, because BADGEv3, the assets and the models were not delivered. Until it is built, the real band cannot make the bot show "connected", send an obstacle alert, or report anything to caregivers.

**Real-phone result (2026-11-26).** The developer confirmed that the wearer's location (ADR-0008) works on a real phone, including **with the screen locked**, and that route learning works, with no problems. Which phones and for how long were not recorded, and the automated tests still use a fake Telegram.

| Check | How | Pass |
|---|---|---|
| Wearer's phone pairs | Admin > Caregivers > Wearer's phone > Make a wearer code. Open the setup link on the wearer's phone and tap Start, or send the bot `/initialize` and type the 6 digits when asked (by hand: `/wearer <code>`, the 6 digits in place of `<code>`, no brackets) | The phone is told it is paired; Admin names it |
| Location appears | In that chat, Attach > Location > **Share My Live Location**; allow precise and background location | The pin shows in the app and `/where` in Telegram gives the same place |
| **Locked screen, Android and iPhone** | Lock the screen and walk about 5 minutes | The pin keeps moving. If it does not, the Telegram route fails and a dedicated wearer app is needed (ADR-0008) |
| Standing still | Stop for 3 minutes | Note how often updates arrive; the app marks the pin old after 120 s |
| Share ends | Let a short share run out | The pin goes old and shows its age; a new share restores it |
| Battery | One hour of sharing | Note the percentage used |
| Stopping | `/stoplocation`, `/unwearer`, and **Remove the wearer's phone** in Admin | Each stops or clears the position |
| `/sos` from the wearer's phone | Send `/sos` | Every caregiver gets the SOS with the phone's position; **I'm responding** works |
| Band connection (needs their app) | Build their app with the hooks, connect the band | Admin row **Events from the real device** turns OK |
| Obstacle alert (needs their app) | Walk the LiDAR toward an object | "Obstacle warning" reaches Telegram and the app |
| Offline and recovery (needs their app) | Stop band telemetry, then restore it | The offline alert after the timeout, then back online |
| Local warning without the bot | Stop the bot with the band running | The band's vibration and the app's voice still work (hard rule 1) |

The same steps are in the private review checklist; this table is the shared copy for the team.

### The locked-screen location test, step by step

Needs: the PC with the bot (kept awake, on the internet), and the wearer's phone (Android, then again with an iPhone). Telegram on the wearer's phone talks only to Telegram, so no tunnel and no second phone are needed: watch the app on the PC.

1. **PC.** Stop Sleep (Settings > System > Power > Screen and sleep: never, while plugged in). Run `python tools/pathguide.py check`, then start the bot **without** the simulated wearer: `python tools/pathguide.py start`. Keep that window visible.
2. **Pair a caregiver phone** (yours) so alerts and `/where` work: send the bot `/start <pair code>` (the 6 digits in place of `<pair code>`, no brackets).
3. **Open the app on the PC** at `http://127.0.0.1:8787/` (no sign-in on this computer). Open **Admin > Caregivers > Wearer's phone > Make a wearer code**. The code works once, for 10 minutes.
4. **Wearer's phone, permissions** (wording varies a little by phone):
   - **Android:** Settings > Apps > Telegram > Permissions > Location: **Allow all the time**, **Use precise location** on. Settings > Apps > Telegram > Battery: **Unrestricted** (not Optimized). Location switched on.
   - **iPhone:** Settings > Privacy & Security > Location Services > Telegram: **Always**, **Precise Location** on. Settings > General > Background App Refresh: on, and on for Telegram. Low Power Mode off.
5. **Wearer's phone, Telegram.** Open the bot's chat (a private chat, not a group). Open the setup link and tap Start, or send `/initialize` and type the 6 digits when asked. Follow the numbered buttons: voice or text, then sharing the location, then the SOS button. The phone is paired when the bot says so, and Admin names it.
6. **Start sharing.** In the same chat tap the paperclip (Attach) > **Location** > **Share My Live Location** (not "Send My Current Location") and choose **for 1 hour** (or longer if offered). Within seconds the bot replies "Live location received" (once per share), the app shows the pin, Admin says "Sharing live location", `/where` from the caregiver phone gives the place, and the bot window prints `wearer phone location update ...` lines.
7. **Baseline, screen on.** Go outside (GPS needs sky; indoors is unreliable). Walk 2 minutes with the screen on and Telegram open. Note how often the bot prints an update.
8. **The test, screen locked.** Press the power button so the screen is off, put the phone in a pocket, and walk about **5 minutes** in a loop of at least 300 m. Do not unlock it. Have someone watch the PC window (or check it when you return).
9. **Read the result.** In the bot window, each `wearer phone location update` line has a time. **Pass:** updates keep arriving during the locked minutes, with gaps of about 2 minutes at most while walking, and the pin on the app follows. **Fail:** the lines stop soon after the screen locks, or arrive in one burst when you unlock. A fail means the Telegram route does not work on that phone, and the fallback is a dedicated wearer app (ADR-0008).
10. **Also note, for each phone:** the gap between updates while standing still for 3 minutes (the app marks the pin old after 120 s), the battery percentage used in one hour, and what happens when a short share runs out (the pin goes old and shows its age; start a new share).
11. **Stop.** `/stoplocation` from the wearer's phone, then stop the share in Telegram. `/unwearer` (or **Remove the wearer's phone** in Admin) clears the position.
12. **Write it down** per phone: model, Android or iOS version, result, longest gap, battery used. Put the results in `docs/TESTING.md` section 4 (the log), so the team can see what was measured.
