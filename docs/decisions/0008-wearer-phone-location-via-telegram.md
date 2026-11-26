---
title: "ADR-0008: The wearer's location comes from the wearer's phone, through Telegram Live Location"
type: decision
aliases: [ADR-0008]
status: accepted
deciders: [project developer, client]
tags: [pathguide, adr, location, privacy]
created: 2026-11-24
updated: 2026-11-26
related:
  - "[[0006-bot-as-guardian-api-gateway]]"
  - "[[0007-deployment-and-device-integration]]"
  - "[[PROTOCOL]]"
  - "[[SPEC]]"
---

# ADR-0008: The wearer's location comes from the wearer's phone, through Telegram Live Location

## Context

The prototype has no GPS (confirmed 2026-11-24), so until now every position on the map was a simulated walk. The client wants the location to be based on the wearer's phone. It must keep updating with the phone locked, on both Android and iPhone. A web page (the guardian PWA) cannot do that reliably in the background, and a separate PathGuide wearer app would take much longer than the time left.

## Decision

Use **Telegram Live Location**. The owner pairs the wearer's Telegram account from Admin with a one-time code (`/wearer <code>`). The wearer shares Live Location with the bot in a private chat. The bot treats those updates as the wearer's position, separate from the band's connection status ([[PROTOCOL]] 6.7).

## Why

- Telegram is already the caregivers' channel, so no new app is installed, signed in or kept updated on the wearer's phone.
- Telegram's own apps handle background location on both Android and iPhone.
- The wearer starts, stops and ends the share themselves, which fits the consent rule in [[SPEC]] NFR-4.
- It keeps the location source separate from the band, so it works before the team's desktop app is connected.

## Consequences

- **Real-phone result (2026-11-26):** the developer confirmed locked-screen updates work on a real phone, with no problems. Not recorded: which systems, update frequency while stationary, battery use, and what happens when the share's time runs out.
- The wearer needs a Telegram account and must remember to start the share. A share that ended gives no position, shown as an old position and an age.
- Phone location never counts as the band being online, so the offline alert and obstacle alerts still come only from the band.
- The same paired phone can raise an SOS with `/sos`, because the band has no SOS button yet. It is a typed command, so it is a stopgap and not a replacement for a physical button.
- The wearer sets the phone up through a guided chat for a person who cannot see the screen: `/initialize` or a setup link, numbered buttons, optional voice messages and a confirmed SOS button ([[PROTOCOL]] 6.9). Not tried with VoiceOver or TalkBack.
- The bot stores the wearer's chat id and first name in `settings.json`, never a location trail.
- If Telegram proves unreliable on locked phones, the fallback is a dedicated PathGuide wearer app. The bot's side (a position with a source, and the band's status kept apart) would not change.
