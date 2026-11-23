---
title: "ADR-0003: On-device LiDAR warning"
type: decision
aliases: [ADR-0003]
status: proposed
deciders: [Mark Jason Fulguerinas, PathGuide team]
tags: [pathguide, adr]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[PROTOCOL]]"
  - "[[TESTING]]"
  - "[[REFACTOR]]"
  - "[[SPEC]]"
  - "[[ARCHITECTURE]]"
---

# ADR-0003: On-device LiDAR warning (fast path)

## Context

Today every obstacle warning takes a round trip: ESP32 → Wi-Fi → server → decision → `MOTOR` command → ESP32.
That adds network and server delay, and there's no warning at all when Wi-Fi drops. The risk to a blind user
calls for the fastest possible first warning.

## Decision

The ESP32 vibrates on its own when LiDAR reads below a threshold (default 150 cm, set with `CFG,OBSTACLE_CM`),
with a cooldown so it doesn't buzz constantly. It tells the server (`LOCAL,OBSTACLE,<cm>`) so the server can
add a voice alert without doubling the vibration.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| On-device threshold (chosen) | about 10–100 ms; works offline; simple | can't tell what the obstacle is (the voice alert does that) |
| Keep server-only | one place for logic | slow; fails when Wi-Fi drops |

## Consequences

- Alert logic is split between the device (first warning) and the server (what and where). [[PROTOCOL]] documents both.
- Needs field tuning of the threshold and cooldown, and a test with Wi-Fi off ([[TESTING]]).
