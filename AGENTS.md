---
title: "Agent guide"
type: agent-guide
aliases: [AGENTS]
tags: [pathguide, agents]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[INDEX]]"
  - "[[STATUS]]"
  - "[[SPEC]]"
  - "[[ARCHITECTURE]]"
  - "[[PROTOCOL]]"
  - "[[HARDWARE]]"
  - "[[AI_MODEL]]"
  - "[[TESTING]]"
  - "[[REFACTOR]]"
---

# AGENTS.md

Context for AI coding agents (Claude Code, Codex, Antigravity / Gemini CLI, Copilot, Cursor, IBM Bob).
This is the **single source of truth** for agents.
Read this file fully, then `docs/STATUS.md`, before changing anything.

## Project in one paragraph

PathGuide is a wearable arm-and-waist band that helps blind and visually impaired users walk safely.
An **ESP32-S3-CAM** streams camera frames and **TF-Luna LiDAR** distances over Wi-Fi to a **C# .NET server**
on a Windows PC. The server asks a small vision-language model (**SmolVLM**) what's in the frame,
combines that with the LiDAR distance, and sends back **voice alerts** (PCM audio) plus **vibration** and
**flashlight** commands. A separate **alert bot** notifies caregivers on Telegram (SOS, offline, location).
It's a junior high school research project. The software is developed remotely by a contractor.

## Repo map

```
firmware/pathguide/     ESP32-S3 Arduino sketch (pathguide.ino, Camera.h)
                        (as-received firmware = git tag baseline-20261123; restore with
                         `git checkout baseline-20261123 -- firmware/pathguide`)
server/Pathguide/       Windows x64 WinUI desktop project (.NET 8), partial client delivery
server/BADGEv3/         expected sibling for linked services, Runtime/ and Models/ (missing; the client's compiled build is in the git-ignored, read-only Pathguide/ folder)
alerts/                 Telegram caregiver alert bot (Python, standard library only); voice clips in alerts/voice/
mobile/                 Guardian PWA starter (Vite + TypeScript + Leaflet), mock mode only
tools/simulator/        fake ESP32 that speaks the real protocol (planned)
docs/                   spec, architecture, protocol, hardware, model, testing, decisions
```

## Read before working

| Doc | Read when |
|---|---|
| `docs/STATUS.md` | always: current state, blockers, next steps |
| `docs/RUN-AND-TEST.md` | when setup, run commands or expected test results change, verify and update the tester's steps in the same change |
| `docs/SPEC.md` | deciding what's in or out of scope |
| `docs/PROTOCOL.md` | touching anything that talks between firmware, server and bot |
| `docs/HARDWARE.md` | touching pins, sensors or wiring |
| `docs/AI_MODEL.md` | touching prompts, the vision model or alert wording |
| `docs/ARCHITECTURE.md` | adding a component or changing the data flow |
| `docs/TESTING.md` | before saying anything is "done" |
| `docs/REFACTOR.md` | before cleaning up code |
| `docs/decisions/` | before reversing an earlier choice |
| `docs/ORCA-WORKFLOW.md` | before starting parallel work: Orca/Antigravity worktrees, rules for workers, Gemini/Claude model and effort per task |

## Commands

```bash
# Alert bot
python alerts/alert_bot.py                        # needs .env (python tools/pathguide.py setup creates it)
python alerts/tests/test_alert_bot.py             # end-to-end tests, no internet needed (alerts/tests/test_band_bridge.py tests the band bridge, alerts/tests/test_band_relay.py the band relay)
python tools/pathguide.py setup|check|start|fake|band|relay|send   # set up, check and run the bot and guardian app (see docs/RUN-AND-TEST.md)
python tools/test_pathguide.py                   # tests for that helper (python tools/make_voice_prompts.py remakes the voice clips)
python tools/e2e/notifier_check.py              # the Windows app's alert-bot connector against the real bot (needs the .NET SDK)
python tools/e2e/tunnel_check.py                  # optional: a real tunnel must not skip sign-in (needs internet and cloudflared)
python tools/e2e/guardian_flow.py                # browser test of the guardian app sign-in and admin flow (needs mobile/dist built, and Edge or Chrome)
python alerts/fake_device.py --key <key>          # fake device: s=SOS o=offline b=low battery h=hazard

# Firmware (Arduino CLI; board: ESP32S3 Dev Module, PSRAM: OPI, USB CDC on boot)
arduino-cli compile --fqbn "esp32:esp32:esp32s3:PSRAM=opi,CDCOnBoot=cdc" --build-path C:/ard-build firmware/pathguide
# Windows: a space in the user name (C:\Users\First Last) breaks the ESP32 core's link step. Keep the Arduino
# data dir (directories.data in %LOCALAPPDATA%\Arduino15\arduino-cli.yaml = C:\arduino-data) and --build-path
# on space-free paths. Tested with ESP32 core 4.0.0, arduino-cli 1.6.0.
# Agents can't flash hardware: mark firmware changes "compiled, not tested on device" in docs/STATUS.md.

# Windows desktop server, from repo root. Missing handoff files are listed in docs/RUN-AND-TEST.md §5.
dotnet build server/Pathguide/Pathguide.csproj -p:Platform=x64
# After a successful build on Windows:
dotnet run --no-build --project server/Pathguide/Pathguide.csproj -p:Platform=x64
```

## Hard rules

1. **Safety first: obstacle alerts must never depend on the network, the AI or Telegram.** The LiDAR
   close-obstacle warning must keep working if Wi-Fi drops or the model is slow.
2. **Protocol strings are a contract.** `BADGEBETA_DISCOVER`, `BADGEBETA_HERE`, `BADGEBETA_START`,
   `BADGE_AUDIO_V1`, and the telemetry lines in `docs/PROTOCOL.md` must change on **both** sides together.
   Never rename them during a sprint.
3. **Backward compatible commands.** `MOTOR,<ms>`, `FLASH,0` and `FLASH,1` must keep working. Add new forms; don't replace old ones.
4. **No secrets in git.** Wi-Fi password, bot token, pair code and device key go in gitignored files
   (`.env`, which also feeds `firmware/pathguide/secrets.h` and the Windows app's `alert-bot.json`; older: `alerts/config.json`).
5. **Keep a known-good build.** Before a demo, tag the last working firmware and server (`git tag demo-YYYYMMDD`).
   No new features within 12 hours of a demo, only fixes.
6. **Don't invent facts about hardware or the server.** If something is marked UNKNOWN in the docs, ask; don't assume.
7. **Out of scope unless `docs/SPEC.md` changes:** Raspberry Pi migration, fall detection, native app-store app.

## Conventions

- Notes: the repo is an Obsidian vault. Every `.md` note starts with frontmatter (`title`, `type`, `tags`, `created`, `updated`, `related`; ADRs also `status`, `deciders`). In `docs/`, link notes with `[[wikilinks]]` (in table rows write `[[Note\|alias]]`). `docs/INDEX.md` is the hub: add new notes there.
- Commits: Conventional Commits (`feat(firmware): ...`, `fix(server): ...`, `docs: ...`). Scopes:
  `firmware`, `server`, `alerts`, `mobile`, `simulator`, `docs`.
- Firmware: keep the existing style (Arduino C++, `Serial0` for logs, FreeRTOS tasks pinned to cores).
  Support ESP32 Arduino core 3.x first; keep the 2.x branches only where they already exist.
- Sign-in: anything that lets a request skip sign-in must keep passing the look-alike request tests in `alerts/tests/test_alert_bot.py` and `python tools/e2e/tunnel_check.py`. A tunnel connects from the computer itself, so the client address alone never proves a request is local.
- Commands in docs and in messages the tools print must work in **Windows PowerShell 5.1**, which is the client's shell (the developer uses Git Bash, so a bash-only line passes here and fails there). Do not chain with the double ampersand (use `;` or separate lines), do not set variables with `export` or in front of a command, no heredocs or command substitution, and no `rm`, `cp` or `touch` (use `Remove-Item` and so on). Forward slashes in paths are fine. Run `python tools/test_pathguide.py`: it checks the docs for these.
- Instructions that include a command with a value to fill in (a code, a token, a name) must show the value as a `<placeholder>`, say to type the real value in its place **without the brackets**, and give an example (`/wearer <code>`, for example `/wearer 123456`). Say when a command takes nothing after it (`/appcode`). Never write "send the command and the code".
- Alert bot: Python standard library only (it must run on a school PC with no pip installs). All
  caregiver-facing text lives in the `TEXT` dict.
- User-facing voice alerts: short, most urgent first, one alert at a time. Filipino or English per `docs/SPEC.md`.
- Measure, don't guess: any "faster" claim needs before/after numbers in `docs/TESTING.md`.

## End of every session

1. Update `docs/STATUS.md` (done, in progress, blocked, next), and bump `updated:` in the frontmatter of every note you edited.
2. Add user-visible changes to `CHANGELOG.md` under `Unreleased`.
3. If you made a lasting choice (library, architecture, protocol change), add an ADR in `docs/decisions/`.
4. If you found tech debt you didn't fix, add it to `docs/REFACTOR.md`.

## Server recovery and refactor constraint (user instruction, 2026-11-26)

Strictly retain the existing server business logic and observable behavior during recovery and refactoring. Preserve prompts, guardrails, thresholds, alert priority and wording, timing rules, protocol messages, settings defaults, and error/reconnect behavior. Any intentional behavior change is separate work requiring explicit user authorization; do not silently fix or simplify it during a refactor. Record discrepancies between the delivered source and compiled app instead of guessing.

Before adding recovered files or changing server code, retain the verified snapshot described in `docs/REFACTOR.md`, under "Server snapshot and recovery". Never modify that snapshot or the original `Pathguide/` compiled reference. Recover into a separate working location, keep the initial recovered output for comparison, and verify behavior against the original before claiming equivalence. A successful build alone does not establish equivalence.
