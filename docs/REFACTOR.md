---
title: "Refactor plan and tech debt"
type: backlog
tags: [pathguide, tech-debt, firmware]
created: 2026-11-23
updated: 2026-11-26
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
| R-08 | P2 | Audio clips can't be interrupted, so an urgent alert waits behind a long one. | add a "flush" header or a priority byte (protocol change: plan it with the server); also needed so a noise voice alert never delays an obstacle one | 2–3 h | done (compiled): local obstacle and backward-compatible `AUDIO,STOP` on TCP 10001 interrupt an active clip cleanly while preserving `BADGE_AUDIO_V1` framing; not yet tested on device |
| R-09 | P2 | Only single vibration pulses are possible. | `MOTOR,<on>,<off>,<count>` patterns, keeping `MOTOR,<ms>` | 1.5 h | done (compiled): non-blocking multi-pulse state machine added alongside `MOTOR,<ms>`; not yet tested on device |
| R-10 | P2 | "BADGEbeta" names left over from an earlier project (protocol strings, log tags, task names). | rename log tags and task names now; protocol strings only in a coordinated release with the server | 0.5 h + coordinated | open |
| R-11 | P2 | `diagnosticProbe()` prints hardcoded `SIOD=40/SIOC=39` (XIAO pins) while the AI-Thinker board uses 4/5. | print the actual `SIOD_GPIO_NUM`/`SIOC_GPIO_NUM` | 0.2 h | open |
| R-12 | P3 | `activeFrameSize` is declared but never used; `printFramesize` labels any size "(max supported)". | remove or use it; fix the label | 0.2 h | open |
| R-13 | P3 | Audio at 12 kHz may sound muffled; the team asked about changing the speaker. | try 16–22 kHz (the server's TTS must match) before buying hardware | 1 h | open |
| R-14 | P3 | Boot logs go to both `Serial` and `Serial0`, and other logs mix the two. | one logging macro with a level | 0.5 h | open |
| R-15 | P1 | `pulseVibrationMotor()` replaces the shared motor-off deadline on every call. A shorter remote pulse can shorten an active local obstacle pulse; the planned phone-noise vibration adds another trigger. No priority arbitration is implemented. | Before adding noise-triggered vibration, define and test arbitration that preserves local obstacle warnings, including simultaneous triggers and repeated noise. Keep existing protocol commands compatible; treat behavior changes separately from server refactoring. | TBD | done (compiled): `triggerLocalObstacleMotor()` preempts active remote pulses/patterns under `motorMux` and holds priority for `OBSTACLE_COOLDOWN_MS`; remote `MOTOR,...` yields while local obstacle priority is active. Not yet tested on device |
| R-16 | P1 | The motor command takes only a duration (50 to 2000 ms), so a wearer cannot tell a noise vibration from the obstacle warning. | Before the noise feature: choose a distinct pattern (for example short repeated pulses) and keep the obstacle warning as it is; a firmware change the team must flash. | TBD | done (compiled): `MOTOR,<on_ms>,<off_ms>,<count>` (1–5 pulses, 50–2000 ms) added in firmware alongside `MOTOR,<ms>`; relay keeps `MOTOR,<ms>` by default for current flashed bands and cancels remaining pulses if an obstacle arrives mid-pattern. Not yet tested on device |

## Server

The desktop window calls the model, voice and transport services. Review their timeout, alert priority and reconnect behavior once their implementations arrive.

| ID | Pri | Finding | Fix | Effort | Status |
|---|---|---|---|---|---|
| S-01 | P0 | The desktop project relies on sibling BADGEv3 sources and content missing from the upload. The current build stops before a runnable binary. | Recovered the 8 missing `BADGEv3` C# services from `Pathguide/win-x64/Pathguide.dll` (authorized 2026-11-26) into untouched baseline `backups/recovered-baseline-20261126/`, ported to `server/BADGEv3/`, copied `Assets/`, and added conditional MSBuild links to local `Pathguide/win-x64/Runtime` and `Models`. Verify build + live prototype equivalence. | TBD | in progress |
| S-02 | P1 | Recovering the missing C# by decompiling the delivered `Pathguide.dll` (all 8 service names are in it) needs the client's permission, and the result will not be identical to their source. | Authorized by user (2026-11-26); recovered untouched baseline retained in `backups/recovered-baseline-20261126/`; 6 discrepancies (`D-1`–`D-6`) between the older delivered source and compiled app recorded below. | TBD | in progress |

### Discrepancies found between delivered source and compiled app (2026-11-26)

Inspecting `backups/recovered-baseline-20261126/` (decompiled from read-only `Pathguide/win-x64/Pathguide.dll`) against the earlier delivered source in `server/Pathguide/` found 6 concrete differences:

1. **D-1 Auto-Flashlight (`FLASH,1` / `FLASH,0`):** Compiled app checks grayscale frame brightness every 500 ms (`< 42.0` turns ON, `> 68.0` turns OFF) via `AutoFlashlightToggle`, `FlashlightStatusText`, `UserPreferences.AutoFlashlightEnabled = true`, and `Esp32LidarClient.FlashlightStateReceived`. Missing from delivered `MainWindow`. Restored to match compiled prototype.
2. **D-2 Server Motor Pulses (`MOTOR,<ms>`):** Compiled app pulses `MOTOR,650` (min 2 s interval) on LiDAR proximity alert and `MOTOR,350` (min 4 s interval) on `NOT SAFE TO CONTINUE` AI verdicts. Missing from delivered `MainWindow`. Restored to match compiled prototype.
3. **D-3 Spoken Hazard Wording:** Compiled app calls `NavigationGuardrails.BuildHazardVoiceAlert(result, lidarCm)` and `"Obstacle ahead, {steps} away. Stop."` instead of `ToSpokenSummary` + `"Obstacle very close, {distance}. Stop."`. Restored to match compiled prototype.
4. **D-4 Pins & About dialog:** Compiled app includes a `PinsAboutButton` dialog with hardware pinouts and a hardcoded Wi-Fi password string; per `AGENTS.md` Rule 4 (no secrets in Git), no Wi-Fi password is added to tracked source.
5. **D-5 Verified Wire Protocols (`BADGEv3.Streaming`):** Recovered `StreamClient`, `Esp32AudioClient`, `Esp32LidarClient`, and `StoplightWifiClient` match `firmware/pathguide/pathguide.ino` (`UDP 8888 BADGEBETA_DISCOVER/HERE`, `TCP 9999 BADGEBETA_START\n`, `TCP 10000 BADGE_AUDIO_V1\n` 12 kHz mono 16-bit LE PCM, `TCP 10001 LIDAR/FLASH/MOTOR`, plus ESP32-C3 stoplight `UDP 8888 PATHGUIDE_STOPLIGHT_DISCOVER/HERE` & `TCP 10002 LIGHT,<R|Y|G|O>,<sec>,<A|M>`).
6. **D-6 Runtime, Models, Assets:** `Pathguide/win-x64/` contains `Assets/BrandLogo.png`, `Assets/Pathguide.ico`, `Runtime/llama.cpp-vulkan/llama-server.exe`, and `Models/SmolVLM*-Q8_0.gguf`. Small UI assets copied to `server/Pathguide/Assets/`; large runtime/model files stay gitignored and are copied at build time when `Pathguide/win-x64/` is present locally.

### Server snapshot and recovery

User requirement (2026-11-26): **strictly retain the server's existing business logic and observable behavior**. Recovery and structural cleanup must preserve prompts, guardrails, thresholds, alert priority and wording, timing rules, protocol messages, settings defaults, and error/reconnect behavior. Intentional behavior changes need separate user authorization. Where the delivered source and compiled app differ, record the discrepancy and establish the original behavior before proceeding; do not invent missing logic.

Before adding recovered files or refactoring, a complete local snapshot was made of `server/` and the compiled `Pathguide/` directory, including ignored files. Location: `backups/server-before-refactor-20261126-090242/`. This directory is excluded from Git and must be kept unchanged.

- Archive: `server-and-compiled-app.zip` (601 files; 1,501,613,074 source bytes).
- `manifest.json`: original Git commit, creation time, relative paths, file sizes and SHA-256 hashes. Every archived file was read back and matched against its source; source sizes and timestamps and the file inventory were checked for changes during the copy.
- `SHA256SUMS.txt`: archive checksum, `1087262694cedd22bbddb96ab67127c91d3d502f261c33b1eab0a82056512c45`.
- This is a local snapshot on the same disk, not a remote backup. The snapshot preserves the incomplete source handoff as delivered; it does not supply the missing source or establish runtime correctness.

To recover a copy, run from the repository root. Check that the hash below matches `SHA256SUMS.txt`, then extract into the new, empty review directory shown. Keep the archive and the original compiled folder unchanged; review and validate the restored files before replacing any working files.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'backups/server-before-refactor-20261126-090242/server-and-compiled-app.zip'
Expand-Archive -LiteralPath 'backups/server-before-refactor-20261126-090242/server-and-compiled-app.zip' -DestinationPath 'backups/restore-review-20261126'
```

Next: recover the missing services in a separate working location and retain that initial recovered output. Establish a working build, then compare representative inputs, outputs, alerts, failures and reconnects with the original app before structural refactoring. Build success alone does not prove behavior preservation; device-dependent behavior remains unverified until tested on hardware. No recovery or refactoring has started.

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
| A-12 | P2 | The band bridge and web app were confirmed working with a real band on 2026-11-26, but the camera AI has never met real pictures; the 120 cm close distance, the two-answers-in-a-row rule and the prompt are guesses ([[0010-band-bridge-and-camera-ai]]). | check the AI on real pictures; ask the client (Q11) | 3 h | open |
| A-13 | P2 | The PC relay is built (`alerts/band_relay.py`, tested against a fake band); the phone app that sends the events is not, and R-15, R-16 and R-08 are still open on the band. Proposed path in [[0011-native-wearer-listening-app|ADR-0011]]. Noise-triggered vibration and voice have no path to the band yet (both must fire together: `MOTOR` on 10001 and a short PCM clip on 10000; the voice clip queues behind clips already playing, R-08). The band accepts one telemetry client and only the Windows app (no source) sends commands; the band bridge only reads. Browsers also block the phone microphone on a plain `http://` page. | Decide between a relay that shares the band and letting the bridge send `MOTOR` (then the Windows app cannot run beside it); serve the app over HTTPS or build a native app; record the choice in an ADR. | TBD | open |
| A-06 | P1 | The Windows app connector's five hook lines (`server/Pathguide/alert-bot-hooks.patch`) have not been built into the real app. The connector itself is tested against the real bot. | apply the patch, build and run once the team's files arrive (S-01) | 1 h | blocked |
| A-07 | P3 | The browser and tunnel checks run by hand and need Edge or Chrome, the .NET SDK or `cloudflared`; there is no automatic run on every change. | add a CI job, or a single `python tools/check_all.py` | 2 h | open |
| A-04 | P3 | Python 3.13 reports unclosed socket warnings during alert-bot test teardown. | Close the test HTTP server sockets after shutdown and verify a warning-free run. | TBD | open |
| A-08 | P0 | Switching from mock to real events can mislabel demo data as real. Reproduced 2026-11-24: a mock heartbeat with coordinates, disable mock events, then a real heartbeat without coordinates retains the mock fix but reports its source as GPS. Battery can also carry over. | Fixed 2026-11-24: provenance travels with each fix, a simulated position and battery are cleared when the source changes or test data is turned off, and a phone position is kept. Tests in `alerts/tests/test_alert_bot.py`. | done | fixed |

## Native listening follow-up (2026-11-26)

- **A-13 update:** the Expo/NativeWind wearer screen and Android Kotlin listening service now exist in `native/` ([[0012-expo-and-native-listening-engine]]). Synthetic detector and local HTTP checks pass. Native build/device validation, iPhone listening and the guardian WebView remain pending. R-15, R-16 and R-08 remain open. The relay checks an obstacle only at dispatch; a new obstacle during pulses or audio remains an unresolved priority risk. Do not treat the relay check as complete firmware arbitration.
- **A-04 additional evidence:** rerunning existing relay tests on Windows/Python 3.13 printed `WinError 10038` in fake-band accept threads during teardown; the suite still passed 15 tests. Bridge tests passed 19 with unclosed-socket warnings. Repair fixture shutdown separately without weakening assertions.
- **N-01:** tune crowd/spike thresholds, startup baseline, feedback hold, pocket placement and interruption handling on actual phones; implement the deferred iPhone engine. Kotlin service lifecycle, notification controls, wake-lock battery cost and screen-off delivery need device validation.
- **N-02:** the SDK 57 dependency audit reports 3 moderate findings through Expo fingerprint's minimatch dependency. npm's proposed automatic fix downgrades Expo to SDK 52; it was not applied. Track a compatible upstream fix; do not silently force a major downgrade.
