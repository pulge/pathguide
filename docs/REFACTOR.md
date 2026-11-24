---
title: "Refactor plan and tech debt"
type: backlog
tags: [pathguide, tech-debt, firmware]
created: 2026-11-23
updated: 2026-11-24
related:
  - "[[PROTOCOL]]"
  - "[[TESTING]]"
  - "[[STATUS]]"
  - "[[AGENTS]]"
  - "[[0003-on-device-lidar-fast-path]]"
---

# Refactor plan and tech debt

Findings from reviewing the baseline firmware and partial desktop delivery (2026-11-23).
The baseline is clean and defensive: **incremental fixes, not a rewrite.**

Rules:
- Fix in priority order. P0 = affects safety, the response-time goal, or the demo.
- One finding per commit: `refactor(firmware): R-03 ...` or `fix(firmware): R-05 ...`.
- Never change the protocol during a sprint unless [[PROTOCOL]] and the server change in the same commit.
- Prove behavior is unchanged (or measured to be better) with the simulator or a device test before marking a finding done.

Status: `open` · `in progress` · `done (compiled)` · `done (device-tested)` · `won't fix`

## Firmware

| ID | Pri | Finding | Fix | Effort | Status |
|---|---|---|---|---|---|
| R-01 | P0 | Frames are 1280×720 (`MAX_FRAME_SIZE FRAMESIZE_HD`), more than SmolVLM needs. It slows Wi-Fi and inference. The comment calls this "low-latency", which it isn't. | default to `FRAMESIZE_VGA` (or QVGA after benchmarking); fix the comment | 0.5 h | done (compiled). Now VGA; benchmark QVGA later |
| R-02 | P0 | Obstacle vibration needs a round trip through the server, so there's no warning when Wi-Fi or the server is slow or down. | on-device threshold check in `lidarTask` → `pulseVibrationMotor`, with a cooldown; send `LOCAL,OBSTACLE,<cm>` (PROTOCOL §4) | 2 h | done (compiled). Threshold 150 cm, 2 readings, 1.5 s cooldown; starts before Wi-Fi since R-03 |
| R-03 | P0 | Wi-Fi: setup blocks forever, and nothing reconnects if Wi-Fi drops mid-walk. | non-blocking connect with timeout; reconnect watchdog task; LiDAR fast path (R-02) runs regardless | 2 h | done (compiled). `setup()` no longer waits; `wifiTask` retries every 15 s and re-opens UDP after a drop. Unverified on device: that the TCP listening sockets survive a reconnect |
| R-04 | P1 | Server commands are read only once per 100 ms telemetry cycle, so they can wait up to 100 ms. | poll commands every ~5 ms in their own loop and keep sending telemetry at 100 ms; consider a faster LiDAR rate (TF-Luna supports much faster than 10 Hz) | 1 h | done (compiled): commands polled every 5 ms. LiDAR rate deliberately left at 10 Hz, because R-02's 2-reading debounce assumes it; raising it needs the debounce made time-based first |
| R-05 | P1 | The camera streams as fast as possible and competes with audio and telemetry on the hotspot. | cap the frame rate (config) or capture on server request | 1–2 h | open |
| R-06 | P1 | Wi-Fi name and password are hardcoded in `pathguide.ino` and were shared in plain text. | move them to a gitignored `secrets.h` with a `secrets.example.h`; change the hotspot password | 0.5 h | done (compiled): credentials moved. **Still open on the team's side:** change the hotspot password, because the old one remains in git history (tag `baseline-20261123` and earlier commits) |
| R-07 | P1 | LiDAR readings with strength < 100 are thrown out, which may silently disable detection in sunlight. | measure outdoors; make the threshold configurable; report "LiDAR blind" to the server instead of failing silently | 1 h | open |
| R-08 | P2 | Audio clips can't be interrupted, so an urgent alert waits behind a long one. | add a "flush" header or a priority byte (protocol change: plan it with the server) | 2–3 h | open |
| R-09 | P2 | Only single vibration pulses are possible. | `MOTOR,<on>,<off>,<count>` patterns, keeping `MOTOR,<ms>` | 1.5 h | open |
| R-10 | P2 | "BADGEbeta" names left over from an earlier project (protocol strings, log tags, task names). | rename log tags and task names now; protocol strings only in a coordinated release with the server | 0.5 h + coordinated | open |
| R-11 | P2 | `diagnosticProbe()` prints hardcoded `SIOD=40/SIOC=39` (XIAO pins) while the AI-Thinker board uses 4/5. | print the actual `SIOD_GPIO_NUM`/`SIOC_GPIO_NUM` | 0.2 h | open |
| R-12 | P3 | `activeFrameSize` is declared but never used; `printFramesize` labels any size "(max supported)". | remove or use it; fix the label | 0.2 h | open |
| R-13 | P3 | Audio at 12 kHz may sound muffled; the team asked about changing the speaker. | try 16–22 kHz (the server's TTS must match) before buying hardware | 1 h | open |
| R-14 | P3 | Boot logs go to both `Serial` and `Serial0`, and other logs mix the two. | one logging macro with a level | 0.5 h | open |

## Server

The desktop window calls the model, voice and transport services. Review their timeout, alert priority and reconnect behavior once their implementations arrive.

| ID | Pri | Finding | Fix | Effort | Status |
|---|---|---|---|---|---|
| S-01 | P0 | The desktop project relies on sibling BADGEv3 sources and content missing from the upload. The current build stops before a runnable binary. | Restore the handoff listed in [[RUN-AND-TEST]] and verify the desktop build and one camera-to-voice test. | TBD | open |

## Alert bot

| ID | Pri | Finding | Fix | Effort | Status |
|---|---|---|---|---|---|
| A-01 | P2 | Network calls to Telegram happen while holding the state lock, so a slow Telegram delays the HTTP response to the server. | queue outgoing messages on a worker thread (the server already sends fire-and-forget, so this is low impact) | 1 h | open |
| A-02 | P3 | Caregiver text is English only. | Filipino `TEXT` table, chosen in config | 0.5 h | open |
| A-03 | P3 | Runs on the same PC as the server, so the offline alert can't fire if the PC dies. | optional cloud deployment (phase 2) | 2–3 h | open |
| A-05 | P2 | Guardian app sessions never expire, and one phone can't be signed out on its own. The Telegram `/start` block is per chat, so one person with many accounts can keep guessing the pair code. | session expiry and a list or sign-out command; a global limit on wrong pair codes; require a longer `pair_code` | 2 h | open |
| A-09 | P2 | The wearer's guided setup keeps its step in memory, so a bot restart in the middle needs `/initialize` again. The voice clips are English only (the Windows voice Zira); a Filipino voice or human recordings can replace the files (`alerts/voice/<step>.ogg`). | persist the step; record Filipino clips once the language is chosen (Q7) | 2 h | open |
| A-10 | P2 | Route learning has not met real walks. The stop rule needs a position after 5 minutes of standing still, and Telegram sends fewer updates then, so frequent places may be missed. The defaults (3 walks, 150 m, 2 min) are guesses until Q11 is answered. | tune on real phones; ask the client | 2 h | open |
| A-11 | P2 | The hazard kinds are listed in three places: `HAZARD_KINDS` in `alerts/pathguide_alerts/bot.py` with their texts in `texts.py`, the wording in `mobile/src/feed.ts`, and the labels in `alerts/band_vision.py`. Adding a kind means editing all of them. | one list the bot serves to the app, or a shared file | 2 h | open |
| A-12 | P2 | The band bridge and its camera AI have never met a real band or real pictures; the 120 cm close distance, the two-answers-in-a-row rule and the prompt are guesses ([[0010-band-bridge-and-camera-ai]]). | run them on the real band; check the AI on real pictures; ask the client (Q11) | 3 h | open |
| A-06 | P1 | The Windows app connector's five hook lines (`server/Pathguide/alert-bot-hooks.patch`) have not been built into the real app. The connector itself is tested against the real bot. | apply the patch, build and run once the team's files arrive (S-01) | 1 h | blocked |
| A-07 | P3 | The browser and tunnel checks run by hand and need Edge or Chrome, the .NET SDK or `cloudflared`; there is no automatic run on every change. | add a CI job, or a single `python tools/check_all.py` | 2 h | open |
| A-04 | P3 | Python 3.13 reports unclosed socket warnings during alert-bot test teardown. | Close the test HTTP server sockets after shutdown and verify a warning-free run. | TBD | open |
| A-08 | P0 | Switching from mock to real events can mislabel demo data as real. Reproduced 2026-11-24: a mock heartbeat with coordinates, disable mock events, then a real heartbeat without coordinates retains the mock fix but reports its source as GPS. Battery can also carry over. | Fixed 2026-11-24: provenance travels with each fix, a simulated position and battery are cleared when the source changes or test data is turned off, and a phone position is kept. Tests in `alerts/tests/test_alert_bot.py`. | done | fixed |
