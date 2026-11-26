---
title: "PathGuide native app"
type: guide
tags: [pathguide, mobile, expo]
created: 2026-11-26
updated: 2026-11-26
related:
  - "[[NATIVE-APP]]"
  - "[[0012-expo-and-native-listening-engine]]"
---

# PathGuide native app

Expo + TypeScript + NativeWind wearer screen, with an Android Kotlin foreground listening service. The UI is `App.tsx`; background capture, detection and HTTP live in `modules/noise-listener/`. No audio is saved or uploaded.

Build, PowerShell commands, local relay setup and the physical-phone checklist: [Native app guide](../docs/NATIVE-APP.md). Use an Android development build; Expo Go, browser and iOS are explicitly screen previews only. Generated `/android/` and `/ios/` are ignored. Keep custom native source under `modules/`.

The one-second physical-output goal and locked-screen reliability are unverified. Guardian WebView and iPhone listening are deferred. The relay and existing web app are separate and unchanged.
