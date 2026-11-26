---
title: "Hardware"
type: reference
tags: [pathguide, hardware, firmware]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[PROTOCOL]]"
  - "[[ARCHITECTURE]]"
  - "[[SPEC]]"
  - "[[REFACTOR]]"
---

# Hardware

Software-relevant hardware facts. Choosing, buying and wiring parts is the research team's job.
**UNKNOWN** items need confirmation (photos of the board and wiring help).

## Board

- ESP32-S3 camera board. The firmware is set up for the **AI-Thinker ESP32-S3-CAM** pin layout (`#define BOARD_AI_THINKER_S3` in `Camera.h`). A XIAO ESP32S3 Sense layout is also in the code but turned off.
- Exact module and memory (e.g. N16R8): **UNKNOWN**. This matters for which GPIOs are free (see below).
- PSRAM is required for 2 frame buffers; without PSRAM the firmware falls back to 640×480 with 1 buffer.

## Parts (from the research plan)

| Part | Qty | Price (PHP) | Software notes |
|---|---|---|---|
| ESP32-S3-CAM development board | 1 | 670 | main controller |
| TF-Luna LiDAR | 1 | 1,400 | I2C at 0x10; range about 0.2–8 m; weaker in direct sunlight |
| Double-sided prototype PCB | 1 set | 165 | |
| On/off switch | 1 | 60 | |
| Li-ion polymer battery, 3.7 V 5000–6000 mAh | 1 | 390 | battery level isn't measured yet |
| IP3212 fast-charging module | 1 | 60 | |
| MP3429 5 V boost converter | 1 | 80 | |
| M4 screws | 1 set | 80 | |
| MAX98357A I2S amplifier | 1 | 50 | I2S, 12 kHz in the current firmware |
| 3 W 8 Ω speaker | 1 | 75 | |
| Coin vibration motor | 1 set | 70 | must be driven through a transistor/MOSFET |
| 3 W white LED module | 1 | 80 | must be driven through a transistor/MOSFET |
| **Total** | | **3,180** | |

Confirmed by the user on 2026-11-24: **the current prototype has no GPS**. Its live position is therefore unavailable; positions in the demo are synthetic. The wearer's location comes from the wearer's phone instead (ADR-0008), so a GPS module is no longer needed for the first version; one remains an option later, with no model or wiring selected.

Client constraint (2026-11-26): no additional hardware; noise detection must use the wearer's phone microphone. The earlier BH1750, SOS button and INMP441 proposals below are historical options, not approved additions; whether the team already owns any remains **UNKNOWN**.

## Pin map

| GPIO | Use | Notes |
|---|---|---|
| 4, 5 | camera SCCB (SDA, SCL) | used by the camera driver (I2C controller 1) |
| 6, 7, 8–13, 15–18 | camera data, sync, clock | reserved |
| 1 | I2C SDA: TF-Luna (planned: also the BH1750) | `Wire` = I2C controller 0, 400 kHz |
| 2 | I2C SCL: TF-Luna (planned: also the BH1750) | |
| 3 | vibration motor control | through a MOSFET; active high |
| 14 | MAX98357 BCLK | |
| 21 | MAX98357 LRC | |
| 47 | MAX98357 DIN | |
| 48 | flashlight control | active high. **Check:** on many ESP32-S3 boards GPIO48 drives the onboard RGB LED. Confirm it's wired to the 3 W LED driver (Q8). |
| 43, 44 | UART0 TX/RX | `Serial0` debug logs; don't reuse |
| 19, 20 | USB D−/D+ | USB serial/flashing; don't reuse |

### Free pins for planned parts (to confirm)

| Planned part | Needs | Candidate pins | Notes |
|---|---|---|---|
| BH1750 | I2C | GPIO1/2 (shared) | address 0x23 (ADDR pin low) or 0x5C; doesn't clash with TF-Luna at 0x10 |
| GPS module | UART RX (+TX optional) | GPIO 41/42 or 39/40 → `Serial1` | GPIO 39–42 are JTAG pins but fine as normal I/O. GPS TX goes to the ESP32 RX. |
| SOS button | 1 input with pull-up | GPIO 38 or a leftover from 39–42 | debounce in software |
| INMP441 microphone (earlier proposal) | I2S (3 pins) | from the leftovers | superseded for noise detection by the phone-microphone requirement (2026-11-26) |

**Avoid GPIO 35–37** if the module has octal PSRAM (N8R8 or N16R8), because the memory uses them. Also avoid 0, 45 and 46: they're boot strapping pins.
GPIO3 is a strapping pin too, but it only matters if the JTAG eFuses are set, so using it for the motor is fine.
Keep the motor driver from pulling it hard at boot.
