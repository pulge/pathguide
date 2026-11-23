---
title: "Deploy PathGuide"
type: guide
tags: [pathguide, deploy, docker, render]
created: 2026-11-24
updated: 2026-11-24
related:
  - "[[DEMO-KIT]]"
  - "[[RUN-AND-TEST]]"
  - "[[0007-deployment-and-device-integration]]"
---

# Deploy PathGuide

The app as it runs today, in one container: the alert bot, the guardian app and the simulated wearer, with **no sign-in** (whoever opens the link is let in as the owner). The two features to show are the map with the wearer's position, and the map learning the wearer's routes.

## A. A public link in two minutes, from your PC

1. Stop any PathGuide bot that is running with the same bot token (Ctrl+C in its window). A Telegram token can be used by one copy at a time.
2. Start Docker Desktop. In the repository folder, in PowerShell:

   ```
   docker build -t pathguide .
   docker run -d --name pathguide -p 8787:8787 --env-file .env -e PATHGUIDE_AUTH_MODE=open -e PATHGUIDE_LISTEN_HOST=0.0.0.0 pathguide
   ```

3. Open `http://localhost:8787/`. The map shows the simulated wearer walking, with a **Simulated wearer** tag and **No sign-in**. Under Alerts, the test buttons (**Trigger SOS**, **Obstacle**, **Low battery**) raise simulated alerts that reach Telegram and the alert feed for real.
4. For a public https link, in a second window:

   ```
   cloudflared tunnel --url http://localhost:8787
   ```

   Copy the `https://...trycloudflare.com` address it prints and open it on any phone.

Stop it with `docker rm -f pathguide`. After a change, run `docker rm -f pathguide`, then the two commands in step 2 again.

## B. Always on, on Render

1. Push the repository to GitHub: `git push origin main`.
2. In the Render dashboard (dashboard.render.com): **New**, **Blueprint**, connect GitHub, pick this repository, **Apply**. Render reads `render.yaml`, asks for `PATHGUIDE_BOT_TOKEN` (paste your token), and generates the device key and pair code.
3. After about 5 minutes open the https address Render shows.

The free plan sleeps after 15 minutes without a visit: open the link a minute before you present.

## Showing the two features

1. **Where the wearer is:** the map follows the simulated wearer. With a real phone, pair it as in [[DEMO-KIT]] and the pin follows the phone.
2. **The map learns the routes:** Admin, then Device, then Familiar routes: switch it on, press **Load sample walks (demo)**. The map draws the familiar route in blue and a frequent place in orange.
3. **Being told when the wearer leaves them:** start the container without the simulated wearer by adding `-e PATHGUIDE_FAKE_DEVICE=false` to the `docker run` command, set minutes to 0 in the same Admin section, then run `python tools/pathguide.py send position 14.61 121.05`. Caregivers get "Away from familiar routes" in Telegram and in the app's alert feed.

## Settings

They are environment variables, the same names as in `.env.example`. The container needs `PATHGUIDE_BOT_TOKEN` and `PATHGUIDE_DEVICE_KEY`; `PATHGUIDE_AUTH_MODE=open` is what removes the sign-in (see [[RUN-AND-TEST]], "Do I have to sign in?").
