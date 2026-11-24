---
title: "ADR-0006: The alert bot is the guardian app's gateway (interim)"
type: decision
aliases: [ADR-0006]
status: accepted
deciders: [project developer]
tags: [pathguide, adr, mobile, alerts]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[0004-alert-bot-separate-python-process]]"
  - "[[0005-guardian-app-backend]]"
  - "[[PROTOCOL#6.5 Read side (CURRENT in the alert bot, see 0006-bot-as-guardian-api-gateway|ADR-0006)|PROTOCOL §6.5]]"
  - "[[ARCHITECTURE]]"
---

# ADR-0006: The alert bot is the guardian app's gateway (interim)

## Context

The guardian app needs real data to leave mock mode, but the client has not yet confirmed phones, scope or price, so [[0005-guardian-app-backend|ADR-0005]] (a cloud backend) is only proposed. The phone cannot reach the ESP32, which sits behind the PC's hotspot. The bot already receives every event from the server over local HTTP and already holds the latest fix, battery, online state and SOS state. The research plan says no database and one device per server.

## Decision

Add the app's read API to the alert bot, as in [[PROTOCOL]] §6.5: `GET /api/state`, `GET /api/events` and `POST /api/events/<id>/ack`, plus `POST /api/pair`. A guardian signs in once with a short code from the Telegram `/appcode` command (4 digits, 10 minutes, single use, cancelled after 5 wrong guesses) and gets a long session token, stored by the bot as a hash. Keep the last 200 events in memory. Let the bot serve the built app (`mobile/dist`) so the app and API share one origin, with no cross-origin setup. For access from a phone, put one HTTPS tunnel in front of the bot's port. The app polls every 4 s.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Bot as gateway (chosen) | works today with no new vendor or account; reuses the SOS and offline logic and its tests; matches the no-database rule; one tunnel for app and API | the PC must be on; sessions never expire and there is no way to list or revoke one phone (only `/unpair`, which signs out all of a caregiver's phones); no web push (needs a package the bot avoids); events are lost on restart |
| Build the cloud backend now (ADR-0005) | survives the PC being off; real push | spends effort before the client confirms scope and price; needs accounts and hosting |
| Direct phone to ESP32 | no PC in the path | not reachable behind the hotspot; the firmware has no app protocol |

## Consequences

- The app talks only to the contract in PROTOCOL §6, so swapping the gateway for the cloud backend later changes the source of the data, not the app screens.
- A public tunnel makes the bot reachable from the internet. Without a signed-in session `/health` shows nothing private and the API refuses. Anyone who can get paired in Telegram can ask for app codes, so use a `pair_code` of at least 6 characters; the bot now blocks a chat for 15 minutes after 5 wrong pair codes, but it cannot stop one person using many Telegram accounts.
- Keep the bot's listen host on `127.0.0.1`; the tunnel connects locally.
- Roles: the first caregiver to pair is the **owner** (always an admin, cannot be removed or unpair while owner; can hand ownership to another caregiver with `/makeowner` or Admin, and then stays an admin); any admin can add an admin, and only the owner can remove one. The admin page and the admin page (setup checks, phones, test data switch, test message) is served by the bot too. Admin rights come from Telegram pairing, not from the app, so there is still no separate password to manage. A cloud backend (ADR-0005) would replace this with real accounts and roles.
- Sign-in has three modes (`PATHGUIDE_AUTH_MODE`). The default `auto` skips sign-in only for requests from the bot's own computer, judged by the loopback address **and** the host name **and** the absence of any tunnel or proxy header, because a tunnel reaches the bot from the computer itself. `always` is for a cloud host; `off` answers only this computer. Tested with look-alike requests and a real Cloudflare tunnel.
- Telegram stays the alert push until web push is built.
- Revisit when the client confirms phones, scope and price.
