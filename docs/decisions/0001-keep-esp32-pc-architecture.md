---
title: "ADR-0001: Keep the ESP32 + PC server architecture"
type: decision
aliases: [ADR-0001]
status: accepted
status_note: "pending team confirmation"
deciders: [Mark Jason Fulguerinas, PathGuide team]
tags: [pathguide, adr]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[ARCHITECTURE]]"
  - "[[SPEC]]"
  - "[[AI_MODEL]]"
---

# ADR-0001: Keep the ESP32 + PC server architecture (no Raspberry Pi)

## Context

The team's plans list "change/add a microcontroller (Raspberry Pi)". The current system streams from an
ESP32-S3-CAM to a C# server on a Windows PC that runs SmolVLM. The team's top goal is faster response time,
and the deadline is days away.

## Decision

Keep the ESP32-S3 + PC server architecture. A Raspberry Pi is out of scope for this contract.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Keep ESP32 + PC (chosen) | firmware and server already work; PC runs the model faster; no rewiring | needs the PC within Wi-Fi range |
| Raspberry Pi replaces the PC | portable, no laptop | SmolVLM on a Pi is likely much slower, which works against the response-time goal; new server platform; new wiring; weeks of work |
| Raspberry Pi replaces the ESP32 | Linux on the device | throws away the working firmware; more power use; bigger enclosure |

## Consequences

- Speed work goes into frame size, an on-device LiDAR warning, model choice and audio, not a new platform.
- To revisit later, write a new ADR with benchmark numbers for SmolVLM on the Pi.
