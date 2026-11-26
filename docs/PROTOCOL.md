---
title: "Protocol"
type: reference
tags: [pathguide, protocol, firmware, server, alerts]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[ARCHITECTURE]]"
  - "[[HARDWARE]]"
  - "[[REFACTOR]]"
  - "[[TESTING]]"
  - "[[AGENTS]]"
  - "[[alerts/README]]"
  - "[[0003-on-device-lidar-fast-path]]"
---

# Protocol

Every message between the firmware, the server and the alert bot.
Source of truth for the current behavior: `firmware/pathguide/pathguide.ino` (baseline 2026-11-23).
**Changing anything here means changing both sides in the same commit.** See the hard rules in [[AGENTS]].

Status markers: **CURRENT** = in the firmware today. **PROPOSED** = planned, not implemented yet.

## 1. Discovery: UDP 8888 (CURRENT)

| Direction | Payload (ASCII) |
|---|---|
| server → broadcast | `BADGEBETA_DISCOVER` |
| device → sender | `BADGEBETA_HERE <MAC> <IP>:9999` e.g. `BADGEBETA_HERE 34:85:18:AA:BB:CC 192.168.43.20:9999` |

The device replies to the sender's IP and port. The names come from an earlier project ("BADGEbeta").
Don't rename them; see [[REFACTOR]] R-10.

## 2. Camera stream: TCP 9999 (CURRENT)

- The device is the TCP server. One client at a time; a new client replaces the old one only after the old one disconnects.
- Handshake: the client sends `BADGEBETA_START` (it can appear anywhere in the first bytes).
- Then the device sends frames back to back, as fast as it can:
  `[4-byte big-endian length][JPEG bytes]`
- Frames without a JPEG start (`FF D8`) or end (`FF D9`) marker are dropped. If a send stalls for more than 1 s, the device closes the connection to keep the framing intact.
- Current frame: 640×480 (`FRAMESIZE_VGA`), JPEG quality 12, 2 frame buffers in PSRAM, newest frame wins. (Baseline was 1280×720; changed in R-01. Each frame carries its own JPEG dimensions, so the framing is unchanged.)

## 3. Audio: TCP 10000 (CURRENT)

- The device is the TCP server. The client sends the handshake `BADGE_AUDIO_V1\n` (exact bytes).
- Then any number of clips: `[4-byte big-endian length][PCM bytes]`
  - PCM: 16-bit signed little-endian, **mono, 12 000 Hz**.
  - The length must be even, greater than 0, and at most 2 MiB. Otherwise the device drops the connection.
- The device copies mono to both stereo channels and plays through the MAX98357.
- Clips play one after another; there's no interrupt yet. (PROPOSED: a priority interrupt, [[REFACTOR]] R-08.)

## 4. Telemetry and commands: TCP 10001 (CURRENT)

The device is the TCP server. Lines are ASCII and end with `\n`.

### Device → server, every 100 ms

```
LIDAR,<distance_cm>,<strength>,<temp_c>,<valid 0|1>
FLASH,<0|1>
MOTOR,<0|1>
```

`valid = 1` when distance > 0, distance ≠ 0xFFFF, strength ≥ 100, and strength ≠ 0xFFFF.
Note: a strength below 100 is common in strong sunlight or against dark surfaces, so the reading counts as invalid outdoors. See [[TESTING]].

### Device → server, on an event

```
LOCAL,OBSTACLE,<distance_cm>
```

Sent right after the `MOTOR` line, **only when the device vibrated on its own** because a valid LiDAR reading was closer than the threshold (default 150 cm; [[0003-on-device-lidar-fast-path|ADR-0003]], FR-1). The device warns first and doesn't wait for the server, so the server should add the voice alert (what and where) **without sending another `MOTOR`**. Rules on the device: 2 consecutive close readings are needed, and warnings are at least 1.5 s apart. The vibration happens even if no server is connected; the line is only sent when one is.

### Server → device

| Command | Effect |
|---|---|
| `FLASH,1` / `FLASH,0` | flashlight on / off |
| `MOTOR,<ms>` | one vibration pulse, clamped to 50–2000 ms (yields to local obstacle priority, R-15) |
| `MOTOR,<on_ms>,<off_ms>,<count>` | non-blocking multi-pulse pattern (50–2000 ms on/off, 1–5 pulses; R-16/R-09, compiled not device-tested; yields to local obstacle priority, R-15) |
| `AUDIO,STOP` | interrupts any currently playing `BADGE_AUDIO_V1` clip cleanly while preserving TCP framing (R-08, compiled not device-tested; local obstacles also trigger this automatically) |
| `CFG,OBSTACLE_CM,<cm>` | sets the on-device obstacle warning threshold, clamped to 30–400 cm. Resets to 150 on reboot. |

Commands longer than 32 characters are thrown away. Commands are read every 5 ms (R-04), so a command waits
about 5 ms, not up to 100 ms as in the baseline. Telemetry is still sent every 100 ms (the LiDAR is sampled at 10 Hz;
the on-device obstacle warning counts readings at that rate, see [[REFACTOR]] R-02).

### PROPOSED additions (backward compatible)

| Direction | Line | Purpose |
|---|---|---|
| device → server | `GPS,<lat>,<lon>,<fix 0\|1>,<sats>` | about 1 per second, from the GPS module |
| device → server | `SOS` | sent once per SOS button press (debounced) |
| device → server | `BATT,<pct>` | battery level, if a voltage divider is added |
| device → server | `LUX,<lux>` | BH1750 reading, about 1 per second |
| server → device | `MOTOR,<on_ms>,<off_ms>,<count>` | vibration pattern; the old `MOTOR,<ms>` still works |
| server → device | `FLASH,AUTO` | lets the BH1750 control the flashlight |

## 5. Alert bot: HTTP 8787 (CURRENT, `alerts/alert_bot.py`)

`POST /event`, header `X-Device-Key: <device_key>`, JSON body (max 4 KB):

```json
{ "type": "heartbeat" | "location" | "sos", "lat": 14.597, "lon": 121.0338, "battery": 80 }
```

- `lat` and `lon`: send both or neither. `battery`: optional, 0–100.
- `heartbeat`: send every 5–10 s **only while the ESP32 telemetry connection is up**. No events for 90 s means "offline".
- Responses: `200 {"ok": true, "caregivers": n}`, `400` bad body, `401` bad key.
- `GET /health` returns `{ "ok": true }`. With a signed-in guardian (section 6.5) it returns the bot state, including the last position.

Server mapping (PROPOSED): `GPS,...` becomes `location`; `SOS` becomes `sos`; a timer every 10 s while connected sends `heartbeat` with the last fix and battery. `alerts/band_bridge.py` already does the `heartbeat` (every 5 s while `LIDAR` lines arrive) and the `hazard` from `LOCAL,OBSTACLE` (or, on firmware without it, from two valid close `LIDAR` readings), straight from the band's telemetry, with no position (CURRENT in the bridge; the developer confirmed on 2026-11-26 that the web app works with the real band).

## 6. Guardian app: fix and event contract (PROPOSED, v1)

Implemented so far: the alert bot accepts `hazard`, `source` and `accuracy_m` (section 6.1) and holds repeated hazards for 60 s (`hazard_repeat_sec`); `alerts/fake_device.py` and `mobile/src/mock.ts` send or draw the fix with `source: "mock"`. The event feed and the read side (6.3 and 6.5) are built into the bot. A cloud backend and push are not. It is the shared shape for the Windows server, the alert bot, the future backend and the guardian app. See [[SPEC#Guardian mobile app proposal]]. It only **adds** fields to section 5, so the current bot and `alerts/fake_device.py` keep working: the bot ignores fields it doesn't know.

### 6.1 Input from the server (extends section 5)

Same `POST /event`, same `X-Device-Key`. New optional fields:

| Field | Type | Rule |
|---|---|---|
| `type` | string | existing `heartbeat`, `location`, `sos`, plus `hazard` |
| `hazard` | string | only with `type: "hazard"`. `obstacle_close` (from the LiDAR: `LOCAL,OBSTACLE`, or two close readings) or, from the optional camera AI in `alerts/band_vision.py`, `vehicle_ahead`, `stairs_ahead` or `crowd_ahead`. The AI kinds are guesses with no distance; they are a first proposal and wait for Q11. |
| `distance_cm` | integer | optional, with `hazard` |
| `accuracy_m` | number | optional GPS accuracy estimate, from the module's HDOP or `null` |
| `source` | `"gps"` or `"mock"` | default `"gps"`. The fake device and the app's mock mode send `"mock"`. With `accept_mock_events` set to false in the bot's config, the bot answers 400 to `source: "mock"`, so test data cannot reach a real session. |

`lat` and `lon` keep the section 5 rules: both or neither, within range, never exactly 0,0. If the GPS has no fix (`fix = 0` in `GPS,...`), send **no** `lat` or `lon`. Never send a zero or last-guess position as a fresh fix. Time comes from the receiver: any device clock value is ignored.

### 6.2 Fix (what the app draws)

```json
{ "v": 1, "ts": 1764072000000, "lat": 14.5976, "lon": 121.0344,
  "accuracy_m": 6.5, "battery": 80, "source": "mock" }
```

- `ts` is the receive time in milliseconds since the Unix epoch (UTC), set by the server, not the device.
- `accuracy_m` and `battery` may be `null` or missing. `battery` is 0 to 100.
- `source: "mock"` makes the app show the **Mock mode** badge. Real data never carries it.
- `source: "phone"` means the position came from the wearer's phone (section 6.7). It says nothing about whether the band is connected.
- TypeScript shape: `Fix` in `mobile/src/mock.ts`.

### 6.3 Event (what the app lists in the feed)

```json
{ "v": 1, "id": "01JD...", "ts": 1764072030000, "type": "sos", "severity": "critical",
  "lat": 14.5976, "lon": 121.0344, "battery": 80,
  "detail": {}, "ack": null }
```

| `type` | `severity` | `detail` | Source today |
|---|---|---|---|
| `sos` | `critical` | none | bot: SOS button or `type: "sos"` |
| `sos_ack` | `info` | `{ "by": "<guardian name>" }` | bot: "I'm responding" button |
| `offline` | `warning` | `{ "silent_s": 90 }` | bot watchdog, 90 s without events |
| `online` | `info` | none | bot: first event after offline |
| `low_battery` | `warning` | `{ "pct": 18 }` | bot, config `low_battery_pct` |
| `route_departure` | `warning` | `{ "meters": 320, "minutes": 2 }` | the wearer has been away from every familiar route for the set time (section 6.8) |
| `hazard` | `warning` | `{ "hazard": "obstacle_close", "distance_cm": 90 }` or `{ "hazard": "vehicle_ahead" }` (also `stairs_ahead`, `crowd_ahead`) | `LOCAL,OBSTACLE` once the server forwards it; the AI kinds from the band bridge's `--ai` option |

- `id` is assigned by the receiver, unique and sortable by time. `ts` is the receive time as in 6.2.
- `lat`, `lon` and `battery` are the latest known values, or missing. They are never invented. The app shows how old the position is.
- `ack` is `null`, or `{ "by": "...", "ts": ... }` once a guardian has acknowledged an SOS.
- Unknown `type` or `detail` keys must be ignored by the app, not crash it.

### 6.4 Behavior rules

- **Stale:** a fix older than 30 s is shown as stale: grey pin, "last known position". The mock uses 6 s so it can be seen in a demo. Offline (90 s) is a separate event raised by the backend. Tune 30 s with real GPS.
- **Repeats:** the same `hazard` kind inside 60 s is not pushed again, and it still appears once in the feed. `sos`, `offline` and `online` are never suppressed beyond the bot's existing reminder logic. Both numbers are defaults until the client answers Q11.
- **Safety:** forwarding a hazard or SOS to the backend never gates the on-device vibration or the local voice alert (Hard rule 1). If the backend is down, drop or queue, never block.
- **Privacy:** a fix is "latest position" only. Do not keep a trail until the wearer opts in and retention and deletion are agreed (NFR-4). Route learning needs that first.

### 6.5 Read side (CURRENT in the alert bot, see [[0006-bot-as-guardian-api-gateway|ADR-0006]])

A guardian signs in once with a short code, then every call carries `Authorization: Bearer <session token>`. A wrong or missing token gets 401, **except** from the computer that runs the bot, in the default mode:

**Sign-in modes** (`PATHGUIDE_AUTH_MODE`): `auto` (default) lets a request from this computer in without a token, acting as the owner (`GET /api/state` then returns `"me": { "name": "Ana", "admin": true, "owner": true, "local": true }`, with the owner's name, or "This computer" before anyone has paired); `always` never skips sign-in; `off` skips it for this computer and answers **nothing else** (403, and the bot will not start on a network address). A request counts as this computer only if **all** of these hold: the client address is the loopback; the `Host` header is `127.0.0.1`, `localhost` or `[::1]`; none of `X-Forwarded-For`, `X-Forwarded-Host`, `Forwarded`, `Via`, `X-Real-IP`, `CF-Connecting-IP`, `CF-Ray`, `CDN-Loop` or `True-Client-IP` is present; `Sec-Fetch-Site`, if sent, is `same-origin` or `none`; and `Origin`, if sent, is the same as `Host`. A tunnel connects from the computer itself, so the address alone proves nothing; the tunnel's public `Host` and its added headers are what mark it as another computer. A valid token always wins: a signed-in phone is that person even in `auto` mode. `POST /api/signout` from this computer answers 200 and changes nothing. `/event` is not affected: the device key decides it in every mode.

| Step | Call | Notes |
|---|---|---|
| 1. Get a code | A paired caregiver sends `/appcode` to the Telegram bot | The bot replies `PG-4821` (4 digits). The code works once, for 10 minutes. A new `/appcode` replaces the caregiver's old code. |
| 2. Sign in | `POST /api/pair` with `{ "code": "PG-4821" }` | Digits only matter (`pg 4821` and `4821` work too). Returns `{ "ok": true, "token": "...", "name": "Ana" }`. 401 for a wrong, used, expired or cancelled code (same answer for all). |

Guards: 5 wrong guesses while a code is waiting cancel every waiting code, so a caregiver must ask for a new one. Sessions are stored as hashes in `alerts/guardians.json` (gitignored), so phones stay signed in across a bot restart. `/unpair` in Telegram signs out that caregiver's phones. The name on an SOS acknowledgement comes from the sign-in (the caregiver's Telegram first name), not from the request. Sessions do not expire (see [[REFACTOR]] A-05).

| What the app needs | Call | Answer |
|---|---|---|
| Latest fix, battery, online/offline | `GET /api/state` | `{ "v": 1, "server_ts": ms, "fix": Fix or null, "online": bool, "battery": int or null, "source": "gps"/"mock"/null (the band's), "phone_location": { "paired": bool, "sharing": bool, "last_location_ago": s or null }, "sos_active": bool }` |
| Feed | `GET /api/events?since=<id>` | `{ "v": 1, "events": [Event, ...] }`, **oldest first**, at most 50. With no `since`, the latest 50. |
| Acknowledge SOS | `POST /api/events/<id>/ack` (no body needed) | `{ "ok": true, "event": Event }`. A second call changes nothing. 404 if `<id>` is not an SOS. |
| Sign out this phone | `POST /api/signout` | `{ "ok": true }`. Ends only the calling phone's session. |

- Use `server_ts` and `fix.ts` (both from the bot's clock) to work out how old a fix is. Never compare `fix.ts` with the phone's own clock.
- Event ids look like `0001764072030000-000012`: receive time in ms, then a counter. They sort as text and keep increasing after a bot restart.
- The log keeps the newest 200 events in memory, and is empty after a restart (no database, NFR-4).
- The bot also serves the built guardian app (`app_dir`, default `../mobile/dist`) at `/`, so the app and the API share one address.
- `GET /health` without a session returns only `{ "ok": true }`. With one it returns the full state, including the last position.
- Live updates, per-guardian accounts and push delivery are not built. The app polls every 4 s. See [[0005-guardian-app-backend|ADR-0005]].

### 6.6 Roles and admin calls (CURRENT in the alert bot)

`GET /api/state` also returns `"me": { "name": "Ana", "admin": true, "owner": true }` for the signed-in guardian.

**Roles.** The first caregiver who pairs in Telegram is the **owner** (stored in `caregivers.json` as `owner`): always an admin and cannot be removed or `/unpair` while they are the owner. **Only the owner can hand ownership to another paired caregiver** (`POST /api/admin/caregivers/<id>/owner`, or `/makeowner` in Telegram, which asks to be confirmed); the old owner stays an admin and can then `/unpair`, and the new owner is told. Any admin can make another paired caregiver an admin (`/makeadmin` in Telegram too); **only the owner can remove an admin**. An admin listed in `admin_chat_ids` in `config.json` is changed there, not in the app. `/unpair` by an admin removes their admin rights and signs out their phones. Every call below needs a signed-in admin: 401 if not signed in, 403 if not an admin.

| Call | What it does |
|---|---|
| `GET /api/admin/overview` | `{ "v": 1, "checks": [{id, state: "ok"/"warn"/"todo", label, detail}], "phones": [{id, name, admin, role, current, last_seen_ago}], "me": {owner}, "caregivers": [{id, name, role: "owner"/"admin"/"guardian", admin, via_config}], "device": {online, last_event_ago, last_real_ago, last_test_ago, battery}, "settings": {accept_mock_events} }`. Ages are seconds on the bot's clock. It never contains the bot token, pair code, device key or any session token. |
| `POST /api/admin/sessions/<id>/revoke` | Signs out one phone by its short id. 404 if it is not signed in. |
| `POST /api/admin/caregivers/<id>/admin` with `{ "admin": true or false }` | Make a paired caregiver an admin, or remove them. `<id>` is a short hash, never a Telegram id. 403 if the target is the owner, or if a non-owner tries to remove an admin; 400 for an admin set in `config.json`; 404 for an unknown id. The caregiver gets a Telegram message. |
| `POST /api/admin/settings` with `{ "accept_mock_events": true or false }` and/or `{ "offline_after_sec": 30 to 3600 }` | Accept or refuse events marked `source: "mock"`; how long without any event before caregivers are told the device is offline. Any other key, an empty body, or a value out of range is 400. Returns `{ "ok": true, "settings": {accept_mock_events, offline_after_sec} }`. Saved in `settings.json` (gitignored), which wins over `.env` and `config.json` after a restart. |
| `POST /api/admin/pair-code` with `{}` or `{ "code": "6 to 32 letters or digits" }` | **Owner only** (403 for other admins). Replaces the pair code, a new 6-digit one when none is given, and returns `{ "ok": true, "code": "...", "link": "https://t.me/<bot>?start=<code>" }` (the link when the bot knows its @name: one tap on a caregiver's phone sends `/start <code>`) once with `Cache-Control: no-store`. The public example code is refused (400). People already paired stay paired. The code is never returned by `/api/admin/overview` and never logged. |
| `POST /api/admin/wearer-code` with `{}` | **Owner only.** Makes a one-time 6-digit wearer code, valid 10 minutes, 5 wrong tries cancel it. Returns `{ "ok": true, "code": "...", "expires_in": 600 }` with `Cache-Control: no-store`. Never listed in the overview. When the bot knows its @name it also returns `link` (`https://t.me/<bot>?start=wearer-<code>`): one tap on the wearer's phone starts the guided setup with the code already filled in. |
| `POST /api/admin/wearer/revoke` with `{}` | **Owner only.** Removes the wearer's phone and clears the position it supplied. |
| `POST /api/admin/test-event` with `{ "what": "sos" \| "hazard" \| "battery" }` | The app's test buttons: the bot raises that event as the simulated wearer (`source: "mock"`, at its last position), so Telegram and the feed react. 400 if test data is off or `what` is unknown; admins only. |
| `POST /api/admin/test-message` | Sends a plain test message to every paired caregiver in Telegram. Returns `{ "sent": n, "caregivers": n }`. |

### 6.7 The wearer's phone (CURRENT in the alert bot, [[0008-wearer-phone-location-via-telegram|ADR-0008]])

The band has no GPS, so the position comes from the wearer's own phone. This is the Telegram Bot API, not the device endpoint: `/event` never accepts the wearer's location, and a position in a band heartbeat is ignored while a wearer phone is paired.

1. The owner makes a wearer code (`POST /api/admin/wearer-code`). On the wearer's phone, in a **private chat** with the bot, the wearer sends `/wearer <code>`. The pairing is saved (chat id and first name only, never a location) and survives restarts. Wrong codes, group chats and forwarded messages never pair. The wearer is **not** a caregiver or an admin.
2. The wearer chooses Attach > Location > **Share My Live Location**. Telegram sends the bot a `message` with `location.live_period`, then an `edited_message` for each update. The bot asks for `allowed_updates: ["message", "edited_message", "callback_query"]`.
3. An update becomes the position only if all of this holds: it is from the paired wearer's private chat (sender and chat the same, not a bot, not forwarded); it was sent after the pairing; it carries `live_period` and the share has not run out; the coordinates are finite and in range and not 0,0; the accuracy, if present, is 0 to 1500 m; and it is newer than the last accepted update (older edits, replays and older messages are ignored). A one-time pin gets a reply asking for Live Location.
   The first accepted update of each new share gets one reply to the wearer ("Live location received..."), so they know it worked; later updates are silent.
4. The fix is `{ lat, lon, ts, accuracy_m, source: "phone" }` with `ts` the time Telegram stamped the update, so a delayed update is shown as old, not fresh. The app treats a phone position as old after 120 s.
5. **The phone never touches the band's status.** `online`, the offline alert, the battery and the hazard alerts all come from the band's own events. A moving phone with a silent band is shown as "Band not connected" with the pin still moving.
6. `/stoplocation` (from the wearer) stops accepting that share; the last position and its age stay. `/unwearer` or the Admin button removes the pairing and clears the position. A simulated (`mock`) position is never carried over, and a phone position survives the band's source changing.
7. `/sos` from the wearer's phone raises the same SOS as the band would (caregivers, reminders, acknowledgement, feed event with the phone's position). It does not count as a band event. With no caregiver paired the wearer is told it could not be sent. Only the paired wearer's private chat can do this.
8. **Unverified on real devices:** that Android and iPhone keep sending updates with the screen locked, how often Telegram sends them while the wearer stands still, and how the share ends when its time runs out. Tests use a fake Telegram.

### 6.8 Familiar routes (CURRENT in the alert bot, [[0009-familiar-routes|ADR-0009]])

Pattern-based route recognition, **opt-in by the wearer**. The owner's switch (Admin > Device > Familiar routes) starts **on** (`PATHGUIDE_ROUTE_LEARNING=false` starts it off), but it records nothing until the wearer says yes (a button in the setup guide, or `/learnroutes`; `/forgetroutes` or removing the wearer's phone deletes everything and withdraws the yes).

- **What is kept** (`alerts/routes.json`, gitignored, in the data folder): each walk as the set of ~28 m grid squares it crossed and its **day**. No coordinates with decimals, no times of day. Stops of 5 minutes or more are kept as a square and a day. Walks and stops older than 30 days are deleted. Only positions from the wearer's phone (or a GPS band) are recorded; simulated (`mock`) positions are checked against the routes but never recorded.
- **Walks:** no position for 10 minutes ends a walk; a walk shorter than 5 squares (a phone on a desk) is not kept.
- **Familiar:** a square, or a square next to it, crossed by at least `familiar_walks` (default 3) different walks.
- **Departure:** outside every familiar square for `depart_min` minutes (default 2, 0 means at once) and at least `depart_m` metres (default 150) from the nearest one. It raises one `route_departure` event and a Telegram message to caregivers, and is re-armed once the wearer has been back on a familiar route for a minute. Nothing is raised until there are `familiar_walks` walks.
- **Frequent places:** squares where the wearer stopped on at least 2 different days. A guardian can name them.

| Call | Who | Effect |
|---|---|---|
| `GET /api/routes` | any signed-in guardian | `{ "v": 1, "enabled": bool, "cells": [[lat, lon], ...], "places": [{id, lat, lon, days, label}], "cell_m": 28 }`. Square centres and places, never a trail. Empty while off or before enough walks |
| `POST /api/routes/places/<id>/label` with `{ "label": "Home" }` | any signed-in guardian | Names a frequent place (40 characters, control characters removed); an empty text clears it. 404 for an unknown place |
| `POST /api/admin/routes/settings` with any of `{ "enabled": bool, "familiar_walks": 2 to 20, "depart_m": 50 to 5000, "depart_min": 0 to 60 }` | **owner only** | Changes them; anything else, or a value out of range, is 400 |
| `POST /api/admin/routes/sample` | **owner only** | Adds four demo walks along `tools/mock-route/route.json` (and stops at its start on three days). 400 while the switch is off |
| `POST /api/admin/routes/delete` | **owner only** | Deletes every walk, stop and name, and withdraws the wearer's yes |

`GET /api/admin/overview` carries `routes` (the switch, whether the wearer said yes, whether it is recording, the walk count, the thresholds). Tested against a fake Telegram and with synthetic walks, **not with real walks**.

### 6.9 The wearer's guided setup (CURRENT in the alert bot)

For a wearer who cannot see the screen. `/initialize` (or a link `https://t.me/<bot>?start=wearer-<code>` from Admin) starts a chat guide of short plain messages. Every step has numbered buttons, one per row ("1. ...", "2. ..."), so a screen reader reads and presses them; the only typing is the 6 digits, and a link removes even that.

1. **Welcome:** press 1 for voice guidance (a voice message with each step) or 2 for text only. The welcome is always spoken. The choice is saved with the wearer's pairing.
2. **Pairing:** send just the 6 digits (a wrong guess is an ordinary message; a bare `/wearer` or `/initialize` never uses up one of the code's five tries). With a link the phone is paired at once and the guide goes on to step 3.
3. **Location:** how to choose Share My Live Location. When the first live update arrives the guide notices by itself ("Your location is being shared") and moves on. Buttons: I started sharing, read again, I need help.
4. **Usual routes** (only if the owner turned route learning on and the wearer has not decided): press 1 for yes, 2 for no.
5. **SOS:** a persistent keyboard with three big buttons is installed at the bottom of the chat: "SOS - ask for help", "Repeat setup guide", "Stop sharing location". The SOS button asks to be confirmed (1 send, 2 cancel), so a slip does not alarm everyone; typed `/sos` stays immediate. Only the paired wearer's chat can press these.
6. **Done:** a spoken summary. "Repeat setup guide" starts again.

Voice clips are `alerts/voice/<step>.ogg` (Opus), sent with `sendVoice`; a `.mp3` or `.m4a` is sent with `sendAudio`. `python tools/make_voice_prompts.py` makes them from the words in `texts.py` with the Windows voice and ffmpeg, and a test fails if a clip no longer matches its words. A person can record the same file names instead (for example in Filipino). A missing clip never stops the guide: the text always carries the same words. State (which step a chat is on) is in memory: after a restart, send `/initialize` again. **Not tried with VoiceOver or TalkBack.**

## 7. Phone noise to PC relay: HTTP 8790 (prototype)

Existing relay contract, now consumed by the Android source ([[0011-native-wearer-listening-app]], [[0012-expo-and-native-listening-engine]]):

- `POST /noise`, `Content-Type: application/json`, body `{"kind":"crowd"}` or `{"kind":"spike"}`. No audio payload and no authentication in this local prototype. Other kinds are rejected.
- `GET /health` returns `{"band":true,"audio":true}` with independent flags. Connection health does not prove physical outputs.
- Suppression returns HTTP 200 with `sent:false` and `reason` (`obstacle`, `cooldown`, or `band not connected`); cooldown can include `wait_sec`. HTTP 200 is not delivery success.
- Dispatch returns `sent:true`, `kind`, `motor_ms`, `voice_ms` and `voice`. Null motor timing or false `voice` means incomplete output. These timings cover relay sends only, not actuation or playback.
- The native sender accepts private IPv4 addresses only, uses no proxy/redirect/retry/backlog, and treats a missing response as delivery unknown. Android cleartext HTTP and an iOS local-network exception are configured; iOS listening is unimplemented.

No firmware or existing bot protocol changes. The relay's initial obstacle check does not fix mid-alert motor arbitration or queued audio (R-15, R-08).
