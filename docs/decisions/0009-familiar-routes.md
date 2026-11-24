---
title: "ADR-0009: Familiar routes are learned from grid squares and days, opt-in, and deletable"
type: decision
aliases: [ADR-0009]
status: accepted
deciders: [project developer, client]
tags: [pathguide, adr, privacy, location]
created: 2026-11-24
updated: 2026-11-24
related:
  - "[[0008-wearer-phone-location-via-telegram]]"
  - "[[SPEC]]"
  - "[[PROTOCOL]]"
---

# ADR-0009: Familiar routes are learned from grid squares and days, opt-in, and deletable

## Context

The client wants the map to learn the wearer's usual routes and let guardians know about a departure ([[SPEC]], the familiar routes add-on). That is the first feature that keeps where a person walks, which [[SPEC]] NFR-4 (RA 10173) says needs the wearer's agreement, a retention time and deletion.

## Decision

Pattern-based route recognition with these limits:

- **Opt-in by the wearer:** it records nothing until the wearer says yes (a button in the setup guide, or `/learnroutes`). The owner's switch started off; at the owner's request (2026-11-24) it now starts **on** (`PATHGUIDE_ROUTE_LEARNING=false` starts it off), and the owner can still switch it off at any time. The wearer's yes is the gate that matters.
- **No trail:** a walk is stored as the set of ~28 m grid squares it crossed and its day. No exact coordinates, no times. Stops of 5 minutes or more are a square and a day.
- **30 days:** older walks and stops are deleted.
- **Deletable:** the wearer (`/forgetroutes`) or the owner (Admin) deletes everything and the yes is withdrawn; removing the wearer's phone does the same.
- **Only real positions:** the wearer's phone or a GPS band. Simulated positions are checked but never recorded.
- **Defaults to confirm with the client (Q11):** a route is familiar after 3 walks; a departure is 150 m from the nearest familiar square for 2 minutes. Both are settings the owner can change.

## Consequences

- It reveals habits (where the wearer lives and goes). Every guardian who can see the wearer's location can also see the familiar routes and frequent places, so the notice the guardians accept should say so (the wording needs the team adviser's approval).
- A phone sends few updates while the wearer stands still, so stops and frequent places may be missed (REFACTOR A-10).
- Walks are stored in `alerts/routes.json` (gitignored). On a cloud host this needs the lasting disk ([[0007-deployment-and-device-integration]]).
- Not tried on real walks, only synthetic ones.
