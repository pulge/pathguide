---
title: "Architecture"
type: design
tags: [pathguide, architecture]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[SPEC]]"
  - "[[PROTOCOL]]"
  - "[[HARDWARE]]"
  - "[[AI_MODEL]]"
  - "[[TESTING]]"
  - "[[0001-keep-esp32-pc-architecture]]"
  - "[[0003-on-device-lidar-fast-path]]"
  - "[[0004-alert-bot-separate-python-process]]"
---

# Architecture

## Components

| Component | Runs on | Language | Role |
|---|---|---|---|
| Firmware | ESP32-S3-CAM (wearable) | Arduino C++ / FreeRTOS | captures frames, reads LiDAR, plays audio, drives motor and flashlight |
| Server | Windows x64 PC | C# .NET 8, WinUI 3 | Desktop window orchestrates ESP32 streams, vision and speech. The project links to services in the missing BADGEv3 folder. |
| Vision model | same PC | SmolVLM2 500M or legacy SmolVLM 500M | UI selects a local model and backend. Delivered files omit the runtime and weights. |
| Alert bot | same PC | Python 3.9+, standard library | forwards SOS, offline and location events to caregivers on Telegram |
| Simulator (planned) | developer laptop | Python | pretends to be the ESP32, so the server can be developed without hardware |

## Network

The PC and the ESP32 join the same Wi-Fi network, probably a phone hotspot called `Pathguide` (**UNKNOWN**).
The server finds the device by UDP broadcast, then opens three TCP connections *to* the device
(the ESP32 is the TCP server). Full message formats: [[PROTOCOL]].

```
 ESP32-S3 (TCP servers)                         PC
 ┌──────────────────────┐                  ┌───────────────────────────────┐
 │ UDP 8888  discovery  │◀── broadcast ────│ discovery                     │
 │ TCP 9999  camera     │──── JPEG ───────▶│ frame queue ──▶ SmolVLM ──┐   │
 │ TCP 10001 telemetry  │──── LIDAR ──────▶│ LiDAR state ──────────────┤   │
 │                      │◀─ FLASH/MOTOR ───│                  decision ◀┘   │
 │ TCP 10000 audio      │◀──── PCM ────────│ text-to-speech ◀── alert text  │
 └──────────────────────┘                  │        │ events (HTTP :8787)  │
                                           │        ▼                      │
                                           │  alert bot ──── HTTPS ────────┼──▶ Telegram
                                           └───────────────────────────────┘
```

## What the desktop app does (read from the code)

The "server" is a WinUI 3 desktop program (`server/Pathguide/`, .NET 8, Windows). It runs the model on the laptop and uses no internet. It analyzes the newest frame every few seconds (default 3 s), and speaks "Obstacle very close... Stop" when LiDAR reads 120 cm or less, with a 10 s pause between those warnings. Its window code sends no vibration or flashlight commands, and has no GPS, SOS or caregiver link. The link to caregivers is added by one outbound call to the alert bot: see [[INTEGRATION]].

## Alert paths (fastest first)

1. **On-device (R-02, FR-1; compiled, not device-tested).** LiDAR is below the threshold, so the motor vibrates right away. There's no network involved, so it keeps working when Wi-Fi drops or was never up: since [[REFACTOR]] R-03 the LiDAR task starts before Wi-Fi.
2. **Server LiDAR rule.** LiDAR plus the latest AI label give a voice alert ("obstacle ahead, 1 meter").
3. **Server AI alert.** The frame goes to SmolVLM, the answer becomes a prioritized voice alert, and vibration may be added.
4. **Caregiver alert.** SOS, offline or low battery go through the alert bot to Telegram. This needs internet.

**Band to bot without the Windows app (2026-11-24, [[0010-band-bridge-and-camera-ai|ADR-0010]]):** `alerts/band_bridge.py` reads the band's telemetry on TCP 10001 and posts a heartbeat and obstacle warnings to the bot; the optional `--ai` also reads the camera (TCP 9999) and asks the local vision server for vehicle, stairs or crowd guesses. It only reads from the band, and it cannot run beside the desktop app (the band serves one client per port). The developer confirmed on 2026-11-26 that the web app works with the real band; the camera AI is not validated on real pictures.

## Proposed guardian app data flow

**Current location source (confirmed 2026-11-24):** the prototype has no GPS. In a demo, `alerts/fake_device.py` posts synthetic coordinates from `tools/mock-route/route.json` to the Python bot, and the guardian app polls that bot. Browser-only mock mode uses the same route locally. OpenStreetMap provides background map tiles only. The C# hook patch currently forwards heartbeat and obstacle events without coordinates. A clean real run therefore has no wearer position or map pin. **Real location comes from the wearer's phone** (ADR-0008): the wearer shares Telegram Live Location with the bot, which keeps the position separate from the band's connection status. There is no hotspot-location or camera-to-coordinate path, and a caregiver's phone does not locate the wearer. See [[INTEGRATION]] for handoff limits.

The wearable would send timestamped GPS fixes to the Windows server. The server would forward valid fixes and selected hazard events to an authenticated backend. Each guardian would see their paired wearer's latest position and alert feed in the mobile app. The backend would send push notifications and reuse the existing SOS acknowledgement, offline/recovery and low-battery behavior. A slow notification must never delay the local obstacle warning.

The first screen can use synthetic fixes. Later, opted-in trip history would support pattern recognition on the backend. The ESP32 would collect and forward fixes. Next.js, Supabase, Vercel and an OpenStreetMap basemap are candidates. Verify hosting limits, costs and push delivery on the target phones before choosing providers. See [[SPEC#Guardian mobile app proposal]] and [[TESTING#Guardian app acceptance checks]].

## Latency budget (AI voice alert)

Fill in from measurements ([[TESTING]]). These stages are where time goes:

| Stage | Current (ms) | Target (ms) | Lever |
|---|---|---|---|
| Capture + JPEG encode on the ESP32 | ? | ? | smaller frame size |
| Wi-Fi transfer of the frame | ? | ? | 640×480 or smaller, lower JPEG quality, frame throttling |
| Waiting in the server queue | ? | ? | always process the newest frame, drop old ones |
| SmolVLM inference | ? | ? | smaller variant, faster runtime, shorter prompt, structured output |
| Decision + text-to-speech | ? | ? | pre-recorded clips for common alerts |
| Audio transfer + start of playback | ? | ? | stream the first chunk immediately; higher sample rate only if the clarity gain is worth it |
| **Total** | ? | ? | |

## Where things live

- Device identity: MAC address, sent in the discovery reply. The bot ties caregivers to one device for now.
- State: in memory only. No database (as stated in the research plan). The bot stores paired caregiver chat IDs in `alerts/caregivers.json`.
- Configuration: one `.env` file at the top of the repository (bot, sign-in mode, the settings that `setup` copies to the Windows app and to the firmware's `secrets.h`), server **UNKNOWN**. See [[RUN-AND-TEST]].

## Known architectural limits

- The server and the bot run on one PC. If the PC turns off, there are no AI alerts and no offline alert to caregivers. The on-device LiDAR warning (planned) still works.
- One device per server (as stated in the research plan).
- The device has to be within Wi-Fi range of the PC. Outdoor tests need the laptop nearby.

## Native noise path (2026-11-26)

`native/` uses Expo and NativeWind for the TypeScript UI. A local Kotlin Android module owns a microphone foreground service: 100 ms PCM windows feed the loudness detector; a decision sends `POST /noise` directly to `alerts/band_relay.py` on the PC. The relay owns TCP 10001 for vibration and TCP 10000 for short English voice clips. The phone sends only a kind, not audio. HTTP runs independently of the UI; failed events are not queued or retried. The UI polls service status; service health checks distinguish relay, band and audio connectivity.

This path is local only and separate from Telegram and the existing web app. The relay cannot share band connections with the Windows app or read-only bridge and does not forward their caregiver heartbeats. Actual Android capture and locked-screen operation remain unvalidated. Guardian WebView and iPhone listening are deferred. See [[0012-expo-and-native-listening-engine]] and [[NATIVE-APP]].
