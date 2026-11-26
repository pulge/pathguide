---
title: "Guardian view design"
type: design
status: adopted
version: 0.1
owner: project developer
tags: [pathguide, design, guardian-app, ui]
created: 2026-11-23
updated: 2026-11-26
related:
  - "[[SPEC]]"
  - "[[PROTOCOL]]"
  - "[[RUN-AND-TEST]]"
  - "[[0006-bot-as-guardian-api-gateway]]"
---

# PathGuide guardian view: design

Adopted on 2026-11-23 as the design for the guardian app in `mobile/`. The original prototype (`pathguide.html`, single file, Mock mode only) is not in this repo. Section 11 records how the real build follows it and where it differs.
Scope reference: [[SPEC]] section 3 "Guardian mobile app proposal".

## 1. Brief

- **Subject:** the guardian screen of PathGuide, a wearable aid for blind and visually impaired users
- **Audience:** a caregiver checking on the wearer, on a phone or a laptop, sometimes stressed
- **Primary job:** answer "where are they and are they ok" in one glance, then let the guardian acknowledge an SOS
- **Tone:** calm, plain, no decoration. The map is the product.

## 2. Principles

- **Map first.** The map is full-bleed on every screen size. UI floats over it and stays small.
- **One memorable thing.** The wearer pin. It pulses when live, goes hollow when stale, turns red on SOS. Everything else is quiet.
- **State is never color alone.** Every state changes text, pin shape and panel content too.
- **Say what is true.** No "Live" badge while signed out. Mock mode is always labeled.
- **No template chrome.** No all-caps labels, no gradients, no icon cards, no entrance animations.

## 3. Tokens

### Color (follows the device light/dark setting)

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | #EEF0F4 | #0C111C | page behind the map |
| `--panel` | rgba(255,255,255,.95) | rgba(17,23,36,.95) | sheet, controls (with blur) |
| `--ink` | #131B2E | #EDF1F8 | text |
| `--mute` | #586178 | #98A3B8 | secondary text, idle state |
| `--line` | #E1E5EC | #26304A | hairlines, borders |
| `--acc` | #1F5EFF | #6F9DFF | wearer, route, primary button |
| `--on` | #FFFFFF | #0B1326 | text on accent |
| `--ok` | #12805F | #3DD0A0 | live, acknowledged |
| `--warn` | #A8670A | #F2B552 | no signal |
| `--bad` | #D1281C | #FF6B5F | SOS |
| `--badbg` | #FDECEA | #3A1714 | SOS block fill |
| `--case` | #FFFFFF | #0C111C | route outline for contrast |
| `--mapf` | none | `invert(.92) hue-rotate(180deg) brightness(.82) contrast(.92) saturate(.7)` | map filter |

Notes:
- Dark map is the light map run through `--mapf`. With Leaflet, apply it to `.leaflet-tile-pane` only, never to markers.
- Verify AA contrast on the final values before shipping. Not measured yet.

### Type

- **Family:** Atkinson Hyperlegible, 400 and 700 only. Chosen for low-vision legibility, which fits the project. Fallback: system-ui.
- **One family, two weights.** Hierarchy comes from size and weight, not a second face.

| Role | Size | Weight | Notes |
|---|---|---|---|
| Status headline | 30 | 700 | line-height 1.1, letter-spacing -0.02em |
| Fact value | 22 | 700 | battery, last update |
| SOS title | 20 | 700 | `--bad` |
| Brand | 17 | 700 | |
| Body | 16 | 400 | |
| Section title, chip | 14 to 15 | 700 | sentence case |
| Meta, timestamps | 14 | 400 | tabular numbers |

### Shape and spacing

- Radii differ by role: sheet 22 (top corners), desktop panel 20, buttons 12, small buttons 10, SOS block 14, chips fully round
- Panel padding 18. Desktop panel width 372, inset 16 from the edges.
- Touch targets 44px or larger (map controls 44, primary button 48, input 48)

## 4. Layout

Breakpoint: 820px.

```
Phone (collapsed)                 Laptop
+-------------------------+       +--------------------------------------+
|                    [+]  |       | +----------+                    [+]  |
|                    [-]  |       | | PathGuide|                    [-]  |
|        (pin)       [o]  |       | | status   |      (pin)         [o]  |
|                         |       | | facts    |                         |
+-------------------------+       | | alerts   |                         |
| ---                     |       | | mock     |                         |
| PathGuide  Mock  Live   |       | +----------+                         |
| Walking                 |       +--------------------------------------+
| Last update | Battery   |
+-------------------------+
```

- **Map:** fixed, full viewport, drag to pan, wheel and +/- to zoom, target button to follow the wearer
- **Phone:** bottom sheet. Collapsed shows header, status, facts. Tap the handle to reveal alerts and the Mock controls. Max height 80%.
- **Laptop:** floating left panel, always expanded, scrolls if the feed is long
- **Controls:** top right, stacked, clear of the panel on both layouts. Safe-area insets respected.
- **Follow point:** the pin sits at the center of the free map area on laptop (right of the panel) and 34% from the top on phone, so the sheet never covers it.

## 5. States

| State | Chip | Headline | Pin | Panel |
|---|---|---|---|---|
| Not connected | Not connected (grey) | "Connect to your wearer" | hidden | token form |
| Live | Live (green) + Mock mode tag | Walking | solid blue, slow pulse | status, facts, alerts |
| No signal | No signal (amber) | No signal | hollow, dashed amber ring, no pulse | "Last seen on ..." and the age keeps counting |
| SOS | SOS (red) | Needs help | solid red, fast pulse | red block on top with location and Acknowledge, visible even when the sheet is collapsed |

Transitions that write to the alert feed: walk started, no signal, back online, SOS pressed, SOS acknowledged.

## 6. Interaction

- **Pan:** drag. Turns follow mode off and highlights the target button.
- **Zoom:** wheel (1.15 per step), buttons (1.35 per step). Minimum zoom keeps the map covering the viewport, maximum is 2.6 times that.
- **Follow:** on by default once connected. The target button turns it back on.
- **Acknowledge:** one tap, no confirm dialog. It is the one action that must never be slow.
- **Motion:**
  - pulse ring: 2.2 s when live, 1 s on SOS, none when stale
  - pin and map glide 0.9 s linear between updates, disabled while dragging
  - nothing animates on load
  - `prefers-reduced-motion` turns pulse and glide off

## 6b. Copy

- Sentence case, plain verbs, same name for an action everywhere
- Buttons: "Connect", "Acknowledge SOS", "Preview in Mock mode"
- Errors say what to do: "Enter your guardian token to connect."
- Alerts, newest first: "Walk started", "No signal from Ana", "Back online", "SOS pressed by Ana", "SOS acknowledged by you"
- "Ana" is placeholder data. Replace with the wearer name from the paired device.

## 7. Accessibility

- Visible focus: 3px accent outline on buttons and inputs
- Panel is an `aria-live="polite"` region, so state changes are announced
- State is carried by text and pin shape, not color alone
- Handle button toggles `aria-expanded`
- Pinch zoom is not wired. +/- buttons are the touch fallback for now.

## 8. What is mock (in the original prototype)

- The map is a cropped screenshot of the San Juan area, not live tiles
- Position moves along a hardcoded sample route, one update per second
- Stale threshold is 6 s here. Real value TBD (depends on the device update interval). The 90 s offline alert in FR-8 is a separate rule for Telegram.
- Battery is fixed at 78%
- "Connect" accepts any non-empty token
- Footer buttons "Drop signal" and "Trigger SOS" exist only for demos. Remove in production.

## 9. Handoff to the real build

- Swap the `#tiles` layer for Leaflet with OpenStreetMap tiles. Keep the pin as an overlay marker with the same states.
- Replace `start()` with the real connect (WebSocket or polling) and feed it: latitude, longitude, timestamp, battery, and events (SOS, offline, recovered, low battery)
- Add an acknowledge endpoint. Telegram acknowledge and app acknowledge should clear the same SOS.
- Keep NFR-4: do not persist locations or tracks on the client.
- For the PWA: add a manifest, a service worker and push. None of that is in the prototype.

## 10. Open items

- Token vs pairing code for guardian access
- Real stale threshold and how often the device reports
- Which hazards produce a guardian alert, and how continuing hazards are de-duplicated (spec Q11; the band bridge's camera AI proposes vehicle, stairs and crowd)
- One wearer per guardian, or several (spec Q10)
- Whether the first mobile milestone needs a packaged Android APK or the installable web app is enough

## 11. Implementation notes (real build, 2026-11-23)

Sections 1 to 7 are the design. This section records how `mobile/` follows it and where it differs. Decisions already made in the build win over section 8 to 10 where they overlap.

- **Data:** Leaflet with OpenStreetMap tiles. Live data comes from the alert bot ([[0006-bot-as-guardian-api-gateway|ADR-0006]]); simulated data only with `?mock=1`.
- **Sign-in:** a short code from Telegram `/appcode` (4 digits), not a free-text token. This settles the first open item in section 10. A one-time privacy notice comes before the code box.
- **Acknowledge:** the app and Telegram already clear the same SOS (section 9).
- **Headline in the Live state:** "Online", not "Walking". A position fix cannot tell whether the wearer is walking, and section 2 says to say what is true.
- **Stale threshold:** 30 s for live data (the mock uses 6 s so a demo shows it). The 90 s offline alert is a separate bot rule, as section 8 says.
- **Battery:** the real value from the device, or "unknown".
- **Wearer name:** the app does not know it yet, so the text says "the wearer".
- **Font:** Atkinson Hyperlegible 400 and 700 from the `@fontsource/atkinson-hyperlegible` package (OFL-1.1), served from the app itself rather than from a font website.
- **Mock controls:** **Drop signal** and **Restore signal** stop and resume the simulated updates, and the simulate buttons are Trigger SOS, Obstacle and Low battery. They appear only with `?mock=1`.
- **Pinch zoom:** works, through Leaflet's touch zoom. Section 7 said it was not wired in the prototype.
- **Screen reader announcements:** the live region is a hidden line that changes only when the chip or headline changes. Section 7 puts `aria-live` on the whole panel, which would read out "Last update 3 s ago" every second.
- **Test data tag:** with live data from the fake device (`source: "mock"`), a "Simulated wearer" tag shows next to the chip (and, in the live app, **Trigger SOS**, **Obstacle** and **Low battery** buttons appear under Alerts for an admin, which ask the bot to raise the event, so Telegram reacts too), so simulated positions are never shown as real ones. The "Mock mode" tag is for the `?mock=1` demo.
- **Mode links:** "Preview in Mock mode" appears when no server can be reached; "Exit Mock mode" leaves the demo. Both stay visible when the phone sheet is collapsed.
- **Sign-in dialog:** the privacy notice (once per phone, with an "I understand" button) and then the **Sign in** code box appear as a centred dialog over the map, on phones and laptops. They appear only when a guardian server is there to sign in to. **Sign out** is a button in the panel header while signed in. Scrollbars in the panel and the dialog are thin and quiet.
- **Theme button:** one button under the follow button cycles System, Light and Dark (icon: monitor, sun, moon). The choice is kept on the phone. System follows the device and is the default. The map darkens through the same `--mapf` token in dark mode.
- **Panel positions (replaces the two-position sheet in section 4):** minimized (header and chips only), summary (status and facts), and full (adds alerts and the mock buttons). On a phone the grab handle moves between them: a tap goes one step (minimized to summary to full, and full back to summary), and a drag moves the sheet with the finger and changes position after 40 px. On a laptop the panel starts full and a chevron in the header minimizes it. An open SOS block stays visible and can be acknowledged in every position.
- **Checked:** headless Edge screenshots on 2026-11-23 (phone and laptop layouts, light and dark, mock and live, with a real bot). On 2026-11-26 the developer confirmed the wearer's location (also with the screen locked) and route learning on a real phone, with no problems.
- **Not built:** push and installed-app notifications. The contrast values in section 3 have not been measured.

## 12. Buttons and brand assets (real build)

**Every action is a button**, as in the design prototype, never an underlined link: a primary button (`.primary`, `.danger`: full width, filled), a secondary button (`.ghost`: bordered, for the mock controls) and a text button (`.link`: bold accent text, centred, for "Preview in Mock mode" and "Exit Mock mode"). Header actions (Sign out, minimize) use the quieter inline `.quiet` text button. Leaving or entering the Mock mode demo is a button that navigates, not a hyperlink.

The panel also follows the prototype for the status chip (neutral pill with a coloured dot, the state is also in the words), the dashed "Mock mode" tag, the two-column facts strip, the alert list (dot, text, time at the right), the shared shadow token `--sh`, and the pin (white-rimmed dot, filled pulse ring, hollow amber with a dashed ring when stale).

**Brand assets** (supplied 2026-11-23; overview sheet in `docs/brand/preview.png`):

| File | Where it lives | Used for |
|---|---|---|
| `favicon.svg`, `favicon-32.png` | `mobile/public/icons/` | browser tab icon |
| `apple-touch-icon.png` (180 px) | `mobile/public/icons/` | iPhone home-screen icon |
| `icon-192.png`, `icon-512.png` | `mobile/public/icons/` | installed-app icon in the manifest (plain and maskable) |
| `icon-square.svg` | `mobile/public/icons/` | square master without rounded corners (not referenced yet) |
| `logo.svg`, `logo-dark.svg` | `mobile/public/brand/` | the full wordmark. Not used in the app (the mark alone is), kept for the docs, slides and the research paper |
| `mark.svg` | `mobile/public/brand/` | the "P" pin on its own: panel header, sign-in dialog and loading screen. One file for both themes (about 3.5:1 against the dark panel, above the 3:1 needed for graphics) |

The SVG files carry embedded content-credentials metadata (a `c2pa:manifest` block, a few KB each). It is harmless and was left as supplied. It could be stripped to shrink the files if size ever matters.

## 13. Login first, roles and the admin dialog (real build)

- **Login first.** The page opens on a loading screen with the mark, then on an opaque login page (privacy notice, then the code box) when nobody is signed in. The map is never visible behind it. A signed-in phone goes straight to the map.
- **Roles.** `owner`, `admin` and `guardian`. The first caregiver who pairs in Telegram is the **owner**: always an admin, and cannot be removed or unpair, until they **hand ownership to another paired caregiver** (`/makeowner` in Telegram, or **Make owner** in Admin, which asks for a second click). The old owner then stays an admin and can unpair. Any admin can make a paired caregiver an admin (`/makeadmin` in Telegram, or **Make admin** in Admin); only the owner can remove an admin. The config list `admin_chat_ids` can add more admins (changed in `config.json`, not in the app). The server decides: the app only shows the **Admin** button when the server says so, and every admin call is refused with 403 for anyone else.
- **Admin dialog** (the Admin button in the panel header): the setup checklist (each item says OK, Check or To do in words), the phones signed in with a Sign out for each, device and event status, a **Caregivers** list with a Make admin or Remove admin button where the rules allow it, a switch for accepting test data from the fake device (kept across restarts), a number box for the offline timeout, a **Make a new pair code** button that only the owner sees (the code is shown once), a note that the sign-in mode, address, token and device key are set in `.env`, and a button that sends a test message to every caregiver in Telegram. Which settings live on the page and which stay in `.env` is the table in [[RUN-AND-TEST]] section 6.3.
- **Checked by** `tools/e2e/guardian_flow.py` (see [[RUN-AND-TEST]] section 6).
- **Local mode (default).** On the computer that runs the bot, in `auto` mode, there is no login page: the app opens on the map, shows a **This computer** tag, hides Sign out, skips the privacy notice (it is part of signing in), and the person acts as the owner (or as "This computer" before anyone has paired). Phones and tunnels still get the login page. The rule for what counts as "this computer" is in [[PROTOCOL]] section 6.5 and was checked against a real tunnel.

> **When nobody is live** (no position at all), the app draws no wearer pin, the chip says **Not live**, and the panel says "No one is live" and why. A pin appears only when a position arrives.

## 14. Mock mode versus a real run

Every screen of the mock mode works against the real bot, because both speak the same six event types and the same fix. What differs is **what feeds each part**. Checked 2026-11-24 against the code and the automated tests.

| What the mock shows | What feeds it in a real run | State |
|---|---|---|
| A pin walking the street loop | The wearer's phone, through Telegram Live Location ([[0008-wearer-phone-location-via-telegram\|ADR-0008]]). The band has no GPS | Built, tested with a fake Telegram. **Not tried on a real Android or iPhone** |
| **Live** and **No signal** chip, "Device offline" and "back online" | Heartbeats from the Windows app's connector (about every 5 s). The bot says offline after `PATHGUIDE_OFFLINE_AFTER_SEC` (90 s; the mock uses 12 s so a demo shows it) | Bot side tested. The connector passes 20 checks against the real bot but is **not built into their app** (their files are missing) |
| Obstacle warning (Obstacle button) | The app's proximity hook, or the band bridge, posts `hazard obstacle_close`; the camera AI option posts `vehicle_ahead`, `stairs_ahead` or `crowd_ahead` (worded as guesses); the bot holds repeats of one kind for 60 s | Same: connector tested, their app not built |
| SOS (Trigger SOS button) | **No SOS button exists on the band or in their app.** The wearer's paired phone can raise it with `/sos` | `/sos` built and tested. A physical button needs firmware and server work |
| Acknowledge SOS in the app | The same acknowledgement as the Telegram button; the feed says who responded | Tested, including both phones' sign-in |
| Battery percent and the Low battery alert (Low battery button) | **Nothing reports it.** The delivered firmware and app send no battery value, so the app hides the Battery fact until something reports one | Not available until the firmware sends a battery line and their app forwards it |
| Drop signal / Restore signal buttons, and the simulate buttons | Mock only, by design. The real equivalents are to stop the band's telemetry, or to run `python tools/pathguide.py send sos` and `fake` | n/a |
| "Simulated wearer" tag and the test buttons | Shown only for `source: "mock"`. Turning test data off removes a simulated position and battery | Tested (REFACTOR A-08 fixed) |
| Pan, zoom, follow, theme, the sheet, the alert feed, sign-in and Admin | The browser and the bot only | Tested in a browser (84 checks) |

Two thresholds differ on purpose: the pin turns stale after 6 s in the mock, 30 s for the band and **120 s for the wearer's phone**, which Telegram updates less often while the wearer stands still (tune on a real phone).

## 15. Familiar routes

The map can learn where the wearer usually walks, so caregivers are told when they are far from it ([[PROTOCOL]] 6.8, [[0009-familiar-routes|ADR-0009]]). **Admin > Device > Familiar routes** (owner only) holds the switch, three numbers (walks before a route is familiar, metres, minutes), **Load sample walks (demo)**, **Delete all route data** (press twice) and the list of frequent places, each with a box to name it. On the map, familiar routes are a light blue corridor and frequent places are orange markers (hover for the name). Departures arrive as a warning in the alert feed ("Away from familiar routes") and in Telegram.

Privacy is the design: the owner's switch starts on, but it records nothing until the wearer says yes; it keeps only 28 m squares and days, never a trail with times; it deletes after 30 days; the wearer can delete everything at any moment; and removing the wearer's phone deletes it too.

## 16. The wearer's guided setup

The wearer's phone is set up by a person who cannot see the screen, so it is a chat guide, not a form ([[PROTOCOL]] 6.9). The owner makes a code in Admin and gets a link; the wearer opens it, or sends `/initialize`. Numbered buttons (press 1 or 2) and optional voice messages carry the rest: voice or text, sharing the location, usual routes, and a big SOS button that asks to be confirmed. Plain words and no symbols, because a screen reader reads every character aloud.
