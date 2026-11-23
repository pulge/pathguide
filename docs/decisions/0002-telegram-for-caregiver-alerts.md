---
title: "ADR-0002: Telegram bot for caregiver alerts"
type: decision
aliases: [ADR-0002]
status: accepted
deciders: [Mark Jason Fulguerinas]
tags: [pathguide, adr]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[SPEC]]"
  - "[[PROTOCOL]]"
  - "[[alerts/README]]"
---

# ADR-0002: Telegram bot for caregiver alerts in phase 1

## Context

The panel asked for the device to be connected to a phone so the user's companions are alerted if
something happens. The sprint is two days. Caregivers need reliable push notifications with a location on
Android and iPhone.

## Decision

Use a Telegram bot (`alerts/alert_bot.py`) for phase 1. Keep a caregiver web app as an optional phase 2 item.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Telegram bot (chosen) | instant push on Android and iPhone; built-in maps and live location; no app to build or install beyond Telegram; free | caregivers need Telegram; less "custom app" look for the panel |
| Web app (PWA) | custom look; stronger "application" story | push on iPhone needs home-screen install (iOS 16.4+); hosting, auth and a database; 2–3× the effort |
| SMS through a GSM module | works without internet | extra hardware and a SIM; costs per message |
| Native Android app | full control | longest to build; no iPhone; out of scope |

## Consequences

- Phase 1 is deliverable without the server or hardware, by testing with `fake_device.py`.
- The bot's HTTP `/event` endpoint is front-end agnostic: a web app can consume the same events later.
- Caregivers must install Telegram and pair with the code.
