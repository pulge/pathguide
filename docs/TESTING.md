---
title: "Testing"
type: guide
tags: [pathguide, testing]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[SPEC]]"
  - "[[PROTOCOL]]"
  - "[[ARCHITECTURE]]"
  - "[[REFACTOR]]"
  - "[[alerts/README]]"
  - "[[0003-on-device-lidar-fast-path]]"
---

# Testing

## 1. Automated

| What | Command | Needs |
|---|---|---|
| Alert bot and guardian API (87 tests, including the wearer's phone location: pairing, device key, SOS and acknowledgement, offline, battery, hazards, sign-in codes and sessions, owner and admins, test data, the three sign-in modes, settings loader, error pointers, the wait Telegram asks for on Too Many Requests) | `python alerts/tests/test_alert_bot.py` | Python only, no internet. The band bridge has `python alerts/tests/test_band_bridge.py` (19 tests, against a fake band, a fake camera and a fake model) |
| The helper script (31 tests: setup, `.env`, Windows app and firmware files, Telegram check, start-up summary, and that the docs use no bash-only commands) | `python tools/test_pathguide.py` | Python only, no internet |
| Guardian app logic (9 tests) | `cd mobile; npm test` | Node 24 |
| Guardian app in a browser, with sign-in, Admin tabs and local mode (104 checks) | `python tools/e2e/guardian_flow.py` | built app, Edge or Chrome |
| Windows app connector against the real bot (20 checks) | `python tools/e2e/notifier_check.py` | .NET SDK |
| A real tunnel is not treated as this computer | `python tools/e2e/tunnel_check.py` | internet, `cloudflared` (optional) |
| Firmware compiles | `arduino-cli compile --fqbn "esp32:esp32:esp32s3:PSRAM=opi,CDCOnBoot=cdc" --build-path C:/ard-build firmware/pathguide` (see [[AGENTS]] for the Windows path note) | ESP32 core 3.x or 4.x |
| Windows desktop server | `dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64` | Blocked on missing BADGEv3 files. See [[RUN-AND-TEST]] for the build result and handoff list. |
| Server against the simulator (planned) | `python tools/simulator/fake_esp32.py` | laptop webcam |

## 2. Measuring response time

"Response time" has to mean the same thing every time. Use these definitions:

| Metric | Start | End |
|---|---|---|
| **T_local** (on-device warning) | LiDAR reading below the threshold | motor GPIO goes high |
| **T_ai** (AI voice alert) | frame captured on the ESP32 | first audio sample of the matching alert reaches the I2S |
| **T_server** (server only) | complete frame received | first PCM byte sent |

How:
1. Sync the clocks: the server stamps receive times. The ESP32 logs `millis()` at capture and at first playback, and the server logs both ends of each stage. Join the logs on a frame ID (PROPOSED: add a 4-byte frame counter to the camera header).
2. A simpler cross-check that needs no code: film the setup at 60 fps with the person or obstacle and the speaker both in frame, then count frames from "obstacle appears" to "sound starts". 1 frame ≈ 16.7 ms.
3. Record every trial. Report the mean, standard deviation, median and p95. The research plan uses the mean and SD, ANOVA plus Tukey across distances, and chi-square/Fisher for detection.

## 3. Field tests (from the research plan)

| Test | Procedure | Trials |
|---|---|---|
| Person / non-person detection accuracy | target at 1, 3, 5, 8 m; check the detected label and the alert | 15 per distance |
| Person detection response time | time from appearance to voice alert | 15 per distance |
| Non-person detection response time | same, for non-person obstacles | 15 per distance |
| Flashlight / lighting detection | normal, reduced and very low light; check the detection and the flashlight | 15 per condition |
| Traffic light detection | red, yellow and green at 1, 3, 5, 8 m | 10 per distance |

Add for the new features:
- **On-device warning:** 1 m obstacle with Wi-Fi off, 15 trials, T_local.
- **SOS delivery:** press SOS, then time until the caregiver's phone buzzes. 10 trials, on mobile data and on Wi-Fi.
- **Offline alert:** turn the device off, then check the alert arrives about 90–100 s later.
- **Reconnect:** turn the hotspot off for 30 s, then on, then time until alerts work again.
- **Outdoor LiDAR:** count invalid LiDAR readings in direct sun against indoors (strength < 100 is dropped).

## 4. Before/after log

See the separate guardian app checks below for the proposed post-sprint delivery.

Every optimization gets a row. No row means no "faster" claim.

| Date | Change | Metric | Before | After | n | Notes |
|---|---|---|---|---|---|---|
| | | | | | | |

## 5. Pre-demo checklist

- [ ] Last working firmware and server tagged (`git tag demo-YYYYMMDD`), and the team knows how to switch back (under 5 min).
- [ ] No new features in the last 12 hours, only fixes.
- [ ] Battery fully charged; spare power bank.
- [ ] Hotspot name and password match the firmware; the PC auto-connects.
- [ ] Server starts and finds the device in under 30 s after power-on.
- [ ] Alert bot running; a test SOS arrives on a caregiver phone; phone notifications on and not silenced.
- [ ] Volume tested in a noisy room.
- [ ] One full walk-through rehearsal: obstacle, person, traffic light, dark, SOS.

## Guardian app acceptance checks

These are planned checks. For Wednesday, use the already runnable Telegram procedure in [[RUN-AND-TEST]] and record the physical band's Wi-Fi-off bench result separately.

| Milestone | Trial | Pass condition |
|---|---|---|
| First screen | Open the app on a target phone with `?mock=1`, replay a short synthetic walk, then stop updates. | The map pans and zooms. The marker follows the sample route, shows its last update, then holds its last position with a stale label. Mock mode stays visible. |
| Real location and access | Pair an authorized phone and try a second, unpaired account. Send valid and missing GPS fixes. | Only the paired guardian sees the wearer's data. Time and stale status distinguish a current fix from a last-known one. |
| Alerts and push | On each agreed platform, enable push, close the app and trigger SOS, offline/recovery, low battery and an agreed major hazard twice. | The phone receives the expected notification. Opening it shows the matching feed entry. SOS can be acknowledged. Repeat hazards respect the agreed suppression interval. |
| Route add-on | Use repeated example walks and a separately labeled test set containing a normal trip, GPS drift, a detour and a signal gap. | Named routes remain distinct from suggested ones. Record correct, missed and false deviation alerts against agreed thresholds. Check consent, access and deletion before trials with real trips. |
| Sign-in and admin flow | Run `python tools/e2e/guardian_flow.py` after `npm run build`. | All checks pass: login page first, wrong and right code, session kept on reload, Admin dialog for the admin only, Sign out ends the session on the server, a regular guardian is refused admin data. |
| Sign-in modes | Run `python tools/e2e/guardian_flow.py` (part two) and `python tools/e2e/tunnel_check.py`. On a real phone, open the tunnel link while the bot runs in the default mode. | The bot's own computer opens straight to the map (**This computer** tag). The phone through the tunnel gets the privacy notice and the code box, never the map. A request that only looks local (a tunnel's name, a proxy header, another web page) is refused. |

## Native listening checks (2026-11-26)

The Expo/NativeWind implementation is in `native/`; steps and provisional thresholds are in [[NATIVE-APP]]. Windows, Node 24.19.0, Expo 57.0.34, NativeWind 4.2.7, JDK 21.0.13.1 and Kotlin CLI 2.1.20 were used.

- `npm.cmd run typecheck` from `native/`: passed.
- `npm.cmd test`: 5 endpoint/status and configuration checks passed.
- `npm.cmd run test:engine`: 21 checks passed against the production Kotlin detector, address validator and transport: PCM levels, calibration, crowd duration/reset/cooldown, spike onset/release/cooldown, feedback hold, capture gaps, invalid readings, private endpoints, actual local HTTP bodies, partial health, suppressed replies, redirects, oversized replies and no sends after closing. Synthetic samples and this PC's private adapter only.
- `npm.cmd run export:android`: Android JavaScript bundle exported. Expo Android prebuild succeeded; autolinking found `org.pathguide.noise.NoiseListenerModule`. These checks do not compile the Android service or produce an APK. See the latest native compile status in [[STATUS]].
- Existing relay and bridge suites: 15 and 19 tests passed. Relay teardown printed Windows socket-close exceptions and the bridge printed socket resource warnings; see the A-04 follow-up in [[REFACTOR]]. Existing code and assertions were not changed.

**Not performed:** real phone capture, locked-screen delivery, battery drain, TalkBack, permission/interruption lifecycle, real Wi-Fi/band outputs or overlapping obstacle/noise. No latency improvement or one-second compliance is claimed.

For physical timing, record the detector decision and both first motor movement and first audible sample using a shared timing reference. The app's decision-to-HTTP-reply duration is not end-to-end latency. Relay timings stop at socket sends. Do not subtract unsynchronized phone and PC clocks. Use synchronized instrumentation or an external bench recording and record uncertainty. Report median, p95, maximum, misses and suppression across at least 15 trials per trigger, screen on/off and after network recovery. The one-second goal starts at the decision; the crowd's 3-second persistence window is separate.
