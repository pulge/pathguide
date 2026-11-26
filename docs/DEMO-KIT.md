---
title: "PathGuide Demo Kit (Desktop Server, Web App and Native App)"
type: guide
tags: [pathguide, demo, setup, native, server]
created: 2026-11-24
updated: 2026-11-26
related:
  - "[[RUN-AND-TEST]]"
  - "[[NATIVE-APP]]"
  - "[[STATUS]]"
  - "[[INTEGRATION]]"
  - "[[TESTING]]"
  - "[[DEPLOY]]"
  - "[[WEARER-SETUP]]"
---

# PathGuide Demo Kit

Run the **Windows C# desktop server** (`Pathguide.exe` with SmolVLM2 local AI and the Real-Time Response Log), alert bot, guardian web app, PC noise relay, and native listening/guardian app (iPhone via Expo Go, or Android) from one Windows PC with **one setup command and one start command**. Each step names the repository file and line to open if you get blocked.

This is the short path. Everything else, with the reasons, is in [[RUN-AND-TEST]] and [[NATIVE-APP]]. A matching PDF export lives beside this file at `docs/PathGuide-Demo-Kit.pdf` (regenerated via `python tools/make_demo_kit_pdf.py`); if the two differ, this Markdown file in the repository wins. Line numbers are as of 2026-11-26: if a file was edited since, search for the heading instead.

## What you need

- A 64-bit Windows PC with **Python 3.9+**, **Node.js 20+** (Node 24 recommended for the native app), and **.NET 8.0 SDK or newer** (for building and launching the Windows C# desktop server `Pathguide.exe`), plus internet for first-time setup.
- The PathGuide repository folder. Every command below runs from its top folder, in Windows PowerShell.
- For local **SmolVLM2 AI vision** inside the Windows C# desktop server: copy the gitignored `Runtime/` (`llama-server.exe`) and `Models/` (`*.gguf`) folders from the team's `Pathguide/win-x64/` build into either `Pathguide/win-x64/` or `server/BADGEv3/` before running `setup` (the desktop window still builds and opens without them, and `setup` / `check` reports whether they are found).
- For the phone app on **iPhone or Android with Expo Go** (no JDK, Android Studio or USB cable needed): the free **Expo Go** app from the Apple App Store or Google Play.
- Optional, only for building/installing the custom **Android background-service APK** (`setup --android`): **JDK 21**, **Android Studio / Android SDK**, and an **Android phone** with USB debugging enabled.
- Optional, for remote off-Wi-Fi caregiver alerts and locked-screen wearer GPS (see **Optional: connect Telegram** below): a phone with **Telegram**, and optionally `cloudflared` (a free tunnel tool).

## Set up and run (default: local-only, no Telegram needed)

1. **Run one-command setup.** Defaults to **local-only mode (no Telegram)** — press **Enter** at the Telegram prompt (or pass `--no-telegram` to skip asking or clear an old token). Checks Python, Node.js and **.NET 8+ SDK**, creates `.env` (with a generated pair code and device key), syncs `%LOCALAPPDATA%\Pathguide\alert-bot.json`, builds the guardian web app (`mobile/`), installs the native app (`native/`), makes the relay's English voice clips (`alerts/voice_band/`), prebuilds Android (`native/android/`), builds the **Windows C# desktop server (`Pathguide.exe`)**, and checks for local AI `Runtime/` + `Models/`.

    `python tools/pathguide.py setup`

    **Optional flags:**
    - `--no-server` — skip building the Windows C# desktop server (`Pathguide.exe`).
    - `--expo-login` — sign in to Expo CLI in your browser (needed if Expo Go on your phone is signed into an Expo account; use the same account on both).
    - `--expo-register` — open Expo account sign-up (`https://expo.dev/signup`) in your browser, then sign in to Expo CLI.
    - `--no-expo-login` — skip the Expo account prompt.
    - `--android` — build and install the Android background-service APK onto a USB-connected phone (not needed for Expo Go).
    - `--no-native` — skip the `native/` phone app (sets up the web app, bot, and C# desktop server).
    - `--firmware` — write `firmware/pathguide/secrets.h` from your Wi-Fi settings in `.env` (add `--force` to replace an existing file).
    - `--windows-app` — write/refresh `%LOCALAPPDATA%\Pathguide\alert-bot.json` even when using `--no-build`.
    - `--no-telegram` — skip the Telegram prompt and clear any saved `PATHGUIDE_BOT_TOKEN` in `.env`.
    - `--telegram` — set or update an optional Telegram BotFather token (see **Optional: connect Telegram** below).
    - Blocked? `docs/RUN-AND-TEST.md` line 101 (the helper script), line 207 (Windows desktop server), or `docs/NATIVE-APP.md` for Android SDK setup.
2. **Start the system with one command.** Launches the local PathGuide alert bot, guardian web app, **Windows C# desktop server (`Pathguide.exe` with SmolVLM AI + Real-Time Response Log)**, PC noise relay, and Expo Go server (with a scannable QR code for iPhone/Android) in one window. The summary box prints a **Phone app code** (`PG-XXXX` for the Guardian tab) and a **Wearer setup code** (6 digits for in-app Wearer setup) — no Telegram required.

    `python tools/pathguide.py start --native`

    **Optional flags & other start commands:**
    - `python tools/pathguide.py start` — starts the bot, guardian web app, and **Windows C# desktop server (`Pathguide.exe`)** without the phone relay or Expo Go.
    - `python tools/pathguide.py server` — launches **only** the Windows C# desktop server (`Pathguide.exe`, building automatically if source files changed; add `--build` to force a rebuild).
    - `--no-server` — skip launching `Pathguide.exe` on this run (works with `start`, `start --native`, and `start --fake-device`).
    - `--fake-device` — demo without hardware (adds a simulated wearer on the map and a local `[SIMULATED BAND]` so you can test your phone right away).
    - `--fake-band` — simulate only the ESP32 band locally (no simulated wearer).
    - `--no-telegram` — force local-only mode for this run even if `.env` has a Telegram token (avoids token conflict with Render).
    - `--dev-client` — use custom dev-client mode for the installed Android APK instead of Expo Go QR.
    - `--band-ip <band-ip>` — connect to a specific real band IP, replacing `<band-ip>` without the brackets (for example `--band-ip 192.168.43.20`).
    - Need a fresh phone code later? In a second window run `python tools/pathguide.py code` (for `PG-XXXX` Guardian sign-in) or `python tools/pathguide.py code --wearer` (for a 6-digit Wearer setup code).
    - **Single ESP32 band owner:** on Windows, `start --native` runs the phone noise relay (port `8790`) **inside `Pathguide.exe`** and wires `BotNotifier` (`heartbeat` + `obstacle_close`) directly to the Guardian alert bot (`:8787`). Click **Connect ESP32** once in `Pathguide.exe` and SmolVLM2 AI, voice, auto-flashlight, response logs, phone mic alerts, and Guardian alerts all share the one band connection with zero port conflict! (Standalone `band_relay.py` is still used automatically for `--fake-device`, `--fake-band`, `--band-ip`, `--relay`, or `--no-server`.)
    - Blocked? `docs/RUN-AND-TEST.md` line 343 (port 8787 busy or an old bot running).
3. **Connect your phone (Role Picker -> Wearer Free Screen or Guardian).** Scan the QR code with iPhone Camera or Android Expo Go (or open the installed Android dev build). Both the PC relay IP and Guardian server IP auto-fill automatically.
    - **Wearer mode (double-tap anywhere on the Role Picker):** opens the button-free **Free Screen** gesture canvas with bundled Piper English voice guides (toggle **UI Mode** at top right for standard buttons). **Live Phone GPS** and **Familiar Route Learning** start ON automatically once paired; **Microphone** starts OFF until triple-tapped. Swipe right/left for the 5 spoken gesture instructions: (1) Emergency SOS — 7+ rapid taps, (2) Live Location & Routes — deliberate `L` shape down then right, (3) Instructions & Mute — swipe down `I`, double-tap to repeat, draw `O` to mute, (4) Microphone Alerts — triple-tap for loud sound & crowd alerts, (5) Status & Battery — 1 tap for quick status, hold or swipe up for full band/battery/alert status.
    - **Guardian mode (tap the top-right Guardian pill):** accept the one-time **Privacy & Terms** notice (reminding guardians to inform the wearer about default-ON live location and route learning), then type the printed `PG-XXXX` code to open the live map, SOS alerts, familiar routes and Admin panel.
4. **Open on this PC (optional)** at `http://127.0.0.1:8787/`. It goes straight to the map with no sign-in, shown as **This computer**. With `--fake-device` a **Simulated wearer** tag shows and the pin walks; without it the chip says **Not live** and the panel says **No one is live** until a phone shares its location.
    - Blocked? `docs/RUN-AND-TEST.md` line 362 (page missing) or 377 (sign-in prompt when it should not appear).
5. **Check the Windows C# desktop server & Real-Time Response Log.** In the `Pathguide.exe` window that launched with `start`, verify SmolVLM2 AI loads, use **Load Image**, **Camera**, or **Connect ESP32**, and watch the **REAL-TIME RESPONSE LOG** panel (live session uptime tracked separately from per-event `T_server` durations, People/Vehicles/Hazards/Objects counters, avg/p95/last stats, explicit `server-only` timing scope, and **Export CSV**).
6. **Trigger a test alert.** Use 7+ rapid taps (or the 2-step **Emergency SOS** button in UI Mode) on the phone, or in a second window run `python tools/pathguide.py send sos` (also `hazard` and `battery`). The Guardian map shows a red SOS block; tap **I'm responding**. With `--fake-device`, the buttons under Alerts in the app (**Trigger SOS**, **Obstacle**, **Low battery**) do the same.

Stop everything with **Ctrl+C** (cleanly stops the alert bot, relay, Expo server, `Pathguide.exe`, and its child `llama-server.exe`).

## Next: connect the real band (bridge confirmed on real band; relay untested on band)

The band bridge (`python tools/pathguide.py band`) was confirmed working with the real band on 2026-11-26; the PC noise relay (`--native` / `relay`) has passed fake-band tests but has not yet run on a real band. The band does not talk to the bot directly. Either the Windows desktop app, or the small band bridge in this repository, reads the band over Wi-Fi and sends events to the bot. The demo above skips all of this with a simulated wearer.

```
band (ESP32) --Wi-Fi--> band bridge, or the Windows desktop app --HTTP--> alert bot --> Telegram and the guardian app
```

**Part 1. Put the band on your Wi-Fi** (every step is in PowerShell, from the top folder):

1. In `.env`, set `PATHGUIDE_WIFI_SSID` and `PATHGUIDE_WIFI_PASSWORD` to your phone hotspot's name and password.
2. Run `python tools/pathguide.py setup --firmware`. It writes `firmware/pathguide/secrets.h` (never shared) and will not replace one that exists unless you add `--force`.
3. Connect the band by USB. In Arduino IDE 2.x open `firmware/pathguide/pathguide.ino`, choose **ESP32S3 Dev Module**, **PSRAM: OPI PSRAM**, **USB CDC On Boot: Enabled**, then the band's COM port, and press **Upload**.
4. Turn on the hotspot. The serial monitor (115200 baud) shows `Wi-Fi: connected, IP`.
    - Blocked? `docs/RUN-AND-TEST.md` line 169 (compile and upload, section 3) or 200 (bench test, section 4).

**Part 2. Send the band's alerts to the bot (works without the desktop app):**

1. Start the bot **without** the simulated wearer: `python tools/pathguide.py start`.
2. **In a second window, start the band bridge.** The PC must be on the **same hotspot** as the band; it finds the band on Wi-Fi automatically.

    `python tools/pathguide.py band`

    **Optional flags:**
    - `--ip <band ip>` — use if automatic discovery fails (some phone hotspots isolate clients); replace `<band ip>` without the brackets (for example `--ip 192.168.43.20`, from the serial monitor in Part 1).
    - `--close-cm <cm>` — change the close-obstacle threshold (default `120` cm).
    - `--ai` — also run the optional camera AI guess (needs the local SmolVLM server; add `--ai-url <address>` if not on port `8085`, for example `--ai-url http://127.0.0.1:9000`).
    - If it still fails, copy the lines that start with `[band]` and send them to the developer.
3. The window says `connected to the band`. In the app, Admin, Setup, the row "Events from the real device" turns OK, and Admin, Device shows the time of the last event.
4. Hold a flat object about 1 m in front of the LiDAR. Caregivers get "Obstacle warning ... about 90 cm ahead" in Telegram (the number is the real distance). The bridge decides "close" itself when two valid readings in a row are at or under 120 cm (change it with `--close-cm`), because the firmware the team flashed has no obstacle line of its own. The band vibrates by itself only with our newer firmware; with theirs the Windows app does that.
5. Stop it with **Ctrl+C**. Caregivers then see the band as offline after the offline timeout.
    - The band accepts **one** telemetry client: close the Windows desktop app first if it is connected. The bridge only reads from the band and sends it nothing, so the wearer's obstacle warnings never depend on it. To use a hosted bot, put its address in `PATHGUIDE_BOT_URL` in `.env`, and its device key in `PATHGUIDE_DEVICE_KEY`.
    - Blocked? `docs/RUN-AND-TEST.md` line 200 (section 4), or `docs/INTEGRATION.md` line 55.

**Part 2, other way: the Windows desktop server (`Pathguide.exe`):**

1. Make sure **.NET 8.0 SDK or newer** is installed, and place the team's `Runtime/` and `Models/` folders inside `server/BADGEv3/` or `Pathguide/win-x64/`.
2. Run `python tools/pathguide.py setup`. It checks the .NET SDK, writes `%LOCALAPPDATA%\Pathguide\alert-bot.json`, and builds `Pathguide.exe` (`0 warnings, 0 errors`, including the **Real-Time Response Log** + **Export CSV**).
3. Start everything with `python tools/pathguide.py start` (or run only the desktop app with `python tools/pathguide.py server`). On the same hotspot as the band, click **Connect ESP32** in `Pathguide.exe`.
    - Direct `.NET` commands also work: `dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64`, then `dotnet run --no-build --project server/Pathguide/Pathguide.csproj -p:Platform=x64`.
    - Blocked? `docs/INTEGRATION.md` line 55 (set it up), or `docs/RUN-AND-TEST.md` line 207 (build the desktop app, section 5).

**Optional: hazards the camera sees (off by default, an AI guess).** With the AI server running, add `--ai` to the same command: `python tools/pathguide.py band --ai`. The bridge then also reads the band's camera, asks the AI every 5 seconds whether it sees a vehicle, stairs or a crowd, and when two answers in a row say so, caregivers get "Possible vehicle nearby" (or stairs, or crowd) in Telegram and the app. The message says it is an AI guess.

1. Start the AI server first (either launch `Pathguide.exe` via `python tools/pathguide.py server`, or run `llama-server.exe` directly from `Pathguide/win-x64/`: `.\Runtime\llama.cpp-vulkan\llama-server.exe -m .\Models\SmolVLM2-500M-Video-Instruct-Q8_0.gguf --mmproj .\Models\mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf --port 8085`). Leave it running.
2. In the other window run `python tools/pathguide.py band --ai`. It says `camera AI is ON`, then `sees ...` whenever the answer changes. If your AI server uses another address, add `--ai-url <address>`, typing the address in place of `<address>` with no brackets (for example `--ai-url http://127.0.0.1:9000`).
3. Point the camera at a vehicle or stairs. After two answers in a row the bridge tells the bot.
    - The camera, like the telemetry, accepts **one** client: close the Windows app's camera view first. Streaming the camera adds load on the band's Wi-Fi; the band's own obstacle warning does not depend on it.
    - If it says `cannot get an answer from the AI`, the AI server is not running at that address.
    - **Not validated.** It has been tested only with a fake camera and a fake model, never on real pictures, and which hazards caregivers want is still the client's question (Q11). Expect misses and false alarms until it is checked with real pictures. Do not rely on it for safety.

**What still needs physical-hardware verification:**

- The band bridge works on the real band, but the **PC noise relay** and **native listening app** have not yet run on a real phone and real band together.
- The **Windows C# desktop server (`Pathguide.exe`)** now builds cleanly (`0 warnings, 0 errors`) with all eight recovered `BADGEv3` services, the **Real-Time Response Log**, wired `BotNotifier` (`20/20` checks), and the built-in `:8790` phone noise relay (`24/24` automated checks), so it acts as the single ESP32-S3 band owner; live equivalence testing against the original `Pathguide.exe` on the physical ESP32-S3 band and ESP32-C3 stoplight is still pending.
- Real-time response timings inside `Pathguide.exe` are explicitly labeled `server-only; band playback/vibration timing unavailable`; end-to-end physical speaker/motor timing must be measured on hardware (`docs/TESTING.md`).
- The bot receives `heartbeat`, `obstacle_close`, wearer phone GPS/battery/SOS, and (with `band --ai`) camera AI guesses. Physical band GPS, band battery telemetry, and a physical band SOS button are not yet present in hardware.

## Next: native listening app (iPhone via Expo Go, or Android dev build)

The `native/` app (Expo, TypeScript, NativeWind) listens on the wearer's phone microphone and sends `crowd` (sustained loud noise) or `spike` (sudden loud sound) events over local Wi-Fi to the PC relay on port `8790`. On an **Android dev build**, it runs our custom Kotlin microphone foreground service; on **iPhone (Expo Go)** or Android Expo Go, it runs in foreground live-test mode via `expo-audio`. No cloud service is used.

1. **Choose your phone path:**
    - **iPhone (Expo Go — fastest for live bench tests):** install **Expo Go** from the Apple App Store on your iPhone. No Mac or USB cable is needed. If you are signed into an Expo account in Expo Go on your phone, sign into the **same** account on this PC with `python tools/pathguide.py setup --expo-login` (or `--expo-register` to create one), or sign out in Expo Go. Run step 2 below and scan the printed QR code with your iPhone Camera. Keep the screen on while testing; locked-screen iOS operation still requires a custom native iOS build.
    - **Android phone (custom dev build for background Kotlin service):** connect the phone by USB with USB debugging enabled and authorized, then run `python tools/pathguide.py setup --android` once (or sideload `native/android/app/build/outputs/apk/debug/app-debug.apk`). Then start with `--dev-client` in step 2.
2. **Start everything in one window.** Stop `python tools/pathguide.py band` if it is running separately. Put the phone, PC and band on the same Wi-Fi/hotspot, then run:

    `python tools/pathguide.py start --native`

    On Windows, `Pathguide.exe` automatically hosts the `:8790` phone noise relay and `BotNotifier` alongside SmolVLM2 AI, voice, auto-flashlight and the **Real-Time Response Log** — click **Connect ESP32** once in `Pathguide.exe` and all features share the single band connection with zero port conflict. The summary box prints **Phone relay URL** (for example `192.168.43.10:8790`), **Guardian on phone** (`http://<PC-IP>:8787/`), and a **scannable QR code** (`exp://<PC-IP>:8081`) for Expo Go.
    - `--fake-device` or `--fake-band` — no physical band on hand; runs a local `[SIMULATED BAND]` on `127.0.0.1` via `band_relay.py` that logs every `MOTOR` pulse and received voice clip.
    - `--dev-client` — use with the installed Android dev build APK instead of Expo Go.
    - `--band-ip <band-ip>` — connect standalone `band_relay.py` directly to a specific real band IP without discovery (for example `--band-ip 192.168.43.20`).
3. **Connect the phone app.** Scan the QR code with your iPhone Camera (opens in **Expo Go**) or open the installed **PathGuide** Android app. Both the **PC relay address** and **Guardian** server address auto-fill automatically (editable if needed).
    - **Wearer mode (double-tap anywhere on the Role Picker):** opens the button-free **Free Screen** gesture canvas with bundled Piper English voice guides (toggle **UI Mode** at top right for standard buttons). Pair once with the printed 6-digit code (**Live Phone GPS** and **Familiar Route Learning** start ON automatically); **triple-tap** to turn on the **Microphone** for loud sound & crowd alerts (Instruction 4), 1-tap or hold/swipe-up for **Status & Battery** (Instruction 5), 7+ rapid taps for **Emergency SOS**, `L` shape for GPS toggle, and draw `O` to mute.
    - **Guardian mode (tap the top-right Guardian pill):** accept the one-time **Privacy & Terms** modal, then enter the printed `PG-XXXX` code to view the live location map, SOS alerts, familiar routes and Admin panel (`http://<PC-IP>:8787/`).
4. **Verify status and stop.** The app shows microphone, relay, band and speaker status separately. Stop from the app or the Android notification (**Stop listening**), and stop the PC window with **Ctrl+C**.
    - To test the relay from the PC without a phone microphone, run `python alerts/fake_phone.py crowd` or `python alerts/fake_phone.py spike` in a second window.
    - **Not yet verified on real hardware:** locked-screen listening reliability, battery drain, TalkBack/VoiceOver accessibility, and the 1-second decision-to-physical-output timing target require physical phone and real band bench tests (`docs/NATIVE-APP.md`).
    - Blocked? Open `docs/NATIVE-APP.md` for full Android SDK setup, Windows space-in-path notes, detector defaults and the physical-phone checklist.

## Optional: connect Telegram (remote caregiver alerts & locked-screen GPS)

The default setup above runs on local Wi-Fi without Telegram. Add Telegram whenever you want **remote off-Wi-Fi caregiver alerts** (SOS with map pin, offline, obstacle, route departure) or **locked-screen wearer GPS** via Telegram Live Location.

1. **Create the bot.** In Telegram, message **@BotFather**, send `/newbot`, follow the prompts, and keep the token it gives you.
    - Blocked? `alerts/README.md` line 35.
2. **Add the token to `.env`.** Paste the token when asked (typing is hidden):

    `python tools/pathguide.py setup --telegram`

    - Blocked? `docs/RUN-AND-TEST.md` line 328 if the token is rejected.
3. **Start with Telegram enabled.** Wait for the summary box to show Telegram connected (use one bot token in one place — stop Render or use a separate dev token):

    `python tools/pathguide.py start --native`

    - Add `--tunnel` to also open a temporary public HTTPS link for viewing the guardian web app from another network.
    - Blocked? `docs/RUN-AND-TEST.md` line 323 (cannot reach Telegram), 333 (same token used elsewhere), 343 (port 8787 busy or an old bot running).
4. **Pair your caregiver phone.** Open your bot in Telegram and send `/start <pair code>`, typing your 6 digits in place of `<pair code>` with no brackets (for example `/start 123456`). The bot prints the code while nobody is paired; it is also `PATHGUIDE_PAIR_CODE` in `.env`. For more caregivers, press **Make a new pair code** in Admin: it also shows a link to send them, and one tap on it pairs them. The owner can hand ownership to another caregiver (`/makeowner`, or **Make owner** in Admin) and then leave with `/unpair`; `/makeadmin` makes an admin.
    - Blocked? `docs/RUN-AND-TEST.md` line 134 (section 2, a test SOS on a phone) or 357 (nobody receives alerts).
5. **Sign in remotely on a phone (with `--tunnel`).** Open the `https` address `--tunnel` prints, send `/appcode` to the bot (nothing after it), and type the code it replies with, such as `PG-1140`, into the app. Stop the tunnel when you finish: the link is public while it runs.
    - Blocked? `docs/RUN-AND-TEST.md` line 372 (phone link) or 367 (code does not work).

## Optional: the hosted copy (nothing to install)

The same app runs online at **https://pathguide-njsr.onrender.com** (Render, free plan). It needs no sign-in: whoever opens the link is let in as the owner. It runs **without** the simulated wearer, so the map says **No one is live** until a real phone shares its location (pair one as in `docs/WEARER-SETUP.md`). The test buttons under Alerts raise simulated alerts, and **Load sample walks (demo)** under Admin, Device, Familiar routes shows the learned route. An UptimeRobot monitor keeps it awake, and every push to `main` redeploys it. Use one bot token in one place: stop the local bot while the hosted copy runs. Address, settings and how to update or switch it off: `docs/DEPLOY.md`.

**Optional: the wearer's phone.** The band has no GPS, so the real location comes from the wearer's own phone through Telegram Live Location. The phone sets itself up with a guided chat made for a person who cannot see the screen: numbered buttons (press 1 or 2) and optional voice messages. In the app: Admin, Caregivers, Wearer's phone, Make a wearer code. Then either open the link it shows on the wearer's phone and tap Start, or on the wearer's phone send the bot `/initialize` and type the 6 digits when asked. The guide then asks voice or text, walks through sharing the location, and puts a big SOS button at the bottom of the chat (it asks to be confirmed). `/sos` also raises an SOS, because the band has no SOS button yet. Screen by screen: `docs/WEARER-SETUP.md`. Without the wearer's phone the map shows no position, or the simulated walk during the demo. The developer confirmed on 2026-11-26 that this works on a real phone. Blocked? `docs/RUN-AND-TEST.md` line 153.

## Optional: test the wearer's location with the screen locked

Needs the bot running **without** the simulated wearer (`python tools/pathguide.py start`), your own phone paired as a caregiver, and the wearer's phone. Run it once on an Android phone and once on an iPhone. The developer reported on 2026-11-26 that it passed on a real phone with no problems, and that route learning works too.

1. On the PC, open the app and go to Admin, Caregivers, Wearer's phone, Make a wearer code.
2. On the wearer's phone, allow Telegram's location: **Always** (iPhone) or **Allow all the time** with battery set to **Unrestricted** (Android).
3. In the bot's chat, send `/initialize` and follow the numbered buttons, typing the 6 digits from Admin when asked (or open the setup link from Admin and tap Start).
4. Paperclip, Location, **Share My Live Location**, for 1 hour. Not "Send My Current Location".
5. Go outside, lock the screen, and walk about 5 minutes (at least 300 m) without unlocking.
6. Read the bot window. Each update prints `wearer phone location update`. **Pass:** gaps of about 2 minutes at most while locked, and the pin follows. **Fail:** the lines stop after the screen locks. Then Telegram does not work on that phone and a dedicated wearer app is needed.

Every permission, what to record and how to stop: `docs/INTEGRATION.md` line 128.

## Optional: the map learns the wearer's usual routes

The owner's switch is on by default, but nothing is recorded until the wearer says yes. It keeps only a rough map (28 m squares) and the day, never a trail with times, for 30 days.

1. Admin, Device, Familiar routes: check it says **On** (it is on by default).
2. The wearer says yes: press 1 at "Usual routes" in the setup guide, or send `/learnroutes`. For a demo with no wearer phone, skip this and use step 3.
3. Press **Load sample walks (demo)**. The map shows a blue corridor and an orange marker for a frequent place; name it in the list.
4. Show a departure: run the bot without the simulated wearer (`python tools/pathguide.py start`), set minutes to 0 in the same section, then run `python tools/pathguide.py send position 14.61 121.05`. Caregivers get "Away from familiar routes" in Telegram and the app's alert feed.
5. When you finish, press **Delete all route data** (press twice to confirm).

How it works, the limits and the privacy rules: `docs/GUARDIAN-DESIGN.md` section 15.

## The one settings file

Everything lives in `.env` at the top of the repository. For the default local demo, `setup` fills everything in automatically — no token required. Never share or screenshot this file.

| Setting | Demo value | Who sets it |
|---|---|---|
| `PATHGUIDE_BOT_TOKEN` | blank (local-only) or token from @BotFather | optional (`setup --telegram`) |
| `PATHGUIDE_PAIR_CODE` | 6 digits | setup generates it |
| `PATHGUIDE_DEVICE_KEY` | long random string | setup generates it |
| `PATHGUIDE_AUTH_MODE` | `auto` (this PC needs no code, phones do) | default, leave it |
| `PATHGUIDE_ACCEPT_MOCK_EVENTS` | `true` (simulated wearer allowed) | default, set `false` with the real band |

All other settings can stay blank or at their defaults. The offline timeout, the pair code (owner only) and test data can also be changed on the Admin page while the bot runs; the token, device key, sign-in mode and address stay in `.env`. The table of what lives where is in `docs/RUN-AND-TEST.md` at line 258. Open `.env.example` line 16 for the full list with comments.

## It worked if

- The start-up summary shows the Guardian app served, the **Desktop server (`Pathguide.exe`)** launched (on Windows), and (if Telegram is configured) Telegram connected.
- In `Pathguide.exe`, SmolVLM2 starts and **REAL-TIME RESPONSE LOG** records live uptime and per-event `T_server` durations (with **Export CSV**).
- The test SOS reaches the Guardian app (and Telegram if enabled) with a map pin and a red SOS block you can acknowledge.
- `python tools/pathguide.py check` reports `.NET SDK`, `Pathguide.exe`, `Runtime/` + `Models/`, and what is running, any time you are unsure.
- Only the **Wearer phone** battery shows (when paired from the native app); the physical **Bodyband** reports no battery yet, so it is never faked.
- Before a live demo, `python alerts/tests/test_alert_bot.py` and `python tools/test_pathguide.py` pass (`OK`), and `python tools/e2e/response_log_check.py` passes (`24 passed, 0 failed`). All checks and expected output: `docs/RUN-AND-TEST.md` line 63.

## If you are blocked

The bot's own messages print the same T-numbers. Open `docs/RUN-AND-TEST.md` at the line shown.

| What you see | Open | Line |
|---|---|---|
| Not sure Telegram is set up | `docs/RUN-AND-TEST.md` | 314 |
| T1 Cannot reach Telegram | `docs/RUN-AND-TEST.md` | 323 |
| T2 Token missing or rejected | `docs/RUN-AND-TEST.md` | 328 |
| T3 Same token used by another program | `docs/RUN-AND-TEST.md` | 333 |
| T4 Port 8787 busy, or an old bot still running | `docs/RUN-AND-TEST.md` | 343 |
| T5 Config or data file problem | `docs/RUN-AND-TEST.md` | 352 |
| T6 Nobody receives alerts | `docs/RUN-AND-TEST.md` | 357 |
| T7 App page missing, or cannot reach the server | `docs/RUN-AND-TEST.md` | 362 |
| T8 Sign-in code does not work | `docs/RUN-AND-TEST.md` | 367 |
| T9 Phone link (tunnel) problems | `docs/RUN-AND-TEST.md` | 372 |
| T10 Asked to sign in when you should not be, or the reverse | `docs/RUN-AND-TEST.md` | 377 |

An old bot left running answers with old behaviour or `not found`: run `python tools/pathguide.py check` first.

## More in the repository

| File | Open it for | Line |
|---|---|---|
| `docs/RUN-AND-TEST.md` | Full start guide, all checks, firmware compile (section 3), band bench test (section 4), Windows server (section 5), guardian app (section 6) | 28, 63, 169, 200, 207, 229 |
| `.env.example` | Every setting with comments | 16 |
| `docs/INTEGRATION.md` | Connecting the Windows desktop app to the bot | 55 |
| `docs/TESTING.md` | Pre-demo checklist | 74 |
| `docs/STATUS.md` | What is built, blocked, and next | 48, 63 |
| `AGENTS.md` | Project rules, including tagging a known-good build before a demo | 101 |
| `docs/DEPLOY.md` | The hosted demo: its address, what keeps it awake, how to update or switch it off | whole file |
| `docs/WEARER-SETUP.md` | Screen-by-screen guide to setting up the wearer's phone | whole file |
| `docs/NATIVE-APP.md` | Android native listening app build steps, detector defaults and real-phone bench checklist | whole file |
| `docs/ORCA-WORKFLOW.md` | Parallel agent worktrees (Orca and Antigravity/Gemini) and model/effort selection | whole file |

## Keep this kit current

A test keeps these line numbers honest: `python tools/test_pathguide.py` fails if a heading or line named here has moved. When you edit one of the files above, run it and update the numbers.
