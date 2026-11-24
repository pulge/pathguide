---
title: "ADR-0007: Where the bot runs, and how the real device connects to it"
type: decision
aliases: [ADR-0007]
status: proposed
deciders: [project developer]
tags: [pathguide, adr, deployment, integration]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[0004-alert-bot-separate-python-process]]"
  - "[[0005-guardian-app-backend]]"
  - "[[0006-bot-as-guardian-api-gateway]]"
  - "[[ARCHITECTURE]]"
  - "[[REFACTOR]]"
---

# ADR-0007: Where the bot runs, and how the real device connects to it

**Status: proposed.** Hosting prices and free-tier limits below are from memory and not verified. Check each provider's current page before paying for anything.

> **Update 2026-11-24:** a hosted demo now runs on Render's free plan (one container: bot, app and simulated wearer, sign-in mode `open`), kept awake by an UptimeRobot monitor. Steps and state: [[DEPLOY]]. The decision below for real use (sign-in `always`, a persistent disk, then a cloud backend) still stands.

## Context

The alert bot is not a website. It is a long-running Python process that polls Telegram all the time, keeps the latest position and alerts in memory, and keeps three small files (`caregivers.json`, `guardians.json`, `settings.json`). It also serves the built guardian app. Hosts that only serve static files (Cloudflare Pages, Vercel, Netlify) cannot run it.

The real chain is ESP32 to the team's Windows server over the hotspot, then the server to the bot. The ESP32 only talks to the PC, so the PC has to be on for the wearer to work at all.

## Options

| Option | What it is | For | Against |
|---|---|---|---|
| **A. PC plus a Cloudflare quick tunnel** | Everything runs on the PC; a temporary HTTPS address in front | no hosting, no deploy, nothing new to fail; the whole chain stays local; free | the address changes every start, so an installed phone app breaks; the PC must be on |
| **B. PC plus a Cloudflare named tunnel** | The same, with a fixed address | stable address; free; can also add Cloudflare Access (a login at the edge) in front of the page | needs a domain managed in Cloudflare (a small yearly cost) and a one-time setup; the PC must be on |
| **C. Render web service** | The bot in a Docker container, deployed from Git | easiest cloud deploy; HTTPS and a stable `*.onrender.com` address; survives the PC being off | free instances sleep when idle and have no lasting disk, so Telegram polling stops and pairings are lost; an always-on instance with a disk is a paid plan |
| **D. AWS (Lightsail or a small EC2)** | A small VM with the bot as a service | full control; a lasting disk; fixed IP | the most setup (VM, firewall, HTTPS with a proxy such as Caddy, updates); more to maintain |
| **E. Cloudflare Pages or Workers** | Static or serverless hosting | free, fast | cannot run this bot (it needs a process that stays up); would mean rewriting it |

## Decision (proposed)

1. **For Wednesday: option A**, or B if a domain is available. The whole demo is local, so a cloud host adds a failure point (venue Wi-Fi, hotspot internet) for no gain. The PC has to be on for the ESP32 anyway.
2. **After Wednesday, if the team wants alerts to survive the PC being off (REFACTOR A-03): option C or D**, with the bot in the cloud and only the small notifier on the PC posting to it. Choose C for the least work, D for the most control. Do not choose a host with a free tier that sleeps.
3. **Never run two bots with the same Telegram token.** Telegram delivers each message to only one poller, so a bot on the PC and one in the cloud would each miss messages and break pairing and acknowledgements. Stop one before starting the other.

## How the real device connects

- **The one integration point** is the team's Windows server posting events to the bot: `POST <bot address>/event` with the header `X-Device-Key` and the JSON in [[PROTOCOL]] section 5 and 6.1 (`heartbeat` about every 10 s while the LiDAR link is up, `sos`, `hazard` with `obstacle_close`, plus `lat` and `lon` when there is a GPS fix). A fire-and-forget C# snippet is in `alerts/README.md`. It is outbound HTTPS only, so it works through the phone hotspot and needs no open port.
- The bot address is the only thing that changes between local use (`http://127.0.0.1:8787`) and a cloud host (`https://<name>.onrender.com`). The device key stays in the server's own config, never in Git.
- **How you know it works:** the admin checklist row "Events from the real device" turns OK, and the Admin page shows the last real event time. Until then it says To do, which is the honest state today.
- **If the team's source cannot be rebuilt** (their files are still missing): the ESP32 could post heartbeat and SOS to the bot itself over HTTPS, but that is a firmware change and a flash, and it skips the PC's LiDAR link as the "device is alive" signal. Treat it as the fallback, not the plan.
- Set `accept_mock_events` to false once real events flow, so the fake device cannot raise alerts.

## What each layer guards (already built)

| Layer | Guard |
|---|---|
| The app page and its files | public on purpose: they contain no data or secrets. The app shows the login page first and the Admin button only to an admin. This is the page guard; it is for the user, not for security |
| `GET /health` | public, returns only `{ "ok": true }` |
| `POST /api/pair` | public by necessity; a code is 4 digits, single use, valid 10 minutes, and 5 wrong guesses cancel all waiting codes |
| `/api/state`, `/api/events`, acknowledge, sign out | a signed-in guardian (a long random session token) |
| `/api/admin/*` | a signed-in admin; everyone else gets 403 |
| `POST /event` | the device key |

For a polished demo this is enough. Before real use, the known gaps are: sessions never expire (REFACTOR A-05), the pair-code block is per Telegram chat, and a token in the browser's storage can be read by any script that runs on the page. Cloudflare Access in front of the page (option B) would hide even the login page from strangers.

## Changes a cloud host needs (not built yet)

- **Set `PATHGUIDE_AUTH_MODE=always` on a cloud host.** `auto` would also ask phones for a code (a host's public name is never "this computer"), but a host should not depend on that judgement, and `always` makes it explicit.
- **Settings from environment variables: done.** Every setting can be a `PATHGUIDE_...` variable (a real one, or a line in `.env`), including `PATHGUIDE_DATA_DIR` for the folder on a lasting disk. Still to do: map the host's own `PORT` to `PATHGUIDE_LISTEN_PORT` in the container start command (reading `PORT` automatically was left out on purpose, because other tools set it on a developer's computer).
- Listen on all interfaces behind the host's HTTPS, and keep the three state files on a lasting disk (a path from an environment variable).
- A Dockerfile that builds the app with Node, then runs the bot with Python, and a `render.yaml` for option C.
- Trust the host's proxy header for the client address if a per-address limit is ever added.

## Consequences

- Choosing A keeps the demo risk low and defers all hosting work.
- Choosing C or D later is a small code change plus a deploy, not a redesign, because the app, the API and the device contract do not change.
- The bot in the cloud fixes the case where the PC dies: the offline alert can then actually fire.
