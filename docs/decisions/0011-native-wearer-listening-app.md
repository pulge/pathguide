---
title: "ADR-0011: A native wearer listening app and a PC relay for phone-noise alerts on the band"
type: decision
aliases: [ADR-0011]
status: proposed
deciders: [project developer]
tags: [pathguide, adr, mobile, alerts, firmware]
created: 2026-11-26
updated: 2026-11-26
related:
  - "[[0008-wearer-phone-location-via-telegram]]"
  - "[[0010-band-bridge-and-camera-ai]]"
  - "[[SPEC]]"
  - "[[REFACTOR]]"
  - "[[PROTOCOL]]"
---

# ADR-0011: A native wearer listening app and a PC relay for phone-noise alerts on the band

## Context

The client wants noise detected through the wearer's phone microphone (no added hardware), with the band vibrating and speaking a voice alert at the same time ([[SPEC]] P2-6). The developer's answers on 2026-11-26: it must work with the phone locked; Android and iPhone if possible (the developer has an iPhone); the delay should be as small as possible with a hard limit of 1 second; privacy and security are for later, this is a prototype; the voice alert is in English for now (the client's choice between Filipino and English, Q7, is still open).

Findings that shape the choice: a web page cannot keep the microphone running with the screen locked, and a phone on a plain `http://` address is blocked from the microphone ([[SPEC]] feasibility findings). Telegram Live Location already keeps location updating when locked (confirmed on a real phone, [[0008-wearer-phone-location-via-telegram]]). The band accepts one telemetry client (TCP 10001, `MOTOR`) and one audio client (TCP 10000, 12 kHz mono PCM), the Windows app holds both today and has no source, and the band bridge only reads ([[0010-band-bridge-and-camera-ai]]).

## Decision (proposed)

1. Build a small **native wearer app** (one TypeScript code base for Android and iPhone) that only listens: it keeps the microphone running with the screen locked (an Android foreground service of the microphone type; an iPhone background audio session), measures loudness, and sends a `noise` event to the PC. It has two triggers, both measured against the wearer's own recent baseline and both with a cooldown: a **crowded place** (loud ambient sound sustained for several seconds, the client's wording) and a **sudden loud sound** (a spike). Each fires the vibration and the English voice alert together. The camera AI's `crowd_ahead` can feed the crowd trigger as a second signal. Sound recognition (horn, siren) is a later upgrade if the client wants it.
2. The phone and the PC are on the same hotspot as the band, so the event goes **straight to the PC over the local network**, not through the hosted bot, to keep the delay small.
3. Add a **PC relay** that owns the band's telemetry and audio connections, takes `noise` events from the phone, and sends `MOTOR` and a short pre-made English PCM clip together (12 kHz mono, made once from fixed words so no speech engine runs on the path). It supersedes the read-only rule of ADR-0010 for the noise feature only. The Windows app cannot run beside it (one client per band port).
4. Keep **Telegram** for location, SOS, pairing and caregiver alerts. Do not move location or the guided chat into the new app.
5. Targets: typically well under 1 s from the sound to the vibration, hard limit 1 s. These are targets until measured with the method in [[TESTING]].
6. This is a sideloaded prototype (an Android file, an iPhone test build), not an app-store app, so it stays inside the scope rule in AGENTS.md; the [[SPEC]] note records it.

## Update 2026-11-26: merge into one native app, built apart from the web app

The developer wants the guardian web app's features and the listening app merged, with **nothing in the existing web app refactored**, the new code in **its own directory** (`native/`), **the noise goal first** if tokens or time run short, and the native app **local only for now** (no cloud). The merge is therefore a shell: the native app listens (priority 1), has a wearer screen with start and stop and the PC's address (priority 2), and shows the existing guardian web app in a web view loaded from the PC on the local network (priority 3, dropped first). `mobile/` and the bot's web code are not touched. The PC relay (`alerts/band_relay.py`, `python tools/pathguide.py relay`) is built and tested against a fake band (15 tests); the native app is not started.

## Consequences

- Locked-screen listening works only in a native app; this adds a second code base to maintain.
- **Android first, iPhone deferred (developer's decision, 2026-11-26).** An iPhone test build needs an Apple developer account and a cloud build service (the developer has no Mac); an Android file installs directly and free. The code stays shared so the iPhone can follow, but locked-screen listening on an iPhone is unproven. Neither platform has been tried, and testing needs an Android phone.
- Noise vibration must not shorten or hide the obstacle warning: the motor priority fix (R-15), a distinct pattern (R-16) and the audio priority interrupt (R-08) come first.
- Privacy and security are deferred for the prototype by the developer's instruction. NFR-4 (consent, RA 10173) still applies before any real use with the wearer.
- Noise is a rough stand-in for a crowd: traffic, music or a loud room look the same, a quiet queue does not register, and a phone in a pocket hears less. The thresholds are guesses until tuned on real walks, and the crowd trigger needs several seconds to decide, so the 1-second limit applies from the decision to the vibration and the voice.

## Alternatives not taken

- **Everything in a web app (mic, location, chat):** loses locked-screen location that already works, and cannot listen locked.
- **A web page for the mic only:** works only with the screen on and the page open.
- **Through the hosted bot:** adds internet delay and needs the PC to poll; the local network path is faster.
- **Extra microphone hardware on the band:** the client rejected added hardware.

## Update 2026-11-26: Expo and NativeWind approved; Android implementation started

The developer approved **Expo + TypeScript + NativeWind** in `native/`, superseding the initial Capacitor scaffold. The screen uses Tailwind-style classes. A local Kotlin Expo module owns microphone capture, decisions and HTTP independently of UI timers; see [[0012-expo-and-native-listening-engine|ADR-0012]]. The generated Capacitor project was removed; Expo-generated Android/iOS folders are ignored and handwritten native code stays under `native/modules/`.

The detector and wearer screen are implemented in source. The existing relay is unchanged. Android cleartext HTTP is enabled and an iOS local-network exception is configured; no cloud is configured. iPhone listening and the guardian WebView are deferred. Synthetic detector and local HTTP checks do not prove locked-screen operation; the one-second target remains unmeasured. See [[NATIVE-APP]], [[TESTING]] and the latest entry at the end of [[STATUS]]. Earlier "not started" statements above describe earlier decisions.
