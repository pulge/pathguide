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
fake_device.py        fake PathGuide (walking GPS, SOS key) for demos without hardware
config.example.json   older way: copy to config.json (the .env file at the top of the repository now wins)
tests/                end-to-end test against a fake Telegram API (no internet needed)
```

## Setup (about 5 minutes)

1. In Telegram, open **@BotFather** → `/newbot` → pick a name, e.g. *PathGuide Alerts*. Copy the token.
2. Run `python tools/pathguide.py setup` from the repository folder. It creates `.env`, asks for the token, and generates a `pair_code` and a `device_key` (by hand: copy `.env.example` to `.env` and fill it in).
3. Run the bot on the PC that runs the PathGuide server (it needs internet):
   ```
   python alert_bot.py
   ```
4. On each caregiver's phone, open the bot and send `/start 482193` (your pair code).
5. In a second terminal, run the fake device and press `s` + Enter to send an SOS:
   ```
   python fake_device.py --key change-this-to-a-long-random-string
   ```
   Keys: `s` = SOS, `o` = go offline/online, `b` = low battery, `h` = obstacle hazard (a "[TEST]" message, repeated hazards are held back for 60 s), `q` = quit.

## Demo script (2 minutes)

1. Caregiver phone: send `/start <code>`. It's now paired.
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

The bot treats a missing heartbeat as "device offline", so send heartbeats only while the ESP32 is actually connected.

### From the C# server (recommended)

The ESP32 already has a telemetry connection to the server, so the server forwards events. Fire-and-forget, so a slow Telegram never delays obstacle alerts:

```csharp
using System.Net.Http;
using System.Text;
using System.Text.Json;

static readonly HttpClient AlertClient = new HttpClient { Timeout = TimeSpan.FromSeconds(20) };
const string AlertUrl = "http://127.0.0.1:8787/event";
const string DeviceKey = "change-this-to-a-long-random-string";

static void SendAlertEvent(string type, double? lat = null, double? lon = null, int? battery = null)
{
    _ = Task.Run(async () =>
    {
        try
        {
            var json = JsonSerializer.Serialize(new { type, lat, lon, battery });
            using var req = new HttpRequestMessage(HttpMethod.Post, AlertUrl)
            {
                Content = new StringContent(json, Encoding.UTF8, "application/json")
            };
            req.Headers.Add("X-Device-Key", DeviceKey);
            using var res = await AlertClient.SendAsync(req);
        }
        catch (Exception ex) { Console.WriteLine($"Alert bot unreachable: {ex.Message}"); }
    });
}

// e.g. on a telemetry line "GPS,14.597,121.033"  -> SendAlertEvent("location", lat, lon);
//      on "SOS"                                  -> SendAlertEvent("sos");
//      every 10 s while the ESP32 is connected   -> SendAlertEvent("heartbeat", lastLat, lastLon);
```

(`System.Text.Json` is built into .NET Core 3+ and .NET 5+. On the old .NET Framework 4.x, add the `System.Text.Json` NuGet package.)

### Firmware side (to do once the GPS module and SOS button are wired)

Add two lines to the existing telemetry output in `lidarTask()`, next to `LIDAR,...`:

```
GPS,<lat>,<lon>,<fix 0/1>     // from the GPS module (TinyGPSPlus), about once per second
SOS                           // once, when the SOS button is pressed (debounced)
```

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
Runs 39 end-to-end checks against a fake Telegram API: pairing, device key, SOS acknowledgement, reminders, offline, low battery, hazard events, the guardian app API and codes, and live tracking.
