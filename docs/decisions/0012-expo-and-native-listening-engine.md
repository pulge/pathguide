---
title: "ADR-0012: Expo UI and an Android listening service"
type: decision
aliases: [ADR-0012]
status: accepted
deciders: [project developer]
tags: [pathguide, adr, mobile, noise]
created: 2026-11-26
updated: 2026-11-26
related:
  - "[[0011-native-wearer-listening-app]]"
  - "[[NATIVE-APP]]"
  - "[[TESTING]]"
---

# ADR-0012: Expo UI and an Android listening service

## Decision

The developer approved **Expo, TypeScript and NativeWind** on 2026-11-26 because they are familiar with Tailwind and CSS. The app stays in `native/`. The initial Capacitor scaffold is superseded and its generated Android project was removed. Expo-generated `/android/` and `/ios/`, dependencies and build output are ignored; handwritten native code lives under `native/modules/noise-listener/` so regeneration does not erase it.

Use Expo SDK 58 (upgraded from SDK 57 on 2026-11-26 to match iOS Expo Go 58.0.0) and NativeWind 4.2.7 (Tailwind 3). Commit `package-lock.json`. The screen uses React Native components and `className`; this is a subset of CSS, not a browser DOM. Existing `mobile/`, the bot's web code, server source, compiled reference and backup are unchanged by this work.

An Android local Expo module in **Kotlin** owns `AudioRecord`, a microphone foreground service, the detector and HTTP requests. The UI polls status only; its timers are not the listening engine. Audio stays in memory: no recording file and no PCM upload. A development build is required; Expo Go and the web preview explicitly disable listening when the module is absent. iPhone capture remains deferred and is labeled unavailable in the UI.

The service starts only from a visible activity after microphone permission, shows an ongoing notification with a Stop action, uses a partial wake lock while running, and releases resources on Stop or failure. It does not restart automatically after process death. The app asks for notification permission on Android 13+; denial does not grant or deny microphone permission. Device interruption, OEM battery restrictions and locked-screen behavior still require physical-phone tests.

Noise events use the existing local PC relay unchanged. Only literal private IPv4 addresses are accepted. The native HTTP transport uses no proxy, redirects, retries or event backlog. The Android config plugin enables cleartext traffic for the prototype. iOS has `NSAllowsLocalNetworking` and a local network usage description; this configuration is preparation, not proof of iPhone operation. No hosting, OTA service or cloud build is configured.

## Why not just a recording hook?

`expo-audio` documents background recording, but this project's requirement is continuous decisions and HTTP event delivery with the phone locked. A JavaScript polling hook alone does not establish that guarantee. Keeping the Android capture, decision and send loop in one service removes its dependence on UI execution; it does **not** establish real-device reliability until tested. Expo supports local Kotlin modules without requiring Kotlin for the UI.

## Limits

The crowd signal is a provisional loudness heuristic. The one-second decision-to-band target is unmeasured. Relay response time is not motor actuation or speaker playback. Existing firmware issues R-15, R-16 and R-08 remain open; the relay's initial obstacle check does not resolve a new obstacle arriving during its pulse sequence or queued audio. The guardian WebView is deferred to prioritize listening and the wearer screen.

## Update 2026-11-26: Android APK verified; Expo Go live-test fallback for iPhone 15; Guardian WebView tab added

Full Android Gradle compilation succeeded (`:noise-listener:compileDebugKotlin` and `:app:assembleDebug` for `arm64-v8a` via a space-free Windows path). Because the developer currently has an **iPhone 15** and no Android test device on hand, `native/` also adds an `expo-audio` + TypeScript detector fallback (`src/detector.ts`, `src/expo-listener.ts`) that activates automatically in Expo Go when the custom Android Kotlin module is absent, while Android dev builds keep using the Kotlin foreground service. `python tools/pathguide.py start --native` prints a scannable Expo Go QR code (`exp://<PC-IP>:8081`). Expo Go mode is explicitly labeled for foreground/screen-on bench testing; locked-screen iOS operation remains unverified and still requires a custom native iOS build. Priority 3 (Guardian WebView tab in `src/GuardianTab.tsx` via `react-native-webview`) is now implemented inside `native/` using the local PC Guardian web app (`http://<PC-IP>:8787/`, private IPv4 only) without modifying `mobile/` or the bot's web code; switching tabs keeps the Wearer listener active.

References: [Expo local modules](https://docs.expo.dev/modules/get-started/), [Expo background audio recording](https://docs.expo.dev/versions/latest/sdk/audio/), [NativeWind installation and SDK compatibility](https://www.nativewind.dev/docs/getting-started/installation), [Android microphone foreground services](https://developer.android.com/develop/background-work/services/fgs/service-types#microphone).
