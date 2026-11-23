---
title: "Protocol"
type: reference
tags: [pathguide, protocol, firmware, server, alerts]
created: 2026-11-23
updated: 2026-11-23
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
| `MOTOR,<ms>` | one vibration pulse, clamped to 50–2000 ms |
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
- `GET /health` returns the bot state as JSON.

Server mapping (PROPOSED): `GPS,...` becomes `location`; `SOS` becomes `sos`; a timer every 10 s while connected sends `heartbeat` with the last fix and battery.
