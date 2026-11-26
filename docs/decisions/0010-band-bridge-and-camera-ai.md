---
title: "ADR-0010: A read-only band bridge connects the band to the bot, with an optional camera AI"
type: decision
aliases: [ADR-0010]
status: accepted
deciders: [project developer]
tags: [pathguide, adr, firmware, alerts, ai]
created: 2026-11-24
updated: 2026-11-26
related:
  - "[[0003-on-device-lidar-fast-path]]"
  - "[[0007-deployment-and-device-integration]]"
  - "[[INTEGRATION]]"
  - "[[PROTOCOL]]"
  - "[[AI_MODEL]]"
---

# ADR-0010: A read-only band bridge connects the band to the bot, with an optional camera AI

## Context

The planned way to get the band's events to caregivers was the Windows desktop app posting them to the bot ([[0007-deployment-and-device-integration]]). On 2026-11-24 we still had only a compiled build of that app, with no source, so the hook patch cannot be built into it. The research team's shared firmware sketch is identical to the baseline we imported: it sends `LIDAR,...` telemetry on TCP 10001 but has no `LOCAL,OBSTACLE` line (that line is ours, from [[0003-on-device-lidar-fast-path]], never flashed or tested on a device). The band serves one telemetry client and one camera client at a time. The app's own AI runs a SmolVLM server on `127.0.0.1:8085`.

## Decision

1. Add `alerts/band_bridge.py` (`python tools/pathguide.py band`). It connects to the band's telemetry, **only reads**, and posts to the bot's `POST /event`: a `heartbeat` while readings arrive, and a `hazard obstacle_close` with the distance, from the band's own `LOCAL,OBSTACLE` line or, for the firmware the team flashed, from two valid readings in a row at or under 120 cm. It sends the band no command, no position and no battery. Obstacle warnings to the wearer never depend on it (AGENTS.md rule 1).
2. Add an **optional, off-by-default** camera AI (`--ai`, `alerts/band_vision.py`): it reads the band's camera, asks the local llama.cpp vision server whether it sees a vehicle, stairs or a crowd, and posts `vehicle_ahead`, `stairs_ahead` or `crowd_ahead` after two matching answers in a row. The bot and app word these as AI guesses.
3. The three AI hazard kinds are a first proposal. Which hazards caregivers should get stays the client's question (Q11).

## Consequences

- Caregivers can get the band's heartbeat and obstacle warnings without the desktop app, with the firmware already on the band.
- The bridge cannot run beside the desktop app, because the band takes one telemetry client (and one camera client with `--ai`).
- Written from the firmware source and the protocol and tested against a fake band, a fake camera and a fake model. On 2026-11-26 the developer confirmed the web app works with the real band. The camera AI has not met real pictures, and it may miss hazards or raise false alarms.
- The desktop app's own AI (its prompt and rules) is unavailable to us, so `--ai` is our own, simpler check.
- The noise feature in [[SPEC]] P2-6 would reopen the read-only choice: the band takes one telemetry client and only the Windows app sends commands, so it would need a relay or a bridge that sends `MOTOR`, and a new ADR.

## Alternatives not taken

- **Hook the compiled desktop app:** impossible without source.
- **A relay that shares the band between the app and the bridge:** possible, more risk and untestable without the band; not built. It is the option if both must run at once.
- **Change the firmware to post to the bot over HTTPS:** a flash and a firmware change the team must do; kept as the fallback in [[INTEGRATION]].
- **Wait for the team's source:** the demo is on 2026-11-25.
