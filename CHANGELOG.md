---
title: "Changelog"
type: log
tags: [pathguide, changelog]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[STATUS]]"
  - "[[SPEC]]"
---

# Changelog

All notable changes to PathGuide. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
versions: [Semantic Versioning](https://semver.org/). Newest first.
Each entry says **what changed for the user or the tester**, not how the code changed.

## [Unreleased]

- Confirmed by the developer on 2026-11-26: the web app works with the real band, and the wearer's location with the screen locked and route learning work on a real phone, with no problems. The camera AI is still not validated on real pictures.
- Planning notes only, no code changed: a verified local snapshot of the server source and the compiled app (restore steps in `docs/REFACTOR.md`), the rule to keep the server's existing behavior, and plans in `docs/SPEC.md` for noise detection with the wearer's phone microphone (no added hardware; it must trigger the band's vibration and, at the same time, a voice alert through the band's speaker; the motor first needs a priority rule, R-15, and voice clips have no interrupt, R-08) and for C# server response logs (a native wearer app and a PC relay are proposed in ADR-0011), with the feasibility findings (decompiling needs the client's permission; the phone microphone needs HTTPS or a native app; noise vibration needs a relay or a bridge that sends `MOTOR`, and a distinct pattern, R-16).
- The partial Windows desktop project is in `server/Pathguide/`. The run guide lists the missing service files, assets and model package needed to reproduce the team's setup.

### Added
- Band relay for phone noise: `python tools/pathguide.py relay` takes a `crowd` or `spike` event from the wearer's phone over the local network and sends the band a vibration pattern and a short English voice clip at the same time. It drops a noise alert when the band has just warned about an obstacle, and has a cooldown per kind. `python alerts/fake_phone.py crowd` stands in for the phone, and `python tools/pathguide.py relay --make-clips` makes the two English clips (`alerts/voice_band/`). 15 tests against a fake band (about 0.3 ms to the first pulse and 0.5 ms to the voice on this computer's loopback; not a real band or Wi-Fi). The phone app that sends the events is not built yet.
- Optional camera AI for the band bridge, off by default: `python tools/pathguide.py band --ai` reads the band's camera, asks the local SmolVLM server (the one the Windows app uses, port 8085) whether it sees a vehicle, stairs or a crowd, and sends the bot `vehicle_ahead`, `stairs_ahead` or `crowd_ahead` after two matching answers in a row. Caregivers get a "possible ..." message that says it is an AI guess, and the app feed says "camera AI guess". New hazard kinds in the bot; the three kinds are a first proposal for Q11. Tested with a fake camera and a fake model only: never run on real pictures.
- The real band can reach the bot without the Windows app: `python tools/pathguide.py band` (`alerts/band_bridge.py`) reads the band's telemetry and sends the bot a heartbeat while it arrives and a hazard with the distance for each obstacle: the band's own warning where the firmware sends one, otherwise two valid close readings in a row (the team's shared sketch has no such line). It only reads from the band. Tested against a fake band (19 tests with the camera AI) and the real bot; the developer confirmed on 2026-11-26 that the web app works with the real band (the camera AI is still not validated on real pictures).
- The demo kit has an optional section on connecting the real band (Wi-Fi and upload, then the desktop app to the bot), with what does not work yet.
- Fixed: when Telegram answers "Too Many Requests: retry after 32" the bot now waits as long as Telegram asks (it retried after 3 seconds, which made the limit worse) and explains it correctly (new troubleshooting entry T11) instead of blaming the internet.
- Ownership can be handed over. The owner sends `/makeowner` in Telegram (pick a caregiver, then confirm) or presses **Make owner** next to a caregiver in Admin (second click confirms). The previous owner stays an admin and can then `/unpair`; the new owner is told. `/makeadmin` lets an admin make another caregiver an admin from Telegram. The owner's `/unpair` reply now says how to leave.
- The Save buttons on the Admin page (offline warning, familiar routes, place names) are now filled in the primary colour with a pointer cursor and a shadow, so they are easy to see.
- The Telegram messages are easier to read. Caregiver messages start with an icon and use short lines (SOS 🚨, offline 📴, back online ✅, low battery 🔋, obstacle 🚧, left the familiar routes 🧭, status 📊, commands 🤖, and so on). The wearer's guide and replies get line breaks but no emoji, on purpose: a screen reader reads an emoji aloud by its name. The voice clips were made again from the reformatted guide.
- Familiar routes: the owner's switch now starts **on** (it started off). Nothing is recorded until the wearer says yes, so the wearer's consent is still the gate. The owner can switch it off in Admin, and `PATHGUIDE_ROUTE_LEARNING=false` starts it off. A choice already saved on a computer wins over the new default. The wearer's setup guide now asks about usual routes by default.
- **Make a new pair code** now also shows a link (`https://t.me/<bot>?start=<code>`): the owner sends it to a caregiver, who taps it and taps Start, with no code to type. Like the wearer's setup link.
- The app no longer shows "Battery: not reported". The Battery fact is hidden until something reports a battery (Telegram cannot give a phone's battery, and the band does not measure its own yet). Whose battery caregivers should see is an open question for the client (SPEC Q12).
- When nobody is sharing a live location the app now says so: the chip reads **Not live**, the panel says "No one is live" and explains why, and no wearer pin is drawn. The hosted demo no longer runs the simulated wearer by default (`PATHGUIDE_FAKE_DEVICE=false` in `render.yaml`), so it shows no pin until a real phone shares; setting it to `true` brings the simulated wearer back.
- The Admin button is now a filled button with an icon (and Sign out an outlined one), so it no longer looks like a label next to the tags and the status chip.
- Deployed: a hosted demo runs on Render's free plan at https://pathguide-njsr.onrender.com (the bot, the app and the simulated wearer, no sign-in), redeployed on every push to `main` and kept awake by an UptimeRobot monitor on `/health`. See `docs/DEPLOY.md`, "What is deployed now".
- Fixed: the server answered an uptime monitor's HEAD request with 501, so UptimeRobot (which checks with HEAD on its free plan) showed the app as down. HEAD now gets the same answer as GET, without the body. This keeps the free Render plan awake (see `docs/DEPLOY.md`).
- `docs/WEARER-SETUP.md`: a screen-by-screen guide for the person setting up the wearer's phone (what you see, what to press, on the app and on the wearer's phone), with the permissions to allow and what to do when something goes wrong.
- The live app now says "Simulated wearer" (it said "Test data") and, for an admin, shows the Trigger SOS, Obstacle and Low battery buttons under Alerts while the data is simulated. They ask the bot to raise the event (`POST /api/admin/test-event`), so Telegram and the alert feed react for real. Before, those buttons existed only in the browser-only Mock mode.
- Deployment: a `Dockerfile` and a Render blueprint (`render.yaml`) run the bot, the guardian app and the simulated wearer in one container, with a new sign-in mode `open` (`PATHGUIDE_AUTH_MODE=open`) where nobody signs in and everyone is let in as the owner. Steps in `docs/DEPLOY.md`. The image was built and run to check it, and holds no secret files.
- The map can now learn the wearer's usual routes (the familiar routes add-on): opt-in by the owner and by the wearer, kept only as 28 m squares and days for 30 days, deletable at any time, with frequent places a guardian can name and a "far from familiar routes" alert to caregivers. Admin > Device has the controls and a demo with sample walks. `python tools/pathguide.py send position <lat> <lon>` moves the simulated wearer, to show a departure.
- The wearer's phone is set up through a guided chat made for a person who cannot see the screen: `/initialize` (or a link the owner sends), numbered buttons to press (1 or 2), optional voice messages (`python tools/make_voice_prompts.py` makes them with the Windows voice), and a persistent SOS button that asks to be confirmed. Nothing is typed except the 6 digits, and a link removes even that.
- The bot now replies "Live location received" once when the wearer's Live Location share is accepted, so the wearer knows it worked. A bare `/wearer` explains how to type it and no longer uses up one of the code's five tries. Every instruction that includes a code now shows a `<placeholder>`, says to leave out the brackets, and gives an example (rule in `AGENTS.md`).
- Fixed: `python tools/pathguide.py start` said "the bot did not come up within 30 seconds" although it had. Since the default sign-in mode lets this computer in without a code, the bot answers the helper's check with its state, not a 401, and the helper did not recognise that. `start`, `check`, `send` and `fake` now recognise a current bot in every sign-in mode, and a test starts a real bot in each mode to prove it. Printed fixes now say "Run this command" and give it (for example for the Windows app's `alert-bot.json`).
- `docs/DEMO-KIT.md`: the short demo kit in the repository, with the file and line to open at each blocker, and a test that fails when one of those lines moves. `docs/INTEGRATION.md` now ends with the handoff confidence statement and the real-device checks still to run.
- The wearer's paired phone can raise an SOS with `/sos` (the band has no SOS button yet). The battery shows "not reported" when the band sends none. Errors on the Admin page and the sign-in screen now say what happened and why it may have (a tooltip and a Why? button), instead of the browser's "Failed to fetch".
- The wearer's location now comes from the wearer's phone through Telegram Live Location, because the band has no GPS. The owner pairs the wearer's Telegram account from Admin with a one-time code; the map follows that phone; and the band's connection is shown separately, so a moving phone never hides a disconnected band. Phone positions are accepted only from the paired wearer's private chat, only from a live share, and newer than the last one. `/stoplocation` and `/unwearer` end it. Not yet tried on a real Android or iPhone.
- Fixed: a real heartbeat could keep a previous simulated position and battery and label them real; turning test data off now removes them (REFACTOR A-08).
- Handoff guide now distinguishes the tested C# connector from the unverified full desktop integration and records that the prototype has no GPS. Demo positions are synthetic. It includes a verified restart precaution for the unresolved mock-to-real position issue (REFACTOR A-08).
- Admin now uses three tabs: **Setup** for the checklist and configuration guidance, **Caregivers** for people, phones and pairing, and **Device** for test data, offline warnings and alert checks. Tabs and Close stay visible while content scrolls; arrow keys, Home and End switch tabs. Old Admin screenshots are replaced with captures of the tabs, including the showcase ZIP.
- Frontend showcase: 10 named screenshots and a ZIP in `screenshots/`, covering desktop and phone maps, light/dark SOS, alert history, privacy, Telegram sign-in, and Admin setup/settings. Captures use sample data and fake Telegram.
- Every command in the shared docs now works in Windows PowerShell 5.1, which the client uses (the developer uses Git Bash): the last `cd ... && ...` lines were replaced, the rule is in `AGENTS.md`, and a helper test fails if a bash-only command is added to the docs.
- The Admin page can now change how long before caregivers are told the band is offline (30 to 3600 seconds) and, for the owner only, replace the pair code (shown once, never listed or logged). Sign-in mode, address, token and device key stay in `.env`, because a wrong value typed into a web page could lock everyone out or open the bot to the network. A table in the run guide (6.3) lists what lives where for a local run and a cloud host.
- `.env.example` is now the local-demo setup: it says which value you supply (the Telegram token), which `setup` generates, which are the demo defaults, and what to change for a real band or a cloud host. A test checks that the template names only real settings and loads to the defaults.
- Sign-in modes (`PATHGUIDE_AUTH_MODE`): the default `auto` lets the computer that runs the bot into the guardian app without a code (it shows "This computer" and acts as the owner), while phones, other computers and tunnels still sign in; `always` is for a cloud host and `off` answers only this computer. A request that merely looks local (a tunnel, a proxy header, another web page) is refused, and a real Cloudflare tunnel was checked.
- `python tools/pathguide.py fake` runs the simulated wearer with its keyboard keys, and the guide `docs/RUN-AND-TEST.md` is reorganised: a ten-minute start, a table of every check with its expected result, one settings section, and a Troubleshooting entry T10 for sign-in.
- One settings file: `.env` at the top of the repository (template: `.env.example`). `python tools/pathguide.py setup` creates it, copies the settings of an older `alerts/config.json`, and fills in the blanks; `setup --windows-app` and `setup --firmware` write the Windows app's `alert-bot.json` and the firmware's `secrets.h` from it, and `check` warns when the app's key no longer matches the bot's. The same `PATHGUIDE_...` names work as real environment variables, so a cloud host needs no extra code. Fixed: `PATHGUIDE_ACCEPT_MOCK_EVENTS=false` used to be read as true, and a comma list became single letters.
- Connector for the Windows desktop app: `server/Pathguide/BotNotifier.cs` sends the heartbeat and obstacle hazards to the alert bot, with a patch for the app's window code (`alert-bot-hooks.patch`), a test against the real bot, and a new guide, `docs/INTEGRATION.md`. Not yet built into the app: that waits for the team's missing files. Position, battery and SOS wait for the firmware and the missing LiDAR client.
- Clearer logs: the bot now says `Telegram OK: connected as @yourbot`, and each known problem (no connection, a rejected token, two bots on one token, an old bot on the port, a broken config) prints a pointer such as `See docs/RUN-AND-TEST.md, Troubleshooting T3`. The matching list is new in the run guide. The helper prints a start-up summary, hides noisy output, and `check` asks Telegram directly. The bot no longer prints the pair code at every start, only while nobody is paired.
- The first caregiver to pair is the **owner**: always an admin, cannot be removed, cannot unpair. Admins can make other paired caregivers admins from a new Caregivers list in the Admin dialog; only the owner can remove an admin. An older `caregivers.json` gets an owner automatically. The admin page no longer receives Telegram ids.
- `python tools/pathguide.py setup|check|start|send`: one script that sets up (config with generated keys, app install and build), checks what is running (and spots an old bot), starts the bot with an optional simulated wearer and phone link, and sends demo events. The public example pair code and device key are now treated as unset and replaced, and the admin checklist flags them.
- An install that was paired before roles existed now gets an admin automatically: the first caregiver in `caregivers.json`.
- Guardian app login first: a loading screen and an opaque login page before any map, with the PathGuide mark. The first caregiver to pair in Telegram is the admin, and sees an **Admin** button with a setup checklist, the phones signed in (with Sign out for each), a switch for test data, and a Telegram test message. A browser test (`tools/e2e/guardian_flow.py`) covers the whole flow.
- PathGuide logo and icons: browser tab icon, iPhone home-screen icon, installed-app icons, and the logo in the panel header and sign-in dialog (light and dark versions). "Preview in Mock mode" and "Exit Mock mode" are now proper buttons, and the panel's chips, facts, alerts and pin follow the design prototype.
- Guardian app: a theme button (system, light or dark), and a panel you can minimize. On a phone the handle works by tap or drag across three positions; on a laptop a chevron minimizes the panel. An open SOS stays visible either way.
- The privacy notice and sign-in now open as a centred dialog (confirm button, then the code box), **Sign out** sits in the panel header, and scrollbars are thin.
- The guardian app has a new look (map-first, bottom sheet on phones, floating panel on laptops, light and dark, a status chip, a pin that pulses live and turns hollow amber or red, a red SOS block with one Acknowledge button, and the Atkinson Hyperlegible font). Design: `docs/GUARDIAN-DESIGN.md`.
- Guardian app: a **Sign out** button, a one-time privacy notice (draft wording), and live data as the default. Simulated data now appears only with `?mock=1`, so the app never shows a fake wearer when the server is briefly unreachable. The bot can refuse test events with `accept_mock_events: false`.
- The guardian app can now show live data: when it is opened from the alert bot it signs in with a short code from Telegram (`/appcode`, for example `PG-4821`) and shows the wearer's position, alert feed and SOS acknowledgement, and falls back to mock mode when no bot is present. The bot serves the app and a small read API (`guardians_file`, `app_dir` in the config).

- Guardian app mock alert feed: SOS with an "I'm responding" button, obstacle, low battery, offline and back-online entries, and tap-to-center on the map. Still simulated; no push or backend yet.
- The mock walk in the guardian app and the fake device now follows real streets (a 405 m loop) instead of straight lines across blocks.
- Caregiver bot accepts an obstacle-hazard event, marks test events with "[TEST]", and sends the same hazard at most once a minute. The fake device sends one with `h`.
- Proposed backend for the guardian app recorded as ADR-0005 (not built).
- Guardian app starter in `mobile/`: an installable web app with a map and a simulated wearer, labeled Mock mode, with a last-update time and a stale pin. It builds; browser and phone checks are pending.
- Draft guardian app scope and planned phone acceptance checks, covering the interactive map, alerts and a separately scoped route-learning add-on.
- Windows run and test guide with an offline first test, a Telegram phone demo and a firmware bench check. The phone demo shows how to use the same project folder in both PowerShell windows.
- Caregiver alert bot (Telegram): SOS with an "I'm responding" button and reminders, offline and
  back-online alerts, low-battery alert, `/where`, `/track` (live location), `/status`, pairing by code.
- The fake device labels startup, heartbeats and SOS results with `[MOCK MODE]`. The run guide explains how to check simulated map pins against the heartbeat coordinates.
- Project docs: spec, architecture, protocol, hardware, AI model, testing, refactor plan, ADRs.

### Changed
- Docs now record what the client's compiled Windows app shows (models, runtime, ports, that it sends `FLASH` and `MOTOR`, that it cannot share the band's single telemetry slot with the band bridge); the folder itself is git-ignored.
- The bot's `/health` address no longer shows the wearer's location unless a guardian is signed in.
- The alert-bot terminal now prints `device back online` once when contact resumes after an offline alert.
- Firmware: camera frames are now 640×480 instead of 1280×720 (R-01). Faster Wi-Fi transfer and faster AI
  analysis; compiled, not yet tested on a device.

### Added (firmware)
- On-device obstacle warning (R-02): the band vibrates by itself when LiDAR reads closer than 150 cm,
  without waiting for the server or Wi-Fi. Needs 2 close readings in a row, at most one warning per 1.5 s.
  The server can change the distance with `CFG,OBSTACLE_CM,<cm>` and is told with `LOCAL,OBSTACLE,<cm>`.
  Compiled, not yet tested on a device.
- Wi-Fi no longer blocks startup (R-03): the obstacle warning starts immediately, even if the hotspot is
  off or out of range, and the device keeps retrying and reconnects by itself after a drop. Compiled, not
  yet tested on a device.

### Changed (firmware, continued)
- Server commands (flashlight, vibration, threshold) are now picked up within about 5 ms instead of up to
  100 ms (R-04). Compiled, not yet tested on a device.

### Security (firmware)
- The Wi-Fi name and password are no longer in `pathguide.ino` (R-06). Copy `secrets.example.h` to the
  gitignored `secrets.h` and fill it in; the build says so if it is missing. **Whoever flashes must create
  `secrets.h` first.** The old password remains in git history, so change the hotspot password.

### Fixed
- The caregiver bot starts again after correcting an unclosed string in its Python entry point.
- Alert bot: a request with a wrong device key (or a bad body) now gets a clean `401`/`400` reply on Windows.
  Before, the server replied without reading the request, so the connection could be reset and the sender saw
  "connection aborted". This made `test_device_key_and_validation` fail on some runs.

### Planned for the 2026-11-25 sprint
- Server: shorter, prioritized AI alert wording; "crowded" detection through the prompt.
- BH1750 automatic flashlight (if the sensor is available).

## [0.1.0-baseline] - 2026-11-23

Baseline as received from the research team. No code changes by the contractor.
`Sketch.ino` was renamed to `firmware/pathguide/pathguide.ino`, because Arduino requires the sketch name to match its folder.

### Existing
- Firmware: camera stream (TCP 9999, 1280×720 JPEG), UDP discovery (8888), audio playback through
  the MAX98357 (TCP 10000, 12 kHz), LiDAR telemetry and flashlight/motor commands (TCP 10001).
- Server: C# .NET with SmolVLM (code not yet received).
