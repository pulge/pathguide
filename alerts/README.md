---
title: "Caregiver alert bot"
type: guide
tags: [pathguide, alerts, telegram]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[PROTOCOL]]"
  - "[[ARCHITECTURE]]"
  - "[[0002-telegram-for-caregiver-alerts]]"
  - "[[0004-alert-bot-separate-python-process]]"
  - "[[TESTING]]"
---

# PathGuide caregiver alerts (Telegram)

Sends a caregiver's phone an alert when something happens to the PathGuide user:

- **SOS** with a map pin and an "I'm responding" button. It repeats every 2 minutes until someone taps the button, and everyone is told who is responding.
- **Device offline** (no signal for 90 s), with the last known location, plus "back online".
- **Low battery** (once, no spam).
- **`/where`**: last known location. **`/track`**: live moving pin on a map. **`/status`**: device status.

It's one Python file using only the standard library: no `pip install`, Python 3.9+.

```
alert_bot.py          the bot + HTTP endpoint for device events
fake_device.py        fake PathGuide (walking GPS, SOS key) for demos without hardware; band_bridge.py reads the real band instead
config.example.json   older way: copy to config.json (the .env file at the top of the repository now wins)
tests/                end-to-end test against a fake Telegram API (no internet needed)
```

## Setup (about 5 minutes)

1. In Telegram, open **@BotFather** → `/newbot` → pick a name, e.g. *PathGuide Alerts*. Copy the token.
2. Run `python tools/pathguide.py setup` from the repository folder. It creates `.env`, asks for the token, and generates a `pair_code` and a `device_key` (by hand: copy `.env.example` to `.env` and fill it in).
3. Run the bot on the PC that runs the PathGuide server (it needs internet), from the repository folder:
   ```
   python tools/pathguide.py start
   ```
   (`python alerts/alert_bot.py` also works. The bot also serves the guardian app at `http://127.0.0.1:8787/`, see [[GUARDIAN-DESIGN]].)
4. On each caregiver's phone, open the bot and send `/start <pair code>`, typing your pair code in place of `<pair code>` with no brackets (the bot prints it while nobody is paired; it is `PATHGUIDE_PAIR_CODE` in `.env`).
5. In a second terminal, run the fake device and press `s` + Enter to send an SOS:
   ```
   python tools/pathguide.py fake
   ```
   Keys: `s` = SOS, `o` = go offline/online, `b` = low battery, `h` = obstacle hazard (a "[TEST]" message, repeated hazards are held back for 60 s), `q` = quit.

## Demo script (2 minutes)

1. Caregiver phone: send `/start <code>`, with your pair code in place of `<code>` (no brackets). It's now paired.
2. Send `/track`. The pin moves as the fake device "walks".
3. Press `s`. The phone buzzes with an SOS and a map pin. Tap **I'm responding**, and the other caregivers are told.
4. Press `o` and wait 90 s. You get a "PathGuide offline" alert with the last location. Press `o` again for "back online".

## Sending events from the device

`POST http://127.0.0.1:8787/event` with header `X-Device-Key: <device_key>` and a JSON body:

| type | when | fields |
|---|---|---|
| `heartbeat` | every 5–10 s while the device is connected | `lat`, `lon`, `battery` (all optional) |
| `location` | new GPS fix (if not sent with the heartbeat) | `lat`, `lon` |
| `sos` | SOS button pressed | `lat`, `lon` optional (it uses the last fix) |
| `hazard` | the PathGuide server speaks its obstacle warning | `hazard` (`obstacle_close`, or the camera AI's guesses `vehicle_ahead`, `stairs_ahead`, `crowd_ahead`), `distance_cm`, `lat`, `lon` optional. The same kind within 60 s is not sent to caregivers again |

The bot treats a missing heartbeat as "device offline", so send heartbeats only while the ESP32 is actually connected.

### From the Windows desktop app (recommended)

The app already has the connection to the band, so it forwards the events. The connector is `server/Pathguide/BotNotifier.cs`: fire-and-forget, so a slow bot or Telegram never delays an obstacle alert. It is off unless a device key is configured. Setup, the five hook lines and what is sent today: [[INTEGRATION]].

### Firmware side (to do once the GPS module and SOS button are wired)

Add two lines to the existing telemetry output in `lidarTask()`, next to `LIDAR,...`:

```
GPS,<lat>,<lon>,<fix 0/1>     // from the GPS module (TinyGPSPlus), about once per second
SOS                           // once, when the SOS button is pressed (debounced)
```

## The wearer's phone

The band has no GPS, so the wearer's location comes from the wearer's own phone. The owner makes a code in the app (Admin > Caregivers > Wearer's phone) and the wearer sends the bot `/wearer <code>` from a private chat (the 6-digit number in place of `<code>`, no brackets), then shares **Live Location** in that chat. The wearer can send `/stoplocation` or `/unwearer`. Details and limits: [[0008-wearer-phone-location-via-telegram]] and PROTOCOL 6.7.

## Setting up the wearer's phone

The wearer may not be able to see the screen, so the phone sets itself up through a guided chat: the owner makes a code in the app (Admin > Caregivers > Wearer's phone) and either sends the wearer the link it shows, or the wearer sends the bot `/initialize` and types the 6 digits. Numbered buttons (press 1 or 2) and optional voice messages do the rest. Voice clips are in `alerts/voice/`; make them again with `python tools/make_voice_prompts.py`, or record the same file names yourself. Details: [[PROTOCOL]] 6.9.

## Limits to know

- The bot needs **internet on the server PC**, e.g. through the "Pathguide" phone hotspot. No internet means no alerts. The device's obstacle alerts still work, because they don't go through Telegram.
- If the PC itself shuts down, the bot stops too, so caregivers won't get the "offline" alert. A cloud-hosted version fixes this (phase 2).
- Telegram delivers alerts in about 1–3 s, but phone notification settings (silent mode, battery saver) can delay them. Have caregivers turn on notifications for the bot.

## Privacy

- Only phones that know the pair code receive alerts or locations. `/unpair` removes a phone. Paired phones are stored in `caregivers.json`; delete that file to unpair everyone.
- Location is only kept in memory (the last fix), never written to disk.
- Get the user's informed consent to share their location (Data Privacy Act, RA 10173), and mention it in the ethics section.

## Tests

```
python tests/test_alert_bot.py
```
Runs 87 end-to-end checks against a fake Telegram API: pairing, device key, SOS acknowledgement, reminders, offline, low battery, hazard events, the guardian app API and codes, and live tracking.

## Band relay (phone noise to the band)

`band_relay.py` (`python tools/pathguide.py relay`) takes a `noise` event from the wearer's phone (`POST /noise` with `crowd` or `spike`) and sends the band a vibration pattern and a short English voice clip at the same time, over the local network only. `fake_phone.py` sends the same event by hand (`python alerts/fake_phone.py crowd`). `python alerts/band_relay.py --make-clips` makes the two voice clips in `alerts/voice_band/` with the Windows voice. It drops a noise alert when the band has just warned about an obstacle, and it never runs beside the Windows app or the band bridge (one client per band port). `python alerts/tests/test_band_relay.py` runs 15 checks against a fake band. Not yet run on a real band. Design: [[0011-native-wearer-listening-app]].
