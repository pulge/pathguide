---
title: "Status"
type: status
status: active
tags: [pathguide, status]
created: 2026-11-23
updated: 2026-11-24
related:
  - "[[SPEC]]"
  - "[[CHANGELOG]]"
  - "[[REFACTOR]]"
  - "[[TESTING]]"
  - "[[RUN-AND-TEST]]"
  - "[[AGENTS]]"
---

# Status

**Last updated:** 2026-11-24 by Claude Code
**Current goal:** Phase 1 sprint, due **Wed 2026-11-25** (see [[SPEC#3. Phases|SPEC §3]]). Freeze features Tuesday night, then tag `demo-20261125`.
**Next event:** 2026-11-25, type **UNKNOWN** (demo / re-defense / competition)

Update this file at the end of every work session: overwrite "Now", and move finished items to [[CHANGELOG]]. Keep it under one screen.

## Now

Handoff audit (2026-11-24): C# connector rechecked, **20/20 pass**, and its hook patch applies cleanly to the delivered source. Full desktop integration still waits on BADGEv3 and the team's PC. User confirmed **no GPS on the prototype**: demo map positions are synthetic. The mock-to-real position carry-over (A-08 in [[REFACTOR]]) is fixed and tested. Next: perform the on-site checks in [[INTEGRATION]].

**Wearer location from the wearer's phone (2026-11-24, the client's choice):** the owner pairs the wearer's Telegram account from Admin (`/wearer <code>`), the wearer shares Telegram Live Location with the bot, and the map follows that phone; the band's connection is shown separately and a moving phone never counts as the band being online. Built and tested against a fake Telegram (5 new bot tests, 3 new browser checks). **Not tried on a real Android or iPhone**: locked-screen updates, update frequency and battery are open. The phone sets itself up through a guided chat for a person who cannot see the screen (`/initialize`, or a link the owner sends: numbered buttons, optional voice messages, a confirmed SOS button), and the map can learn the wearer's usual routes (opt-in, see [[0009-familiar-routes]]). Both built and tested against a fake Telegram, **not tried on a real phone or with a screen reader**. Decision: [[0008-wearer-phone-location-via-telegram]]. What the mock mode shows, and what feeds each part in a real run, is the table in [[GUARDIAN-DESIGN]] section 14.

Admin now has Setup, Caregivers and Device tabs, a fixed header, and keyboard tab navigation. Frontend build and the browser checks pass. Updated Admin captures replace the old monolithic dialog in `screenshots/pathguide-showcase/` and its ZIP; phone captures are in `screenshots/admin-tabs/`. Sample data and fake Telegram only. Next: check on a real phone.

The bot now waits as long as Telegram asks when it answers "Too Many Requests" and explains it (troubleshooting T11); `python tools/pathguide.py band` now relays the real band's heartbeat and obstacle warnings to the bot without the Windows app (it works out "obstacle close" from the readings, because the team's shared sketch, identical to our imported baseline, has no `LOCAL,OBSTACLE` line; written from the protocol and firmware source, tested against a fake band, **not yet run on a real band**); the demo kit's section "Next: connect the real band" says how. The same bridge has an optional, off-by-default camera AI (`--ai`): it asks the client's SmolVLM server whether it sees a vehicle, stairs or a crowd and sends an AI-guess hazard to caregivers; tested with a fake camera and a fake model only. Automated check totals in [[RUN-AND-TEST]], "Checks at a glance": 87 bot tests, 30 helper tests, 19 band bridge tests, 9 app tests, a 104-check browser flow, a 20-check test of the Windows app connector, and a real-tunnel check. The frontend build, browser flow, helper tests and connector checks were rerun on 2026-11-24; the other results are from the previous session. Firmware R-01 to R-04 and R-06 compile (Arduino CLI 1.6.0, ESP32 core 4.0.0, 84% flash) but have **not run on the band**. Socket cleanup warnings are REFACTOR A-04.

| Item | State | Notes |
|---|---|---|
| P1-1 Telegram caregiver alerts | Built. Real phone confirmed: pairing, SOS acknowledgement, offline, recovery | Not yet seen on a real phone: low battery, hazard, `/appcode` |
| P1-2 Firmware speed fixes | Compiled, **not tested on a device** | Needs `secrets.h` (`python tools/pathguide.py setup --firmware`). R-05, R-07 and the simulator are parked |
| P1-3 AI wording, crowded detection | Not started | Blocked: eight BADGEv3 sources, assets, runtime and models are missing ([[RUN-AND-TEST]] section 5) |
| P1-4 BH1750 auto flashlight | Blocked | Is the sensor available and wired? |
| Guardian app (P2-5) | Built and tested without a phone | Login first (or none on the bot's own computer), owner and admins, Admin dialog, theme, brand. Not on a real phone. See below |
| Windows app to bot connector | Written and tested against the real bot | Not yet built into their app: waits for their files ([[INTEGRATION]]). Meanwhile `python tools/pathguide.py band` does heartbeat and obstacle warnings; not yet run on a real band |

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
- The app has never run on a real phone; an old bot left running hides new behaviour (`python tools/pathguide.py check` catches it).
