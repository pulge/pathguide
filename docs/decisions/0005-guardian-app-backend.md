---
title: "ADR-0005: Guardian app backend"
type: decision
aliases: [ADR-0005]
status: proposed
deciders: [project developer]
tags: [pathguide, adr, mobile, backend]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[SPEC#Guardian mobile app proposal]]"
  - "[[PROTOCOL#6. Guardian app fix and event contract (PROPOSED, v1)|PROTOCOL §6]]"
  - "[[ARCHITECTURE]]"
  - "[[0002-telegram-for-caregiver-alerts]]"
  - "[[0004-alert-bot-separate-python-process]]"
---

# ADR-0005: Guardian app backend

**Status: proposed.** Do not build the backend until the client confirms phones, scope and price (SPEC Q10, Q11). The mock-mode app in `mobile/` needs no backend.

## Context

The guardian app needs things the PWA cannot do alone: store the latest fix and the alert feed, know which guardian is paired to which wearer, push a notification when the app is closed, and keep working when the school PC is off. The server and bot run on a Windows PC behind a phone hotspot, so the app cannot talk to them directly. Constraints: free or near-free, a junior high school research project, one developer, a short timeline.

## Decision (proposed)

- **Supabase** for the database (Postgres), sign-in, row-level access so a guardian only reads their paired wearer's data, and realtime updates to the open app.
- **Vercel** (or any static host with HTTPS) for the PWA. Needed for install and push on phones.
- **Web Push** (VAPID) sent from a Supabase Edge Function when a new `sos`, `offline`, `low_battery` or `hazard` event arrives.
- The **alert bot keeps its job** and also forwards each event, in the [[PROTOCOL]] §6 shape, to the backend with a device key. Telegram stays as a backup channel. A failed forward is logged and dropped; it never blocks the bot or the local warning.
- Maps stay on OpenStreetMap tiles. No Google Maps billing.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Supabase + Vercel (proposed) | one free service for data, sign-in and realtime; row-level security fits "only my wearer"; Postgres suits trail queries for route learning later | free projects pause after a period of no activity; free limits must be checked against the real plan before the defense |
| Firebase (Firestore + Cloud Messaging) | mature push on Android; generous free tier | NoSQL makes trail and route queries harder; a second vendor to learn; iPhone web push still needs the home-screen install |
| Extend the Python bot into the backend, self-host on the school PC | no new vendor; reuses code | the PC must be on and reachable over HTTPS; public exposure of a home server; no push without extra work |
| Native app (Expo) with Expo push | most reliable phone push, real APK | extra packaging work and price (+₱1,000–2,000); iPhone build needs a paid Apple developer account |

## Consequences

- The backend is a second place that holds location data. Before storing any trail, agree consent, access, retention and deletion with the wearer (NFR-4). Store only the latest fix until then.
- Keep the app and the bot free of provider-specific code behind the §6 contract, so the backend can be swapped.
- Web push on iPhone works only after the app is added to the home screen, and on Android it works in the browser. Test on both target phones before promising it.
- Not verified yet: current Supabase and Vercel free-tier limits, pause behavior, and push delivery with the app closed. Check before choosing, and record numbers in [[TESTING]].
- Supersedes nothing. Revisit if the client wants a native Android APK.
