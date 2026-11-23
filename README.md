---
title: "PathGuide"
type: overview
tags: [pathguide, overview]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[INDEX]]"
  - "[[AGENTS]]"
  - "[[STATUS]]"
  - "[[SPEC]]"
  - "[[ARCHITECTURE]]"
---

# PathGuide

An AI-assisted arm-and-waist band that helps blind and visually impaired people walk safely.
It detects obstacles and hazards, gives short voice and vibration alerts, turns on a light in the dark,
and lets caregivers get SOS alerts and the user's location on their phones.

## How it works

```
 Wearable (ESP32-S3-CAM)                  Windows PC                         Caregiver phone
 ┌──────────────────────┐   Wi-Fi    ┌──────────────────────────┐  internet  ┌──────────────┐
 │ camera, TF-Luna LiDAR│──frames───▶│ C# server ── SmolVLM     │            │   Telegram   │
 │ speaker, vibration,  │──LiDAR────▶│   │  decides alerts      │──events──▶ │ SOS, offline,│
 │ flashlight, GPS*     │◀──audio────│   │  text-to-speech      │  alert bot │ live location│
 │ SOS button*          │◀──commands─│   └─▶ alert bot (Python) │──────────▶ │              │
 └──────────────────────┘            └──────────────────────────┘            └──────────────┘
                                                                     * planned
```

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

The folder map is in [`AGENTS.md`](AGENTS.md); current progress is in [`docs/STATUS.md`](docs/STATUS.md).

## Quick start

The next proposed delivery is a standalone guardian mobile app. Its first milestone is an interactive map using a simulated route. The planned features and client decisions are in the [guardian app proposal](docs/SPEC.md#guardian-mobile-app-proposal).

Start with the [Windows run and test guide](docs/RUN-AND-TEST.md). It walks through the offline test, a test SOS on a phone, firmware compilation and a bench check with Wi-Fi off.

**Alert bot:** see [`alerts/README.md`](alerts/README.md). Create a bot with @BotFather, copy
`.env.example` to `.env` (or run `python tools/pathguide.py setup`, which does it for you), then run `python tools/pathguide.py start`.

**Firmware:** open `firmware/pathguide/` in Arduino IDE 2.x. Board: *ESP32S3 Dev Module*, PSRAM *OPI*.
**First, copy `firmware/pathguide/secrets.example.h` to `secrets.h` in the same folder and enter your hotspot
name and password.** The build stops with a "Missing secrets.h" message until you do. `secrets.h` is gitignored,
so the password never goes into the repo. Then upload.

**Windows desktop server.** The client supplied a partial WinUI project in [server/Pathguide](server/Pathguide/). See [the desktop build and handoff checklist](docs/RUN-AND-TEST.md#5-build-the-windows-desktop-server) for the missing files and build command.

## Documentation

- [`docs/SPEC.md`](docs/SPEC.md): scope, requirements, acceptance criteria
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): components, data flow, latency budget
- [`docs/PROTOCOL.md`](docs/PROTOCOL.md): every message between device, server and bot
- [`docs/HARDWARE.md`](docs/HARDWARE.md): parts and pin map
- [`docs/AI_MODEL.md`](docs/AI_MODEL.md): vision model, prompts, how to swap models
- [`docs/TESTING.md`](docs/TESTING.md): test plan, how response time is measured, pre-demo checklist
- [`docs/REFACTOR.md`](docs/REFACTOR.md): known tech debt and cleanup plan
- [`docs/STATUS.md`](docs/STATUS.md): where things stand right now
- [`docs/decisions/`](docs/decisions/): why things are the way they are (ADRs)
- [`CHANGELOG.md`](CHANGELOG.md): what changed, by version
- [`AGENTS.md`](AGENTS.md): rules and context for AI coding agents

## Credits

Research team: (student names). Technical consultant (software): project developer.
