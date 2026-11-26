---
title: "Software spec"
type: spec
status: draft
version: 0.4
owner: project developer
tags: [pathguide, spec, scope]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[STATUS]]"
  - "[[ARCHITECTURE]]"
  - "[[PROTOCOL]]"
  - "[[TESTING]]"
  - "[[AI_MODEL]]"
  - "[[0001-keep-esp32-pc-architecture]]"
---

# PathGuide software spec

Status: **draft v0.4, 2026-11-23**. The Status columns show what is built as of that date; "not tested on a device" means it compiles or passes offline tests only. Owner: the project developer (software). Client: PathGuide research team.
This is the scope agreement for the software work. Anything not listed under "In scope" is out of scope
until this file is changed and both sides agree. Commercial terms (price, payment) are kept separately.

Markers: **UNKNOWN** = waiting for an answer from the team. **TBD** = to be decided.

## 1. Background

PathGuide's panel recommended:
1. Connect the device to a phone so the user's companions are alerted if something happens.
2. Add devices or assistance to make the system more complete.
3. Test with the real target users (blind people).

The team's own priority is **faster response time**, done through software.

## 2. Users

| User | Needs |
|---|---|
| Blind / visually impaired wearer | fast, short, unambiguous warnings; no screen; works when the network is bad |
| Caregiver / companion | knows immediately if the user needs help, and where they are |
| Research team | measurable results for the paper (accuracy, response time); can explain the system to the panel |

## 3. Phases

### Phase 1: Wednesday sprint (due 2026-11-25)

| ID | Item | Depends on | Status (2026-11-23) |
|---|---|---|---|
| P1-1 | Telegram alert prototype with simulated wearable events | a Telegram bot and a phone | Built. Real phone confirmed: pairing, SOS acknowledgement, offline, recovery. Not yet seen on a phone: low battery, hazard, `/appcode`. |
| P1-2 | Firmware speed fixes: smaller frames, on-device LiDAR vibration, Wi-Fi reconnect, faster command handling | team flashes and tests by Tuesday night | R-01 to R-04 and R-06 compiled, **not tested on a device**. Nothing measured yet. |
| P1-3 | Shorter, prioritized AI alert wording; "crowded" detection through the prompt | complete server build and model runtime | Not started. Blocked on the missing server files. |
| P1-4 | BH1750 automatic flashlight | team has the sensor wired | Not started. Blocked on the sensor. |

### Phase 2: after the sprint

| ID | Item | Status (2026-11-23) |
|---|---|---|
| P2-1 | GPS module and SOS button firmware, connected to the alert bot through the server | Not built. The bot already accepts position and SOS events. The firmware, the server hook and the GPS module (Q5) are missing. |
| P2-2 | Vibration patterns (obstacle, crowded, SOS sent) | Not built (REFACTOR R-09). |
| P2-3 | Server speed work: model size and runtime choice, pre-recorded audio clips, frame throttling (see [[AI_MODEL]]) | Not started. Blocked on the model runtime. |
| P2-4 | Reliability polish: reconnects, timeouts, logging, a clean shutdown | Partly: R-03 Wi-Fi reconnect compiled, not tested on a device. |
| P2-5 | Requested standalone guardian app. Proposed base delivery is an installable web app with a map, alert feed and push. Revised scope, platform and quote await approval. | Partly: mock-mode and live-mode app (map, alert feed, SOS acknowledgement, short-code sign-in) built and tested offline. Not built: push, real GPS, route learning. See [[0006-bot-as-guardian-api-gateway\|ADR-0006]]. |
| P2-6 | Detect noise/loud sound through the wearer's phone microphone and trigger the existing bodyband vibration motor and, at the same time, a voice alert through the bodyband's speaker; no added hardware (client requirement, 2026-11-26) | Planning only, local first. See the agreed considerations below. No implementation started; preserve current logic and tests. |
| P2-7 | Handover: recorded walkthrough + this documentation, so the team can explain the system | Partly: written docs only. No recorded walkthrough. |

### Phone noise detection and bodyband vibration: planning considerations

Recorded from the user's requirements on 2026-11-26. **Documentation and planning only; this does not authorize implementation or refactoring.**

- **No additional hardware.** Use only the wearer's existing phone microphone for noise/loudness detection.
- **Integrate with the app.** Detected noise/loudness must trigger vibration on the existing bodyband and, at the same time, a voice alert through the bodyband's speaker (the band already has a speaker, so no added hardware). The alert wording and language are still open (Q7).
- **Local first.** Plan the first version around the phone, local PC and bodyband on the same local network, with the PC forwarding the vibration request.
- **Preserve existing logic.** Retain current application behavior and especially the server's business logic. Treat the proposed noise feature as a separate addition; do not silently change existing rules during recovery or refactoring. Follow [[AGENTS#Server recovery and refactor constraint (user instruction, 2026-11-26)]].
- **Preserve existing tests.** Retain the current tests and their assertions; do not delete, skip or weaken them to accommodate future changes. Existing checks must continue to pass when implementation is separately authorized.
- **Preserve the original files.** Keep the verified pre-refactor snapshot and original compiled app unchanged and available for recovery. See [[REFACTOR#Server snapshot and recovery]].
- **Feasibility findings (2026-11-26).** Microphone: a phone that opens the guardian app over plain `http://<PC address>:8787` is not on a secure page, so the browser blocks the microphone; the web route needs HTTPS (the hosted copy has it but is not local, and a certificate on the local network is extra work), and listening with the screen locked needs a native app. Band path: the band accepts one telemetry client and only the Windows app (no source) sends commands, while the band bridge only reads ([[0010-band-bridge-and-camera-ai|ADR-0010]]); so it needs a relay or a new decision that lets the bridge send `MOTOR`, and then the Windows app cannot run beside it. Voice: the band plays 16-bit mono 12 kHz audio sent to it on TCP 10000, one client at a time, and clips play one after another with no interrupt ([[PROTOCOL]] section 3, R-08), so a noise clip waits behind any clip already playing and must never delay an obstacle voice alert; the clip needs a short pre-made recording in that format, and the sender needs the audio connection as well as the telemetry one. Vibration and voice go out over two separate connections (10001 and 10000), so "at the same time" means both sent together, not synchronized on the band. Firmware: the motor takes only a duration, so a wearer cannot tell noise from an obstacle warning; distinct patterns and the R-15 priority fix are firmware changes the team must flash ([[REFACTOR]] R-15, R-16).
- **Developer answers (2026-11-26).** Must work with the phone locked; Android and iPhone if possible, with Android first and the iPhone deferred (the developer has an iPhone, but a test build needs an Apple developer account and a cloud build; decided 2026-11-26); the delay as small as possible with a hard limit of 1 second; privacy and security are for later, because this is a prototype (NFR-4 still applies before real use); the voice alert is in English for now (Q7, Filipino or English, stays open for the client). Direction, proposed in [[0011-native-wearer-listening-app|ADR-0011]]: a small native wearer app that only listens, a PC relay that sends `MOTOR` and the voice clip to the band, and Telegram kept for location and alerts. A sideloaded prototype, not an app-store app. The client's wording, relayed by the developer: the vibration should trigger in a crowded place. What counts as crowded is not yet defined. Two triggers, and both fire the vibration and the English voice alert together: (1) a crowded place, detected as loud ambient sound that stays above the wearer's own recent baseline for several seconds, with a slower repeated vibration pattern and a cooldown so it does not repeat; (2) a sudden loud sound, a spike above that baseline, with a short pattern. The camera AI's `crowd_ahead` (`alerts/band_vision.py`, off by default, not validated) can feed trigger 1 as a second signal. The 1-second limit runs from the decision to the vibration and the voice, not over the seconds trigger 1 needs to decide the place is crowded. Noise is a rough stand-in for a crowd: traffic, music or a loud room look the same, a quiet queue does not register, and a phone in a pocket hears less, so the thresholds must be tuned on real walks.
- **One native app, built apart (developer decision, 2026-11-26).** The listening app and the guardian web app's features are merged in one native app in a new `native/` directory, with nothing in the existing web app refactored: the noise listening comes first, a wearer screen second, and the guardian web app shown inside it (loaded from the PC) last, dropped first if tokens or time run short. Local network only for now, no cloud. The PC relay is built ([[0011-native-wearer-listening-app]]).
- **Keep interface choices open.** Moving to an in-app chatbot or using Telegram was discussed, but no chatbot rewrite or Telegram-call approach has been selected. Phone support and implementation details remain undecided.

### C# server real-time response logs: planning considerations

Client request recorded on 2026-11-26. **Planning only; no logging refactor or implementation is authorized by this note.**

- Refactor the C# server's real-time log display to show response times for objects, people and hazards observed through the bodyband's sensors/camera.
- Keep a log of the current server session from startup, showing when each event occurred and the elapsed time since server startup.
- For each detection and resulting alert, show the measured response duration separately from server uptime, with the detection category and resulting response (such as voice or vibration).
- State the start and end points of each measurement using [[TESTING#2. Measuring response time]]. Distinguish band capture/local detection, server receipt, AI classification and alert delivery; people/hazard classification may occur on the server. A server send timestamp does not prove that the band has played audio or vibrated. If the required device timing is unavailable, label the measurement as server-only or unavailable rather than claiming an end-to-end response time.
- Feasibility (2026-11-26): this waits for the missing C# to be recovered and built ([[REFACTOR]] S-01, S-02). Decompiling the delivered `Pathguide.dll` is plausible, because all 8 service names are in it, but it needs the client's permission and the result will not be identical to their original source. Server-side timing and band-side timing stay separate.
- Preserve the existing server business logic, alert behavior, current tests and their assertions, and the verified pre-refactor snapshot. Logging must not alter detection rules or delay safety alerts. Exact display and instrumentation remain to be planned.

### Guardian mobile app proposal

The client expects a standalone phone app for the guardian. For Wednesday, November 25, propose the working Telegram alert demonstration and the firmware bench check. Telegram can remain a backup channel when the app ships. Confirm the panel’s expectation before promising a mobile delivery date.

| Delivery | What the guardian can do | Dependencies and open decisions | Status (2026-11-23) |
|---|---|---|---|
| First mobile milestone | Open PathGuide on a phone, pan and zoom the map, and see the simulated wearer move along a sample route. Show **Mock mode**, the time of the last update, and a stale pin when updates stop. | Recommended format is an installable web app (PWA). Confirm target phones and whether the team requires a separately packaged Android APK. | Done. Confirmed on an iPhone. |
| Base app | See the wearer's latest position (from the wearer's phone through Telegram Live Location; the band has no GPS), read an alert feed, receive push notifications and acknowledge SOS. Include offline, recovery, low battery and agreed major hazards. Suppress duplicate notifications for the same continuing hazard. | Paired guardian access, real GPS, server event forwarding, notification permission and agreed hazard examples. | Partly. Built and tested offline: position, alert feed, SOS acknowledgement, offline, recovery, low battery, obstacle hazard, repeat suppression, short-code sign-in. Not built: push, real GPS, forwarding from the real server. Live screens not yet seen on a phone. |
| Familiar routes add-on | A guardian can save and name a route. With consent, the backend records walks, identifies usual paths and frequent places from repeated observations, and alerts on sustained departures. A guardian can confirm a suggested route or label a place. | Agree how many trips count as familiar and what distance and duration count as a departure. Unfamiliar-area and unusually-long-stop alerts are candidates to define and price separately if requested. | Built for the prototype, opt-in by the wearer: the owner's switch starts on, nothing is recorded until the wearer says yes, only grid squares and days are kept for 30 days, and either can delete it. The thresholds (3 walks, 150 m, 2 min) are defaults the client still has to confirm (Q11). Not tried on real walks. |

Describe learning in the research paper as **pattern-based route recognition**. Replay labeled sample walks for a demo and use separate walks to evaluate departures. GPS quality varies indoors and around buildings. The guardian map is for trip awareness. The wearable’s LiDAR provides the local obstacle warning.

NFR-4 governs the current prototype, and sharing the wearer's phone location needs the wearer's (or parent's) agreement: they start the share themselves and can stop it or remove the pairing at any time. Before retaining any real trail, agree with the wearer on opt-in recording, who may see it, retention time and deletion. Synthetic tracks suffice for the first screen.

## 4. Out of scope

- Moving to a Raspberry Pi (a hardware and architecture change; see [[0001-keep-esp32-pc-architecture|ADR-0001]]).
- Fall detection (needs a motion sensor that isn't in the parts list).
- A native Play Store or App Store app.
- Changing hardware: choosing, buying, wiring or soldering parts.
- Running user tests with blind participants, consent forms, the statistics, and writing the paper.

## 5. Functional requirements

| ID | Requirement | Phase | Status (2026-11-23) |
|---|---|---|---|
| FR-1 | When LiDAR reads an obstacle closer than a set threshold (default 1.5 m, TBD), the device vibrates **without waiting for the server**. | 1 | Firmware R-02 compiled, not tested on a device. |
| FR-2 | The server speaks at most one alert at a time, the most urgent one first. A new urgent alert can interrupt a less urgent one. | 1–2 | Not verified. It is in the team's server, which cannot be built yet; the protocol notes there is no interrupt (R-08). |
| FR-3 | Voice alerts are short (target ≤ 6 words), e.g. "Person ahead, 2 meters". Language: **UNKNOWN** (Filipino or English). | 1 | Not done (P1-3). |
| FR-4 | When many people are in view, the device vibrates and says a "crowded" alert. | 1–2 | Not done (P1-3). |
| FR-5 | In low light, the flashlight turns on automatically; it turns off when it's bright again (with hysteresis so it doesn't flicker). | 1 | Not done (P1-4). |
| FR-6 | The traffic light state (red, yellow, green) is announced when one is in view. (Existing feature; keep it working.) | – | Exists in the team's server code. Cannot be run here. |
| FR-7 | When the SOS button is pressed, every paired caregiver gets an alert with the last known location within 5 s, repeated until someone acknowledges it. | 1 (bot), 2 (button) | Bot done and confirmed on a real phone (simulated device). The SOS button firmware is not built. |
| FR-8 | If the device stops sending for 90 s, caregivers get an "offline" alert with the last known location. | 1 | Done and confirmed on a real phone (simulated device). |
| FR-9 | Caregivers can see the user's live location on demand. | 1 (bot), 2 (GPS) | Bot `/where` and `/track` and the app map work with simulated positions. No real GPS. |
| FR-10 | If Wi-Fi drops, the device keeps the on-device obstacle warning working and reconnects automatically. | 1 | Firmware R-03 compiled, not tested on a device. |

## 6. Non-functional requirements

| ID | Requirement | Status (2026-11-23) |
|---|---|---|
| NFR-1 | **Response time:** first warning for a close obstacle < 300 ms (on-device path). AI voice alert: measure the baseline first, then target a clear improvement. Exact target TBD after the baseline. | Not measured. |
| NFR-2 | **Measurable:** every response-time claim has before/after numbers taken with the method in [[TESTING]]. | No before/after numbers recorded yet in [[TESTING]]. |
| NFR-3 | **Runs offline:** obstacle detection and voice alerts don't need internet. Only caregiver alerts need internet. | Unchanged. The app and the bot need internet only for caregivers. |
| NFR-4 | **Privacy:** only paired caregivers get locations; locations aren't stored on disk; user consent is needed (RA 10173). | Partly. Positions and the app feed stay in memory, and phones and other computers need a code from a paired caregiver (the computer that runs the bot skips sign-in by default, but anything arriving through a tunnel or proxy does not). A draft privacy notice shows once in the app (wording needs the team adviser's approval). Route learning is the one feature that keeps where the wearer walks: it needs the owner's switch and the wearer's own yes, keeps only grid squares and days for 30 days, and can be deleted at any time. |
| NFR-5 | **No secrets in source code.** | Kept. `secrets.h`, `config.json`, `caregivers.json` and `guardians.json` are gitignored. |
| NFR-6 | **Explainable:** the team can explain every component to the panel, using the handover materials. | Partly: documentation exists. The team has not been walked through it. |

## 7. Acceptance criteria (Phase 1)

- [ ] A caregiver phone pairs with the bot, and a test SOS arrives with a map pin (real Telegram). *Partly: pairing and SOS acknowledgement confirmed on a real phone; the map pin was not recorded.*
- [ ] With the new firmware, a hand placed 1 m in front of the LiDAR causes vibration with Wi-Fi turned off. *Not tested: needs the band.*
- [ ] Average AI alert response time is measured before and after, at 1, 3, 5 and 8 m (n ≥ 10 each). *Not done: needs the band and a working server.*
- [ ] The old firmware and server are tagged and can be restored in under 5 minutes. *Partly: tags `baseline-20261123` and `server-intake-20261123` exist; a timed restore has not been done.*
- [ ] The device reconnects within 30 s after the hotspot is switched off and on. *Not tested: needs the band.*

## 8. Assumptions and open questions

| # | Question | Status |
|---|---|---|
| Q1 | What is the 2026-11-25 event: a demo, a re-defense, or a competition? | UNKNOWN |
| Q2 | Does the team's server run end to end? | WinUI desktop source received. Linked BADGEv3 services, assets and inference files are missing as source. A compiled build of the app arrived on 2026-11-24 (models, llama.cpp runtime, assets, no `.cs`); see [[RUN-AND-TEST]] and [[INTEGRATION]]. |
| Q3 | Exact board and module (e.g. AI-Thinker ESP32-S3-CAM, N16R8)? | UNKNOWN |
| Q4 | Which SmolVLM variant, and which runtime (Python, llama.cpp, Ollama, ONNX)? What GPU does the PC have? | From the compiled build (2026-11-24): SmolVLM2 500M Video Instruct and SmolVLM 500M Instruct, both Q8_0 GGUF with their `mmproj` files, served by `llama-server.exe` from a llama.cpp Vulkan runtime. The PC's GPU is still UNKNOWN. |
| Q5 | Which parts are already owned: BH1750, GPS module (model?), SOS button, microphone? | UNKNOWN |
| Q6 | Is "Pathguide" a phone hotspot shared by the PC and the device? | UNKNOWN |
| Q7 | Voice alert language: Filipino or English? | UNKNOWN |
| Q8 | How are the flashlight (GPIO48) and motor (GPIO3) driven: transistor/MOSFET wiring? | UNKNOWN |
| Q9 | Is the previous programmer reachable, and can they supply the missing folders and working build instructions? | The team reports that a previous programmer worked on the prototype. Contact and component ownership remain unconfirmed. |
| Q10 | Which phones and OS versions do caregivers use, and how many caregivers need access per wearer? | Pending client confirmation |
| Q11 | Which route behaviors and thresholds are required? Which device-detected hazards warrant a guardian push? | Pending client confirmation. The band bridge's optional camera AI sends vehicle, stairs and crowd as a first proposal, to be confirmed or changed. |
| Q12 | Whose battery should caregivers see: the band's (the 5000 to 6000 mAh pack, which is not measured yet), the wearer's phone, or both? Our documents assume the band's; "low battery" in the base app came from our proposal, not from a client quote that names a battery. Telegram cannot report a phone's battery. | Pending client confirmation |
| A1 | The current server works end to end. If it doesn't, the scope and price are reviewed again. | assumption |

## Implementation update 2026-11-26: native listening prototype

The developer authorized implementation and selected **Expo, TypeScript and NativeWind** for the separate `native/` app ([[0012-expo-and-native-listening-engine]]), superseding the earlier planning-only status for P2-6. Priority remains noise listening, then the wearer screen, then the guardian WebView; iPhone listening and the WebView are deferred in this increment. Existing `mobile/`, bot web code, server logic, compiled reference and backup are outside this change.

The Android source contains an in-memory PCM loudness detector and microphone foreground service sending existing `crowd`/`spike` events to the PC relay. The TypeScript screen provides the PC address, permission handling, Start/Stop and separate microphone/relay/band/audio status. Android cleartext HTTP is enabled; iOS has a local-network exception in preparation for later work. No cloud is configured. Thresholds in [[NATIVE-APP]] are experimental: loudness alone cannot establish crowd presence. Locked-screen operation, battery use, accessibility and one-second decision-to-physical-output latency remain unverified until real-device checks. Firmware arbitration and audio interruption remain open.
