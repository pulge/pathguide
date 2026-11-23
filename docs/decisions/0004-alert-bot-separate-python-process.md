---
title: "ADR-0004: Alert bot as a separate Python process"
type: decision
aliases: [ADR-0004]
status: accepted
deciders: [Mark Jason Fulguerinas]
tags: [pathguide, adr]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[ARCHITECTURE]]"
  - "[[PROTOCOL]]"
  - "[[alerts/README]]"
---

# ADR-0004: Alert bot as a separate Python process

## Context

Caregiver alerts had to be built before the C# server code was available. The bot needs internet; the
safety-critical server must not slow down because Telegram is slow.

## Decision

Run the bot as its own process (Python standard library, no pip), receiving events from the server over local HTTP (`POST /event`).

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Separate Python process (chosen) | built without the server; a Telegram outage can't crash the server; runs on any PC with Python; easy to test | one more process to start; two languages in the repo |
| Inside the C# server | one process; one language | blocked until the server code arrives; Telegram errors could affect the server |
| Cloud service | survives the PC shutting down | hosting setup; internet needed for server→cloud |

## Consequences

- The server needs only about 15 lines (fire-and-forget HTTP POST; see [[alerts/README]]).
- Could be ported into the server or the cloud later without changing the event format.
- Startup: run both (a `start.bat` that launches the server and the bot is a phase 2 nicety).
