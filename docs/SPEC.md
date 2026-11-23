---
title: "Software spec"
type: spec
status: draft
version: 0.3
owner: project developer
tags: [pathguide, spec, scope]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[STATUS]]"
  - "[[ARCHITECTURE]]"
  - "[[PROTOCOL]]"
  - "[[TESTING]]"
  - "[[AI_MODEL]]"
  - "[[0001-keep-esp32-pc-architecture]]"
---

# PathGuide software spec

Status: **draft v0.3, 2026-11-23**. Owner: project developer (software). Client: PathGuide research team.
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

| ID | Item | Depends on |
|---|---|---|
| P1-1 | Telegram alert prototype with simulated wearable events | Real-phone SOS acknowledgement, offline and recovery confirmed. Low-battery phone receipt pending. |
| P1-2 | Firmware speed fixes: smaller frames, on-device LiDAR vibration, Wi-Fi reconnect, faster command handling | team flashes and tests by Tuesday night |
| P1-3 | Shorter, prioritized AI alert wording; "crowded" detection through the prompt | complete server build and model runtime |
| P1-4 | BH1750 automatic flashlight | team has the sensor wired |

### Phase 2: after the sprint

| ID | Item |
|---|---|
| P2-1 | GPS module and SOS button firmware, connected to the alert bot through the server |
| P2-2 | Vibration patterns (obstacle, crowded, SOS sent) |
| P2-3 | Server speed work: model size and runtime choice, pre-recorded audio clips, frame throttling (see [[AI_MODEL]]) |
| P2-4 | Reliability polish: reconnects, timeouts, logging, a clean shutdown |
| P2-5 | Requested standalone guardian app. Proposed base delivery is an installable web app with a map, alert feed and push. Revised scope, platform and quote await approval. |
| P2-6 | Noise detection (needs an INMP441 microphone; optional) |
| P2-7 | Handover: recorded walkthrough + this documentation, so the team can explain the system |

### Guardian mobile app proposal

The client expects a standalone phone app for the guardian. For Wednesday, November 25, propose the working Telegram alert demonstration and the firmware bench check. Telegram can remain a backup channel when the app ships. Confirm the panel’s expectation before promising a mobile delivery date.

| Delivery | What the guardian can do | Dependencies and open decisions |
|---|---|---|
| First mobile milestone | Open PathGuide on a phone, pan and zoom the map, and see the simulated wearer move along a sample route. Show **Mock mode**, the time of the last update, and a stale pin when updates stop. | Recommended format is an installable web app (PWA). Confirm target phones and whether the team requires a separately packaged Android APK. |
| Base app | See the wearer's latest GPS fix, read an alert feed, receive push notifications and acknowledge SOS. Include offline, recovery, low battery and agreed major hazards. Suppress duplicate notifications for the same continuing hazard. | Paired guardian access, real GPS, server event forwarding, notification permission and agreed hazard examples. |
| Familiar routes add-on | A guardian can save and name a route. With consent, the backend records walks, identifies usual paths and frequent places from repeated observations, and alerts on sustained departures. A guardian can confirm a suggested route or label a place. | Agree how many trips count as familiar and what distance and duration count as a departure. Unfamiliar-area and unusually-long-stop alerts are candidates to define and price separately if requested. |

Describe learning in the research paper as **pattern-based route recognition**. Replay labeled sample walks for a demo and use separate walks to evaluate departures. GPS quality varies indoors and around buildings. The guardian map is for trip awareness. The wearable’s LiDAR provides the local obstacle warning.

NFR-4 governs the current prototype. Before retaining any real trail, agree with the wearer on opt-in recording, who may see it, retention time and deletion. Synthetic tracks suffice for the first screen.

## 4. Out of scope

- Moving to a Raspberry Pi (a hardware and architecture change; see [[0001-keep-esp32-pc-architecture|ADR-0001]]).
- Fall detection (needs a motion sensor that isn't in the parts list).
- A native Play Store or App Store app.
- Changing hardware: choosing, buying, wiring or soldering parts.
- Running user tests with blind participants, consent forms, the statistics, and writing the paper.

## 5. Functional requirements

| ID | Requirement | Phase |
|---|---|---|
| FR-1 | When LiDAR reads an obstacle closer than a set threshold (default 1.5 m, TBD), the device vibrates **without waiting for the server**. | 1 |
| FR-2 | The server speaks at most one alert at a time, the most urgent one first. A new urgent alert can interrupt a less urgent one. | 1–2 |
| FR-3 | Voice alerts are short (target ≤ 6 words), e.g. "Person ahead, 2 meters". Language: **UNKNOWN** (Filipino or English). | 1 |
| FR-4 | When many people are in view, the device vibrates and says a "crowded" alert. | 1–2 |
| FR-5 | In low light, the flashlight turns on automatically; it turns off when it's bright again (with hysteresis so it doesn't flicker). | 1 |
| FR-6 | The traffic light state (red, yellow, green) is announced when one is in view. (Existing feature; keep it working.) | – |
| FR-7 | When the SOS button is pressed, every paired caregiver gets an alert with the last known location within 5 s, repeated until someone acknowledges it. | 1 (bot), 2 (button) |
| FR-8 | If the device stops sending for 90 s, caregivers get an "offline" alert with the last known location. | 1 |
| FR-9 | Caregivers can see the user's live location on demand. | 1 (bot), 2 (GPS) |
| FR-10 | If Wi-Fi drops, the device keeps the on-device obstacle warning working and reconnects automatically. | 1 |

## 6. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | **Response time:** first warning for a close obstacle < 300 ms (on-device path). AI voice alert: measure the baseline first, then target a clear improvement. Exact target TBD after the baseline. |
| NFR-2 | **Measurable:** every response-time claim has before/after numbers taken with the method in [[TESTING]]. |
| NFR-3 | **Runs offline:** obstacle detection and voice alerts don't need internet. Only caregiver alerts need internet. |
| NFR-4 | **Privacy:** only paired caregivers get locations; locations aren't stored on disk; user consent is needed (RA 10173). |
| NFR-5 | **No secrets in source code.** |
| NFR-6 | **Explainable:** the team can explain every component to the panel, using the handover materials. |

## 7. Acceptance criteria (Phase 1)

- [ ] A caregiver phone pairs with the bot, and a test SOS arrives with a map pin (real Telegram).
- [ ] With the new firmware, a hand placed 1 m in front of the LiDAR causes vibration with Wi-Fi turned off.
- [ ] Average AI alert response time is measured before and after, at 1, 3, 5 and 8 m (n ≥ 10 each).
- [ ] The old firmware and server are tagged and can be restored in under 5 minutes.
- [ ] The device reconnects within 30 s after the hotspot is switched off and on.

## 8. Assumptions and open questions

| # | Question | Status |
|---|---|---|
| Q1 | What is the 2026-11-25 event: a demo, a re-defense, or a competition? | UNKNOWN |
| Q2 | Does the team's server run end to end? | WinUI desktop source received. Linked BADGEv3 services, assets and inference files are missing. See [[RUN-AND-TEST]]. |
| Q3 | Exact board and module (e.g. AI-Thinker ESP32-S3-CAM, N16R8)? | UNKNOWN |
| Q4 | Which SmolVLM variant, and which runtime (Python, llama.cpp, Ollama, ONNX)? What GPU does the PC have? | UNKNOWN |
| Q5 | Which parts are already owned: BH1750, GPS module (model?), SOS button, microphone? | UNKNOWN |
| Q6 | Is "Pathguide" a phone hotspot shared by the PC and the device? | UNKNOWN |
| Q7 | Voice alert language: Filipino or English? | UNKNOWN |
| Q8 | How are the flashlight (GPIO48) and motor (GPIO3) driven: transistor/MOSFET wiring? | UNKNOWN |
| Q9 | Is the previous programmer reachable, and can they supply the missing folders and working build instructions? | The team reports that a previous programmer worked on the prototype. Contact and component ownership remain unconfirmed. |
| Q10 | Which phones and OS versions do caregivers use, and how many caregivers need access per wearer? | Pending client confirmation |
| Q11 | Which route behaviors and thresholds are required? Which device-detected hazards warrant a guardian push? | Pending client confirmation |
| A1 | The current server works end to end. If it doesn't, the scope and price are reviewed again. | assumption |
