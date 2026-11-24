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
and lets caregivers get SOS alerts and the user's location on their phones, in Telegram and in a guardian web app.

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

Start with the [Windows run and test guide](docs/RUN-AND-TEST.md). Its "Start here" section gets the alert bot and the guardian app running on one PC with a simulated wearer in about ten minutes, and it lists every check and what it should print. It also covers a test SOS on a phone, firmware compilation and a bench check with Wi-Fi off.

**Alert bot and guardian app:** create a bot with @BotFather, then from this folder run:

```
python tools/pathguide.py setup                          # creates .env (the one settings file), builds the app
python tools/pathguide.py start --fake-device            # the bot, which also serves the app, and a simulated wearer
```

Open `http://127.0.0.1:8787/`. To put the app online, see [`docs/DEPLOY.md`](docs/DEPLOY.md); the hosted demo runs at https://pathguide-njsr.onrender.com. More in [`alerts/README.md`](alerts/README.md) and [`docs/GUARDIAN-DESIGN.md`](docs/GUARDIAN-DESIGN.md). Phones and other computers sign in with a code from the bot; the computer that runs it does not need to.

**Firmware:** open `firmware/pathguide/` in Arduino IDE 2.x. Board: *ESP32S3 Dev Module*, PSRAM *OPI*.
**First create `firmware/pathguide/secrets.h` with your hotspot name and password:** put them in `.env` and run
`python tools/pathguide.py setup --firmware` (or copy `secrets.example.h` to `secrets.h` and edit it).
The build stops with a "Missing secrets.h" message until you do. `secrets.h` is gitignored,
so the password never goes into the repo. Then upload.

**Windows desktop server.** The client supplied a partial WinUI project in [server/Pathguide](server/Pathguide/). See [the desktop build and handoff checklist](docs/RUN-AND-TEST.md#5-build-the-windows-desktop-server) for the missing files and build command, and [`docs/INTEGRATION.md`](docs/INTEGRATION.md) for how it connects to the alert bot.

## Documentation

- [`docs/SPEC.md`](docs/SPEC.md): scope, requirements, acceptance criteria
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): components, data flow, latency budget
- [`docs/PROTOCOL.md`](docs/PROTOCOL.md): every message between device, server and bot
- [`docs/HARDWARE.md`](docs/HARDWARE.md): parts and pin map
- [`docs/AI_MODEL.md`](docs/AI_MODEL.md): vision model, prompts, how to swap models
- [`docs/TESTING.md`](docs/TESTING.md): test plan, how response time is measured, pre-demo checklist
- [`docs/REFACTOR.md`](docs/REFACTOR.md): known tech debt and cleanup plan
- [`docs/STATUS.md`](docs/STATUS.md): where things stand right now
- [`docs/RUN-AND-TEST.md`](docs/RUN-AND-TEST.md): how to run everything, every check, and troubleshooting
- [`docs/INTEGRATION.md`](docs/INTEGRATION.md): connecting the Windows desktop app, or the band bridge, to the bot
- [`docs/GUARDIAN-DESIGN.md`](docs/GUARDIAN-DESIGN.md): the guardian app's screens and rules
- [`docs/decisions/`](docs/decisions/): why things are the way they are (ADRs)
- [`CHANGELOG.md`](CHANGELOG.md): what changed, by version
- [`AGENTS.md`](AGENTS.md): rules and context for AI coding agents

## Credits

Research team: (student names). Technical consultant (software): (name).
