---
title: "Status"
type: status
status: active
tags: [pathguide, status]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[SPEC]]"
  - "[[CHANGELOG]]"
  - "[[REFACTOR]]"
  - "[[TESTING]]"
  - "[[RUN-AND-TEST]]"
  - "[[AGENTS]]"
---

# Status

**Last updated:** 2026-11-26 by Codex (verified server snapshot; earlier sprint status below is historical)
**Current goal:** the Phase 1 sprint was due Wed 2026-11-25 and that date has passed (see [[SPEC#3. Phases|SPEC §3]]). Now: the real-band test, the open client questions, and the server recovery noted below.
**Next event:** **UNKNOWN**; the 2026-11-25 event has passed, so ask the team what comes next

Update this file at the end of every work session: overwrite "Now", and move finished items to [[CHANGELOG]]. Keep it under one screen.

## Now

Handoff audit (2026-11-24): C# connector rechecked, **20/20 pass**, and its hook patch applies cleanly to the delivered source. Full desktop integration still waits on BADGEv3 and the team's PC. User confirmed **no GPS on the prototype**: demo map positions are synthetic. The mock-to-real position carry-over (A-08 in [[REFACTOR]]) is fixed and tested. Next: perform the on-site checks in [[INTEGRATION]].

**Wearer location from the wearer's phone (2026-11-24, the client's choice):** the owner pairs the wearer's Telegram account from Admin (`/wearer <code>`), the wearer shares Telegram Live Location with the bot, and the map follows that phone; the band's connection is shown separately and a moving phone never counts as the band being online. Built and tested against a fake Telegram (5 new bot tests, 3 new browser checks). **Confirmed on a real phone by the developer (2026-11-26): locked-screen location and route learning work, with no problems**; update frequency and battery use were not reported. The phone sets itself up through a guided chat for a person who cannot see the screen (`/initialize`, or a link the owner sends: numbered buttons, optional voice messages, a confirmed SOS button), and the map can learn the wearer's usual routes (opt-in, see [[0009-familiar-routes]]). Both built and tested against a fake Telegram, and confirmed on a real phone (2026-11-26), **not tried with a screen reader**. Decision: [[0008-wearer-phone-location-via-telegram]]. What the mock mode shows, and what feeds each part in a real run, is the table in [[GUARDIAN-DESIGN]] section 14.

Admin now has Setup, Caregivers and Device tabs, a fixed header, and keyboard tab navigation. Frontend build and the browser checks pass. Updated Admin captures replace the old monolithic dialog in `screenshots/pathguide-showcase/` and its ZIP; phone captures are in `screenshots/admin-tabs/`. Sample data and fake Telegram only. Next: check on a real phone.

The bot now waits as long as Telegram asks when it answers "Too Many Requests" and explains it (troubleshooting T11); `python tools/pathguide.py band` now relays the real band's heartbeat and obstacle warnings to the bot without the Windows app (it works out "obstacle close" from the readings, because the team's shared sketch, identical to our imported baseline, has no `LOCAL,OBSTACLE` line; written from the protocol and firmware source, tested against a fake band; **the developer confirmed on 2026-11-26 that the web app works with the real band**); the demo kit's section "Next: connect the real band" says how. The same bridge has an optional, off-by-default camera AI (`--ai`): it asks the client's SmolVLM server whether it sees a vehicle, stairs or a crowd and sends an AI-guess hazard to caregivers; tested with a fake camera and a fake model only. Automated check totals in [[RUN-AND-TEST]], "Checks at a glance": 87 bot tests, 30 helper tests, 19 band bridge tests, 9 app tests, a 104-check browser flow, a 20-check test of the Windows app connector, and a real-tunnel check. The frontend build, browser flow, helper tests and connector checks were rerun on 2026-11-24; the other results are from the previous session. Firmware R-01 to R-04 and R-06 compile (Arduino CLI 1.6.0, ESP32 core 4.0.0, 84% flash) but have **not run on the band**. Socket cleanup warnings are REFACTOR A-04.

| Item | State | Notes |
|---|---|---|
| P1-1 Telegram caregiver alerts | Built. Real phone confirmed: pairing, SOS acknowledgement, offline, recovery | Not yet seen on a real phone: low battery, hazard, `/appcode` |
| P1-2 Firmware speed fixes | Compiled, **not tested on a device** | Needs `secrets.h` (`python tools/pathguide.py setup --firmware`). R-05, R-07 and the simulator are parked |
| P1-3 AI wording, crowded detection | Not started | Blocked: eight BADGEv3 sources, assets, runtime and models are missing ([[RUN-AND-TEST]] section 5) |
| P1-4 BH1750 auto flashlight | Blocked | Is the sensor available and wired? |
| Guardian app (P2-5) | Built and tested without a phone | Login first (or none on the bot's own computer), owner and admins, Admin dialog, theme, brand. Location and route learning confirmed on a real phone (2026-11-26). See below |
| Windows app to bot connector | Written and tested against the real bot | Not yet built into their app: waits for their files ([[INTEGRATION]]). Meanwhile `python tools/pathguide.py band` does heartbeat and obstacle warnings; confirmed working with the real band by the developer (2026-11-26) |

## Guardian app in one paragraph

Opened on the computer that runs the bot it needs no sign-in (default `PATHGUIDE_AUTH_MODE=auto`); phones, other computers and tunnels sign in with a 4-digit code from `/appcode`. A real Cloudflare tunnel was checked and is treated as another computer. The first caregiver to pair is the owner (they can hand ownership to another caregiver); admins can add admins. One settings file (`.env`) and one script (`python tools/pathguide.py`) set it up and check it. The privacy notice wording is a draft that the team's adviser must approve. A hosted copy with the simulated wearer and no sign-in runs on Render's free plan, kept awake by a pinger ([[DEPLOY]]). Route learning and the wearer's phone are built. Not done: push notifications, a real cloud backend with accounts, real GPS (they wait on the client or the team; see [[0005-guardian-app-backend]] and [[0007-deployment-and-device-integration]]).

## Blocked on the team (see [[SPEC#8. Assumptions and open questions|SPEC §8]])

- [ ] Q2 The BADGEv3 source and the stoplight device's firmware (a compiled build with models, runtime and assets arrived 2026-11-24, but no source)
- [ ] Q1 What the Wednesday event is
- [ ] Q3 Exact board and module
- [ ] Q4 PC GPU (variant and runtime now known from the compiled build: SmolVLM 500M Q8_0 on llama.cpp Vulkan)
- [ ] Q5 Parts owned: GPS confirmed absent from the prototype (2026-11-24); BH1750, SOS button and microphone still need confirmation
- [ ] Q6 Hotspot setup (phone or laptop)
- [ ] Q7 Voice language
- [ ] Q8 Flashlight and motor driver wiring
- [ ] Q9 Is the previous programmer reachable?
- [ ] Q10, Q11, Q12 Caregiver phones, route rules, which hazards reach caregivers, and whose battery they should see (the band's, the wearer's phone, or both)

The message to send is in `docs/TEAM-REQUEST.private.md` (not in Git).

## Next steps

1. Send the team message; try the app on a real phone through `python tools/pathguide.py start --fake-device --tunnel` and report what feels wrong (touch drag of the handle, the code box, the home-screen icon).
2. Firmware: send the build to the team to flash, with the `secrets.h` step; ask them to change the hotspot password. Then R-05 frame-rate cap and R-07 outdoor LiDAR threshold.
3. When their files arrive (the steps for the band and the app are in [[DEMO-KIT]], "Next: connect the real band"): build the desktop app, apply `server/Pathguide/alert-bot-hooks.patch`, and watch the Admin row "Events from the real device" turn OK ([[INTEGRATION]]). Then position, battery and SOS need firmware lines and the missing LiDAR client.
4. Tuesday night: run every check, freeze features, tag `demo-20261125`.
5. For Wednesday, propose the tested Telegram alert prototype plus the app demo, and prioritize the Wi-Fi-off firmware bench check. Confirm what the panel expects.

## Risks

- Missing server dependencies block runtime testing and could delay P1-3.
- No hardware on the developer side, so firmware changes are "compiled, not device-tested" until the team flashes them.
- A demo on Wednesday means freezing features Tuesday night and keeping a rollback build.
- The wearer's location and route learning were confirmed on a real phone on 2026-11-26; an old bot left running hides new behaviour (`python tools/pathguide.py check` catches it).

Server recovery assessment (2026-11-26): the delivered `Pathguide/win-x64/Pathguide.dll` has a managed CLR header and contains all eight missing service names referenced by `server/Pathguide/Pathguide.csproj`. A portable `Pathguide.pdb`, UI assets, models and runtime are also present. This makes recovering the missing C# with a .NET decompiler a plausible alternative to waiting for the original developer, but it needs the client's permission first and the result will not be identical to their original source (S-02). **No decompilation, rebuild or behavior validation performed in this assessment.** Next: recover the services into a separate working location, compare them with the delivered UI source, and establish a working build before refactoring. The compiled reference folder remains unchanged; S-01 is still open.

Server snapshot complete (2026-11-26): `backups/server-before-refactor-20261126-090242/server-and-compiled-app.zip` preserves all 601 files in `server/` and the compiled `Pathguide/` folder (1,501,613,074 source bytes). Every archived file matches its source by SHA-256; the manifest and archive checksum are beside the ZIP. Restore steps and the user's strict business-logic preservation requirement are recorded in [[REFACTOR#Server snapshot and recovery]] and [[AGENTS]]. No recovered source has been added and no server code or compiled reference has changed. Next: recover in a separate working location, retain the recovered baseline, then verify original behavior before refactoring. Full desktop integration and hardware validation remain blocked.

Noise detection inquiry (2026-11-26): reviewed [[SPEC]] P2-6, [[HARDWARE]], [[PROTOCOL]], [[AI_MODEL]] and the current bot/firmware. Noise detection is optional and not started; INMP441 ownership and wiring remain unconfirmed. Existing audio plays alerts, with no microphone capture or noise hazard in the current implementation. Telegram can deliver user-sent voice recordings for a future analysis feature, but its documented Bot API does not expose continuous phone microphone capture. A wearer-side web microphone experiment would need permission and phone-specific foreground/background validation; it is not an established replacement for a wearable microphone. No feature or architecture change selected. Next: clarify loudness detection versus recognition of specific sounds, intended alert recipient, and whether hands-free monitoring with a locked phone is required. Existing server preservation constraint and snapshot remain unchanged.

Phone-only noise detection requirement (2026-11-26): the client rejects additional hardware and wants noise detection integrated into the app using the wearer's phone microphone. [[SPEC]] P2-6 and [[HARDWARE]] now reflect that constraint. Telegram's official call initiation/acceptance methods are user-account-only; the existing bot cannot serve as a live telephone endpoint. Recommendation pending phone requirements: retain the guardian app and add a wearer monitoring mode; evaluate native microphone capture if locked-screen monitoring is required, with Telegram retained for existing location/notification functions meanwhile. No architecture or packaging choice has been accepted and no implementation started. Next: confirm Android/iPhone, required sound types and locked-screen operation; native app-store delivery remains outside current scope. Server baseline and business logic remain unchanged.

Noise-to-band clarification (2026-11-26): the requested output is vibration on the existing bodyband, triggered by noise/loudness detected using the wearer's phone microphone ([[SPEC]] P2-6). Proposed first path: phone detection event to a PC endpoint, then the existing band connection sends the compatible MOTOR command; no Telegram call is needed. This path is not implemented or selected as final architecture. The band has one telemetry client, so a second competing connection is unsuitable. Source inspection also found remote/local pulses overwrite a shared motor-off deadline (R-15 in [[REFACTOR]]); arbitration must preserve local obstacle warnings before adding noise vibration. Next: confirm phone OS, locked-screen need and whether the PC remains connected during walks; define loudness criteria, repeat suppression and link-loss indication. No server/firmware code or baseline snapshot changed.

Noise feature planning recorded (2026-11-26): the user confirmed local-first operation and requested documentation only. Agreed considerations are consolidated in [[SPEC#Phone noise detection and bodyband vibration: planning considerations]]: phone microphone only, no additional hardware, app integration, bodyband vibration, local PC forwarding, and strict preservation of existing logic, tests and the verified snapshot. No chatbot rewrite or Telegram-call approach selected. No implementation or refactoring authorized by this planning note. Next: use these constraints when implementation is separately requested.

Server response-log planning recorded (2026-11-26): added [[SPEC#C# server real-time response logs: planning considerations]] for real-time object/person/hazard response durations and a session log from server startup. Uptime and per-event latency must be separate; unavailable band timing must not be presented as measured end-to-end delivery. Current logic, tests and the snapshot must remain intact. Planning only; no implementation started. Next: define the log display and available timing points when implementation is requested.

Feasibility verdicts (2026-11-26): (1) Recovering the C# by decompiling the DLL is plausible but needs the client's permission, and the result will not be identical to their source ([[REFACTOR]] S-02). (2) The C# response logs wait for that recovery to build. (3) Phone microphone noise detection is harder than first noted: a phone on a plain `http://<PC address>:8787` page cannot use the microphone (it needs HTTPS or a native app), and a locked screen needs a native app. (4) Noise-triggered vibration has no path to the band yet: it accepts one telemetry client and only the Windows app sends commands, while the band bridge only reads ([[0010-band-bridge-and-camera-ai|ADR-0010]]); it needs a relay or a bridge that sends `MOTOR`, plus the R-15 fix flashed ([[REFACTOR]] A-13). (5) The motor takes only a duration, so noise and obstacle vibration feel the same; distinct patterns are a firmware change (R-16). Details: [[SPEC#Phone noise detection and bodyband vibration: planning considerations]]. Nothing built; planning only.

Noise voice alert too (2026-11-26): the same noise detection must also trigger a voice alert through the bodyband's speaker at the same time as the vibration ([[SPEC]] P2-6). The speaker is already on the band (MAX98357A, 3 W; audio is 16-bit mono 12 kHz PCM sent on TCP 10000, one client, clips play one after another). So the sender needs both connections, 10001 for `MOTOR` and 10000 for the clip, and the Windows app (no source) holds both today; the band bridge only reads. A noise clip queues behind any clip already playing, so it could delay an obstacle voice alert unless the priority interrupt R-08 exists; keep it short. Wording and language are open (Q7). Planning only; nothing built.

Noise prototype direction (2026-11-26): the developer answered that it must work with the phone locked, on Android and iPhone if possible (they have an iPhone), with a delay as small as possible and 1 second at most, that privacy and security come later, and that the voice alert is in English for now (Q7 stays open for the client). Proposed in [[0011-native-wearer-listening-app|ADR-0011]]: a small native wearer app that listens with the screen locked and sends a `noise` event straight to the PC over the hotspot; a PC relay that owns the band's two connections and sends `MOTOR` plus a short voice clip together; Telegram kept for location and alerts. Not started. Needs first: the motor priority fix (R-15), a distinct pattern (R-16) and the audio interrupt (R-08); an Android phone to test on. The iPhone is deferred by the developer (2026-11-26): its test build needs an Apple developer account and a cloud build. The client's wording, relayed by the developer, is that the vibration should trigger in a crowded place, so the prototype has two triggers, a sustained crowd-like level and a sudden loud sound, each firing vibration and an English voice alert together; what counts as crowded is not yet defined ([[SPEC#Phone noise detection and bodyband vibration: planning considerations]]).

PC relay built (2026-11-26): `python tools/pathguide.py relay` ([[0011-native-wearer-listening-app|ADR-0011]]) takes a `crowd` or `spike` event from the phone over the local network and sends the band a vibration pattern and a short English voice clip at the same time; it drops the alert when the band has just warned about an obstacle and has a cooldown per kind. 15 tests against a fake band pass, and `python alerts/fake_phone.py crowd` stands in for the phone. On this computer's loopback the first pulse took about 0.3 ms and the voice about 0.5 ms, which says nothing yet about a real band and Wi-Fi. Never run on a real band. Direction (developer, 2026-11-26): one native app in a new `native/` directory that merges the listening and the guardian web app's features without refactoring the web app; noise first, the web app inside it last; local only, no cloud. Not started. Next: the noise detector and the Android listening app, then the iPhone.
