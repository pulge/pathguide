---
title: "Status"
type: status
status: active
tags: [pathguide, status]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[SPEC]]"
  - "[[CHANGELOG]]"
  - "[[REFACTOR]]"
  - "[[TESTING]]"
  - "[[AGENTS]]"
---

# Status

**Last updated:** 2026-11-23 by the developer (with Claude)
**Current goal:** Phase 1 sprint, due **Wed 2026-11-25** (see [[SPEC#3. Phases|SPEC §3]])
**Next event:** 2026-11-25, type **UNKNOWN** (demo / re-defense / competition)

Update this file at the end of every work session: overwrite "Now", and move finished items to [[CHANGELOG]].
Keep it under one screen.

## Now

Start with [[RUN-AND-TEST]] for the Windows commands and expected results. On 2026-11-23 all seven offline alert-bot tests passed on committed `main` (`7ac3d1d`, Python 3.13.15). The matching firmware compiled with Arduino CLI 1.6.0 and ESP32 core 4.0.0 (84% flash). The wearable bench test is pending. Socket cleanup warnings are tracked as A-04 in [[REFACTOR]].

| Item | State | Notes |
|---|---|---|
| P1-1 Telegram caregiver alerts | Pairing, SOS acknowledgement, offline warning and recovery confirmed on a real phone | The bot logged the SOS acknowledgement at 19:31:29. The phone received the offline warning with the last simulated location at 19:36 and the back-online message at 19:39 when fake-device heartbeats resumed. |
| P1-2 Firmware speed fixes (R-01, R-02, R-03, R-04) | R-01, R-02, R-03, R-04, R-06 **compiled, not tested on device** | branch `fix/firmware-r04-command-polling` has all five. **Flashing needs `secrets.h`** (copy `secrets.example.h`). R-05, R-07 and the simulator are parked. |
| P1-3 AI wording + crowded detection | Partial desktop source received, build blocked | .NET build reports eight missing BADGEv3 service sources. Assets, runtime and models are also absent. See [[RUN-AND-TEST]]. |
| P1-4 BH1750 auto flashlight | blocked | is the sensor available and wired? |

## Blocked on the team (see [[SPEC#8. Assumptions and open questions|SPEC §8]])

- [ ] Q2 Complete server package from the working PC, including the BADGEv3 sibling folder and Pathguide assets
- [ ] Q1 What the Wednesday event is
- [ ] Q3 Exact board and module
- [ ] Q4 SmolVLM variant, runtime, PC GPU
- [ ] Q5 Parts owned (BH1750, GPS, SOS button, microphone)
- [ ] Q6 Hotspot setup
- [ ] Q7 Voice language
- [ ] Q8 Flashlight and motor driver wiring

## Next steps

1. Confirm that the phone received one low-battery alert when the simulated battery first dropped below the configured threshold. The updated bot also logs `device back online` on recovery. See [[RUN-AND-TEST]].
2. Firmware: send the R-01 to R-04 + R-06 build to the team to flash, with the `secrets.h` step. Ask them to change the hotspot password. Then R-05 frame-rate cap and R-07 outdoor LiDAR threshold.
3. Restore the missing server dependencies and reproduce the team's camera-to-voice run. The ten original upload files are tagged `server-intake-20261123`. A verified working server baseline is pending.
4. For Wednesday, propose the tested Telegram alert prototype and prioritize the Wi-Fi-off firmware bench check. Confirm what the panel expects.
5. Guardian app (see [[RUN-AND-TEST]] §6, [[PROTOCOL]] §6, [[GUARDIAN-DESIGN]], [[0006-bot-as-guardian-api-gateway|ADR-0006]]): login first (loading screen, then an opaque login page with the privacy notice and the 4-digit Telegram code), roles (the first caregiver to pair is the admin), an Admin dialog (setup checklist, phones with Sign out, test-data switch, Telegram test message), theme button, minimizable panel, brand mark and icons. 30 bot tests, 5 app tests and a 39-check browser flow (`tools/e2e/guardian_flow.py`) pass, and the screens were looked at in headless Edge. **Not yet seen on a real phone** (touch, iPhone home-screen app). The privacy notice wording is a draft that the team's adviser must approve. Settings now live in one `.env` (`setup` creates it; your current `alerts/config.json` keeps working until you run it). The Windows app connector is written and tested against the real bot (`docs/INTEGRATION.md`); it is not yet built into the app, which waits for the team's files. Next: you try it on a phone, then the C# server hook and real GPS wait for the team's files. Backend, push and route learning wait for the client (phones, scope, price, hazards, route rules).

## Parked (least priority)

- (Nothing parked for the guardian app design: it is adopted, see [[GUARDIAN-DESIGN]].)

## Risks

- Missing server dependencies block runtime testing and could delay P1-3.
- No hardware on the developer side, so firmware changes are "compiled, not device-tested" until the team flashes them.
- A demo on Wednesday means freezing features Tuesday night and keeping a rollback build.
