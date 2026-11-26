---
title: "Native listening app: build and bench checks"
type: guide
tags: [pathguide, mobile, noise, testing]
created: 2026-11-26
updated: 2026-11-26
related:
  - "[[0011-native-wearer-listening-app]]"
  - "[[0012-expo-and-native-listening-engine]]"
  - "[[RUN-AND-TEST]]"
  - "[[TESTING]]"
  - "[[REFACTOR]]"
---

# Native listening app: build and bench checks

The prototype in `native/` uses Expo SDK 58, TypeScript and NativeWind (aligned to the Guardian web theme in [[GUARDIAN-DESIGN]]). `App.tsx` provides a two-tab shell (**Wearer** noise listener + **Guardian** WebView in `src/GuardianTab.tsx` loading the local PC Guardian web app on port `8787` without refactoring `mobile/`). `modules/noise-listener/android/` contains the Kotlin capture, detection and network service for Android development builds. For live foreground testing on **iPhone (Expo Go)** or Android Expo Go, `src/expo-listener.ts` and `src/detector.ts` provide an automatic `expo-audio` fallback; locked-screen iOS operation remains unverified and requires a custom native iOS build. The existing Python relay is unchanged.

## Build on Windows

Use Node 24, JDK 21 and Android Studio with the Android SDK required by Expo SDK 58. Install the SDK and accept its licenses in Android Studio. **Windows path note:** if your Windows username contains a space (such as `C:\Users\First Last`), keep the Android SDK (`ANDROID_HOME`) and project checkout on space-free paths (or map a temporary drive with `subst`); otherwise NDK 27 CMake/Ninja shortens `clang++.exe` to `CLANG_~1` and breaks C++ linking in `react-native-worklets`. A portable JDK and Kotlin compiler under `native/.tools/` were used for engine tests on the developer PC; these downloads are ignored and are not part of a fresh checkout. The full Android SDK is separate.

From the repository root, the single-command helper sets up the web app, native app (packages, relay English voice clips and Android prebuild), and Windows C# desktop server (`Pathguide.exe`), and starts everything together (on Windows, `start --native` delegates port `8790` to `Pathguide.exe` so clicking **Connect ESP32** once shares the single band connection with zero port conflict):

```powershell
python tools/pathguide.py setup
python tools/pathguide.py setup --android
python tools/pathguide.py start --native
```

To run the native app's individual build and check commands directly in PowerShell 5.1:

```powershell
Set-Location native
npm.cmd ci
npm.cmd run typecheck
npm.cmd test
npm.cmd run export:android
npx.cmd expo prebuild --platform android --no-install
npm.cmd run android
```

`npm.cmd run android` needs an Android emulator or a USB-connected Android phone with USB debugging enabled and authorized. It builds and installs the development app. Expo Go cannot run the custom Kotlin background service. The generated `native/android/` is ignored and comes from Expo; the removed Capacitor project is not used. Later UI edits use `npm.cmd start` (Expo Go) or `npm.cmd run start:dev` (Android dev build) from `native/`. Rebuild with `npm.cmd run android` after changing Kotlin. After changing permissions, dependencies or config plugins, first run `npx.cmd expo prebuild --platform android --no-install` again, then rebuild. No cloud build or Expo account is required for a local Android USB build; for **Expo Go** on iPhone or Android, if Expo Go on the phone is signed into an Expo account, sign into the matching account on the PC with `python tools/pathguide.py setup --expo-login` (or `--expo-register` to create an account), or sign out in Expo Go.

Screen preview only: `npm.cmd run web` from `native/`. Start is disabled in the browser because it has no implemented listening engine; Expo Go on iPhone or Android uses the foreground `expo-audio` fallback. A web or Android JavaScript export is not an APK and does not prove Android service compilation.

## Run a local bench session

Do this with the band on a bench, not during a wearer walk. R-15 motor priority, R-16 pattern validation and R-08 audio interruption are still open in [[REFACTOR]]. The relay checks for a recent obstacle before starting a noise alert, but cannot guarantee priority for an obstacle that starts during the alert.

1. For a **unified run with the Windows C# desktop server** (`Pathguide.exe` as single ESP32 band owner on port `8790` + SmolVLM AI + Guardian alerts), run `python tools/pathguide.py start --native` and click **Connect ESP32** in `Pathguide.exe`. For a **relay-only bench run without the Windows desktop app**, close `Pathguide.exe` and the read-only band bridge (the band serves one client per port), then run `python tools/pathguide.py relay` (or `python tools/pathguide.py relay --ip <band-ip>`, replacing `<band-ip>` without the brackets, for example `python tools/pathguide.py relay --ip 192.168.43.20`).
2. Put the phone, PC and band on the same local network. Run `ipconfig` on the PC and find its active Wi-Fi IPv4 address. In the app's **PC relay address**, type the PC address and port, for example `192.168.43.10:8790`. Do not use the band address, `localhost` or a public tunnel. The app accepts only private IPv4 addresses. Permit the PC's relay port through the private-network firewall if needed; hotspot client isolation can also prevent a connection.
3. Press **Start listening**, allow microphone access, and allow notifications for an accessible Stop control. Start in a quiet place and wait 3 seconds. The app shows microphone state separately from relay, band and speaker connection state. The address is saved on the phone; it is editable while stopped.
4. Generate a controlled loud sound at a comfortable level, or move from a quiet baseline into sustained sound. Check the app's event result and the relay terminal. Do not assume a loud room is a crowd. For relay-only testing, `python alerts/fake_phone.py crowd` or `python alerts/fake_phone.py spike` from the PC sends an event without using the phone microphone.
5. Lock the phone for at least 10 minutes and repeat the controlled sounds after 1, 5 and 10 minutes. Record the physical vibration and voice, phone model, Android version, battery mode and app build. This check has **not** been performed. An emulator, synthetic samples or a successful recorder alone cannot pass it.
6. Press **Stop listening** in the notification or app. Confirm the microphone indicator disappears and new sounds produce no relay requests. On Android 13+, if notification permission was denied, the foreground service may appear only in Android's active-app/task-manager controls; reopen the app to stop it.

## Detector defaults to tune

| Rule | Prototype default |
|---|---|
| Capture | Phone microphone, mono 16 kHz, 16-bit PCM, 100 ms RMS windows; no audio file |
| Initial baseline | Mean relative level over 3 seconds in a quiet place; no alert during calibration |
| Baseline adaptation | 15-second exponential average outside elevated crowd candidates; held during candidates |
| Sustained crowd-like noise | At least 8 dB above baseline **and** at least -38 dBFS for 3 continuous seconds |
| Sudden spike | At least 18 dB above baseline **and** at least -20 dBFS; another spike needs a 3 dB release |
| Cooldowns | Crowd 30 seconds; spike 5 seconds |
| Speaker feedback hold | Ignore decisions for 2.2 seconds after a trigger; heuristic only |
| Capture interruption | Gaps over 500 ms reset calibration; watchdog stops a service with no frames for over 3 seconds |
| Transport | 400 ms connect and 500 ms read timeouts, no redirect/proxy/retry/backlog; events older than 250 ms before send are discarded |

These are relative digital microphone levels, **not dB SPL**, and are unvalidated on real phones. Phone automatic gain, pocket placement, traffic, music and the band's own speaker can affect results. A loud startup baseline can hide later sustained noise. Stop and restart in a quiet place to recalibrate. Camera AI does not feed this detector yet.

## Checks and honest timing

From `native/`, `npm.cmd test` runs the endpoint/status and configuration checks. `npm.cmd run test:engine` compiles the production Kotlin detector, address validator and HTTP transport and runs synthetic audio and real local HTTP checks; it needs JDK 21, Kotlin CLI 2.1.20+ (`kotlinc.bat` on PATH or under `.tools/kotlin/kotlinc/bin/`), and a private IPv4 network adapter on the PC. It does not use a phone, microphone, band or real Telegram.

The screen's event duration is **phone decision to relay HTTP response**, using the phone's monotonic clock. A relay report that it sent bytes is not confirmation of motor movement or speaker playback. The hard one-second goal is from the detector decision to each physical output; the 3-second crowd decision window is separate. Measure both outputs with the method in [[TESTING]], record every trial and report median, p95 and maximum, including missed alerts. There is currently **no measured phone-to-band latency**.

Remaining physical checks: screen locked; TalkBack start/stop/status; microphone denied/revoked or occupied by a call/another app; notification denied; Stop while sending; OS kills the app; Wi-Fi lost/restored without replaying old events; PC absent; band disconnected; audio disconnected; obstacle and noise overlap; loudspeaker feedback; battery drain. Do not resume automatically after a process kill: reopen and Start.
