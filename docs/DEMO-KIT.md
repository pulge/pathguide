---
title: "PathGuide Web App Demo Kit"
type: guide
tags: [pathguide, demo, setup]
created: 2026-11-24
updated: 2026-11-26
related:
  - "[[RUN-AND-TEST]]"
  - "[[STATUS]]"
  - "[[INTEGRATION]]"
  - "[[TESTING]]"
  - "[[DEPLOY]]"
  - "[[WEARER-SETUP]]"
---

# PathGuide Web App Demo Kit

Run the PathGuide alert bot and guardian app on one Windows PC in about ten minutes, with a simulated wearer, and show a test SOS arriving on a phone. Each step names the repository file and line to open if you get blocked. The setup below uses a simulated wearer. Connecting the real band is the next step, in the section "Next: connect the real band". The Windows desktop app is not connected in this demo.

This is the short path. Everything else, with the reasons, is in [[RUN-AND-TEST]]. The same kit is shared as a document for exporting to PDF; if the two differ, this file in the repository wins. Line numbers are as of 2026-11-24: if a file was edited since, search for the heading instead.

## What you need

- A Windows PC with **Python 3.9+** and **Node.js 20+**, plus internet.
- A phone with **Telegram**.
- The PathGuide repository folder. Every command below runs from its top folder, in PowerShell.
- Optional, only for the phone view: `cloudflared` (a free tunnel tool).

## Set up

1. **Create the bot.** In Telegram, message **@BotFather**, send `/newbot`, follow the prompts, and keep the token it gives you.
    - Blocked? `alerts/README.md` line 35.
2. **Run setup.** Paste the token when asked (typing is hidden). It creates `.env` with a generated pair code and device key, then builds the guardian app.

    `python tools/pathguide.py setup`

    - Blocked? `docs/RUN-AND-TEST.md` line 101 (the helper script), or line 328 if the token is rejected.
3. **Start the bot with a simulated wearer.** Wait for the summary box to show Telegram connected.

    `python tools/pathguide.py start --fake-device`

    - Blocked? `docs/RUN-AND-TEST.md` line 323 (cannot reach Telegram), 333 (same token used elsewhere), 343 (port 8787 busy or an old bot running).
4. **Pair your phone.** Open your bot in Telegram and send `/start <pair code>`, typing your 6 digits in place of `<pair code>` with no brackets (for example `/start 123456`). The bot prints the code while nobody is paired; it is also `PATHGUIDE_PAIR_CODE` in `.env`. For more caregivers, press **Make a new pair code** in Admin: it also shows a link to send them, and one tap on it pairs them. The owner can hand ownership to another caregiver (`/makeowner`, or **Make owner** in Admin) and then leave with `/unpair`; `/makeadmin` makes an admin.
    - Blocked? `docs/RUN-AND-TEST.md` line 134 (section 2, a test SOS on a phone).
5. **Open the app** on this PC at `http://127.0.0.1:8787/`. It goes straight to the map with no sign-in, shown as **This computer**. With the simulated wearer a **Simulated wearer** tag shows and the pin walks; without it the chip says **Not live** and the panel says **No one is live** until a phone shares its location.
    - Blocked? `docs/RUN-AND-TEST.md` line 362 (page missing) or 377 (sign-in prompt when it should not appear).
6. **Trigger an alert.** In a second window run `python tools/pathguide.py send sos` (also `hazard` and `battery`). Telegram shows the alert with a map pin; tap **I'm responding**. With the simulated wearer, the buttons under Alerts in the app (**Trigger SOS**, **Obstacle**, **Low battery**) do the same.
    - Blocked? `docs/RUN-AND-TEST.md` line 357 (nobody receives alerts).
7. **Optional, see it on a phone.** Add `--tunnel` to the command in step 3, open the https address it prints, send `/appcode` to the bot (nothing after it), and type the code it replies with, such as `PG-1140`, into the app. Stop the tunnel when you finish: the link is public while it runs.
    - Blocked? `docs/RUN-AND-TEST.md` line 372 (phone link) or 367 (code does not work).

Stop everything with **Ctrl+C**.

## Next: connect the real band (confirmed working on the band)

This part has not been tried with a real band yet, so your first run is the real test: if it does not work, send the lines that start with `[band]` to the developer. The band does not talk to the bot directly. Either the Windows desktop app, or the small band bridge in this repository, reads the band over Wi-Fi and sends events to the bot. The demo above skips all of this with a simulated wearer.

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
2. In a second window run `python tools/pathguide.py band`. The PC must be on the **same hotspot** as the band, and it finds the band on the Wi-Fi by itself (some phone hotspots stop devices from seeing each other: if it never finds the band, use the address below, or try another hotspot). If it cannot, run `python tools/pathguide.py band --ip <band ip>`, typing the band's address in place of `<band ip>` with no brackets (for example `python tools/pathguide.py band --ip 192.168.43.20`). The address is the one the serial monitor printed in Part 1. If it still fails, copy the lines that start with `[band]` and send them to the developer.
3. The window says `connected to the band`. In the app, Admin, Setup, the row "Events from the real device" turns OK, and Admin, Device shows the time of the last event.
4. Hold a flat object about 1 m in front of the LiDAR. Caregivers get "Obstacle warning ... about 90 cm ahead" in Telegram (the number is the real distance). The bridge decides "close" itself when two valid readings in a row are at or under 120 cm (change it with `--close-cm`), because the firmware the team flashed has no obstacle line of its own. The band vibrates by itself only with our newer firmware; with theirs the Windows app does that.
5. Stop it with **Ctrl+C**. Caregivers then see the band as offline after the offline timeout.
    - The band accepts **one** telemetry client: close the Windows desktop app first if it is connected. The bridge only reads from the band and sends it nothing, so the wearer's obstacle warnings never depend on it. To use a hosted bot, put its address in `PATHGUIDE_BOT_URL` in `.env`, and its device key in `PATHGUIDE_DEVICE_KEY`.
    - Blocked? `docs/RUN-AND-TEST.md` line 200 (section 4), or `docs/INTEGRATION.md` line 55.

**Part 2, other way: the Windows desktop app** (when the team's files arrive):

1. Run `python tools/pathguide.py setup --windows-app`. It writes the app's `alert-bot.json` with the bot's address and the device key.
2. Run `git apply server/Pathguide/alert-bot-hooks.patch`. It adds the five hook lines that send events to the bot.
3. Build and run the app on the same hotspot as the band: `dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64`, then `dotnet run --no-build --project server/Pathguide/Pathguide.csproj -p:Platform=x64`.
    - Blocked? `docs/INTEGRATION.md` line 55 (set it up), or `docs/RUN-AND-TEST.md` line 207 (build the desktop app, section 5).

**Optional: hazards the camera sees (off by default, an AI guess).** With the AI server running, add `--ai` to the same command: `python tools/pathguide.py band --ai`. The bridge then also reads the band's camera, asks the AI every 5 seconds whether it sees a vehicle, stairs or a crowd, and when two answers in a row say so, caregivers get "Possible vehicle nearby" (or stairs, or crowd) in Telegram and the app. The message says it is an AI guess.

1. Start the AI server first, in PowerShell, from the Pathguide app's folder (the client's build): `.\Runtime\llama.cpp-vulkan\llama-server.exe -m .\Models\SmolVLM2-500M-Video-Instruct-Q8_0.gguf --mmproj .\Models\mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf --port 8085`. Leave it running.
2. In the other window run `python tools/pathguide.py band --ai`. It says `camera AI is ON`, then `sees ...` whenever the answer changes. If your AI server uses another address, add `--ai-url <address>`, typing the address in place of `<address>` with no brackets (for example `--ai-url http://127.0.0.1:9000`).
3. Point the camera at a vehicle or stairs. After two answers in a row the bridge tells the bot.
    - The camera, like the telemetry, accepts **one** client: close the Windows app's camera view first. Streaming the camera adds load on the band's Wi-Fi; the band's own obstacle warning does not depend on it.
    - If it says `cannot get an answer from the AI`, the AI server is not running at that address.
    - **Not validated.** It has been tested only with a fake camera and a fake model, never on real pictures, and which hazards caregivers want is still the client's question (Q11). Expect misses and false alarms until it is checked with real pictures. Do not rely on it for safety.

**What does not work yet:**

- **Not run on a real band.** The bridge was written from `docs/PROTOCOL.md` and the firmware source and passes its tests against a fake band. The team's shared sketch is identical to the firmware we imported, so this is the firmware it was written for. Report what happens on the first real run.
- The desktop app cannot be built here. The team's `BADGEv3` files and assets are missing, so the build stops with CS2001 errors. Section 5 lists what to ask the team for.
- The bot receives only `heartbeat`, `obstacle_close` and, with `--ai`, the camera AI's three guesses (vehicle, stairs, crowd). The band sends no position, battery level or SOS button press yet. The wearer's phone supplies the location, and `/sos` raises the SOS.
- The voice alerts run only in the desktop app. The AI in the bridge is the optional, unvalidated `--ai` above; the app's own AI (its prompt and rules) is not available to us as source.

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

Everything lives in `.env` at the top of the repository. For a local demo you supply one value; setup fills the rest. Never share or screenshot this file.

| Setting | Demo value | Who sets it |
|---|---|---|
| `PATHGUIDE_BOT_TOKEN` | the token from @BotFather | you |
| `PATHGUIDE_PAIR_CODE` | 6 digits | setup generates it |
| `PATHGUIDE_DEVICE_KEY` | long random string | setup generates it |
| `PATHGUIDE_AUTH_MODE` | `auto` (this PC needs no code, phones do) | default, leave it |
| `PATHGUIDE_ACCEPT_MOCK_EVENTS` | `true` (simulated wearer allowed) | default, set `false` with the real band |

All other settings can stay blank or at their defaults. The offline timeout, the pair code (owner only) and test data can also be changed on the Admin page while the bot runs; the token, device key, sign-in mode and address stay in `.env`. The table of what lives where is in `docs/RUN-AND-TEST.md` at line 258. Open `.env.example` line 16 for the full list with comments.

## It worked if

- The start-up summary shows Telegram connected and your phone counted as a paired caregiver.
- The test SOS reaches your phone with a map pin, and the app shows a red SOS block you can acknowledge.
- `python tools/pathguide.py check` reports what is ready and what is running, any time you are unsure.
- No battery number shows anywhere: nothing reports a battery yet, so the app and `/status` leave it out.
- Before a live demo, `python alerts/tests/test_alert_bot.py` ends with `Ran 87 tests` and `OK`. All other checks and their expected output: `docs/RUN-AND-TEST.md` line 63.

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

## Keep this kit current

A test keeps these line numbers honest: `python tools/test_pathguide.py` fails if a heading or line named here has moved. When you edit one of the files above, run it and update the numbers.
