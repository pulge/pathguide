---
title: "PathGuide index"
type: index
tags: [pathguide, index, moc]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[STATUS]]"
  - "[[SPEC]]"
  - "[[ARCHITECTURE]]"
---

# PathGuide: map of notes

Start with [[STATUS]]. Open the graph view to see how everything connects.

To run the project, follow [[RUN-AND-TEST|Run and test PathGuide on Windows]]. For a short ten-minute path (with optional sections on the hosted copy, the wearer's phone, familiar routes, the real band and the Android native listening app), use [[DEMO-KIT]] (PDF export: `docs/PathGuide-Demo-Kit.pdf`). To put it online, follow [[DEPLOY]]. To set up the wearer's phone screen by screen, follow [[WEARER-SETUP]].

## Where things stand
- [[STATUS]]: current goal, blockers, next steps
- [[CHANGELOG]]: what changed, by version
- [[REFACTOR]]: tech debt and cleanup plan (R-xx firmware, S-xx server, A-xx alert bot)

## What we're building
- [[SPEC]]: scope, requirements, acceptance criteria, [[SPEC#8. Assumptions and open questions|open questions]]
- [[ARCHITECTURE]]: components, network, alert paths, latency budget
- [[PROTOCOL]]: every message between device, server and bot
- [[HARDWARE]]: parts and pin map
- [[AI_MODEL]]: vision model, prompts, swapping models
- [[TESTING]]: automated tests, response-time method, field tests, pre-demo checklist

## Why it is the way it is (ADRs)
- [[0001-keep-esp32-pc-architecture|ADR-0001]]: keep ESP32 + PC, no Raspberry Pi
- [[0002-telegram-for-caregiver-alerts|ADR-0002]]: Telegram for caregiver alerts
- [[0003-on-device-lidar-fast-path|ADR-0003]]: on-device LiDAR warning (proposed)
- [[0004-alert-bot-separate-python-process|ADR-0004]]: alert bot as a separate process
- [[0005-guardian-app-backend|ADR-0005]]: guardian app backend (proposed)
- [[0006-bot-as-guardian-api-gateway|ADR-0006]]: the alert bot as the guardian app's gateway (interim)
- [[0007-deployment-and-device-integration|ADR-0007]]: where the bot runs, and how the real device connects (proposed)
- [[0008-wearer-phone-location-via-telegram|ADR-0008]]: the wearer's location comes from the wearer's phone through Telegram Live Location
- [[0009-familiar-routes|ADR-0009]]: familiar routes from grid squares and days, opt-in and deletable
- [[0010-band-bridge-and-camera-ai|ADR-0010]]: a read-only band bridge connects the band to the bot, with an optional camera AI
- [[0011-native-wearer-listening-app|ADR-0011]] (proposed): a native wearer listening app and a PC relay for phone-noise alerts on the band
- [[0000-template|Template]] for the next one

## Components
- Alert bot: [[alerts/README]]
- Firmware: `firmware/pathguide/` (live); the as-received version is the git tag `baseline-20261123`
- Windows desktop server in `server/Pathguide/`. See [[RUN-AND-TEST]] for missing dependencies. The ESP32 protocol simulator is still planned.

## For agents
- [[AGENTS]]: rules, commands, conventions
- [[INTEGRATION]]: connecting the Windows desktop app to the alert bot and the guardian app
- [[GUARDIAN-DESIGN]]: the guardian app screen design (adopted), with notes on the real build
- [[ORCA-WORKFLOW]]: parallel work with Orca and Antigravity (Gemini) worktrees, and which model and effort per worker

## Native listening prototype (2026-11-26)

- [[NATIVE-APP]]: Expo build, local relay setup, detector defaults and real-phone checklist
- [[0012-expo-and-native-listening-engine|ADR-0012]]: Expo, TypeScript and NativeWind, with a local Android Kotlin listening service
