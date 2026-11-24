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

## What is deployed now (2026-11-24)

| What | Where |
|---|---|
| The app | https://pathguide-njsr.onrender.com (Render, free plan, service `pathguide`, workspace "My Workspace") |
| Built from | the `main` branch of the private GitHub repo `pulge/pathguide`, through the Blueprint `pathguide` (`render.yaml`). **Every push to `main` redeploys it** in about a minute |
| Settings | set in the Render dashboard, Environment: `PATHGUIDE_BOT_TOKEN` (entered by the owner), `PATHGUIDE_DEVICE_KEY` and `PATHGUIDE_PAIR_CODE` (generated), `PATHGUIDE_AUTH_MODE=open`, `PATHGUIDE_LISTEN_HOST=0.0.0.0`, `PATHGUIDE_FAKE_DEVICE=false` (no simulated wearer) |
| Kept awake by | an UptimeRobot monitor (free plan): HTTP(s), `https://pathguide-njsr.onrender.com/health`, every 5 minutes. It emails the owner if the address stops answering. Its checks use HEAD, which the bot answers like GET without a body |
| Data | **no simulated wearer**: with nobody sharing a live location the map shows no wearer, the chip says **Not live** and the panel says "No one is live". The pin appears when a real phone shares (pair it as in [[WEARER-SETUP]]), or when you switch the simulated wearer on. Pairings and settings are not kept across a restart (no disk) |

Look at it from the command line (after `render login`):

```
render services
render deploys list srv-dc2du9u8bjmc73fd3jpg
render logs -r srv-dc2du9u8bjmc73fd3jpg --limit 50
```

To go back to an earlier version: Render dashboard, the service, **Deploys**, pick an earlier one and **Rollback**; or `git revert` the commit and push. To switch it off: dashboard, the service, **Settings**, **Suspend**. The bot token is used by one copy at a time: keep the local bot and the local container stopped while the Render service runs.

## A. A public link in two minutes, from your PC

1. Stop any PathGuide bot that is running with the same bot token (Ctrl+C in its window). A Telegram token can be used by one copy at a time.
2. Start Docker Desktop. In the repository folder, in PowerShell:

   ```
   docker build -t pathguide .
   docker run -d --name pathguide -p 8787:8787 --env-file .env -e PATHGUIDE_AUTH_MODE=open -e PATHGUIDE_LISTEN_HOST=0.0.0.0 pathguide
   ```

3. Open `http://localhost:8787/`. The map shows the simulated wearer walking, with a **Simulated wearer** tag and **No sign-in**. With the simulated wearer off, it says **No one is live** and draws no pin. Under Alerts, the test buttons (**Trigger SOS**, **Obstacle**, **Low battery**) raise simulated alerts that reach Telegram and the alert feed for real.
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

The free plan sleeps after 15 minutes without a visit, so keep a pinger on `/health` (see "What is deployed now").

## Showing the two features

1. **Where the wearer is:** pair a real phone as in [[WEARER-SETUP]] and the pin follows it. To show a moving pin with nobody on a phone, switch the simulated wearer on: in the Render dashboard set `PATHGUIDE_FAKE_DEVICE` to `true` (locally, drop `-e PATHGUIDE_FAKE_DEVICE=false` or use `start --fake-device`).
2. **The map learns the routes:** Admin, then Device, then Familiar routes (it is on by default): press **Load sample walks (demo)**. The map draws the familiar route in blue and a frequent place in orange.
3. **Being told when the wearer leaves them:** start the container without the simulated wearer by adding `-e PATHGUIDE_FAKE_DEVICE=false` to the `docker run` command, set minutes to 0 in the same Admin section, then run `python tools/pathguide.py send position 14.61 121.05`. Caregivers get "Away from familiar routes" in Telegram and in the app's alert feed.

## Settings

They are environment variables, the same names as in `.env.example`. The container needs `PATHGUIDE_BOT_TOKEN` and `PATHGUIDE_DEVICE_KEY`; `PATHGUIDE_AUTH_MODE=open` is what removes the sign-in (see [[RUN-AND-TEST]], "Do I have to sign in?").
