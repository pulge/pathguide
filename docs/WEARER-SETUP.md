---
title: "Setting up the wearer's phone: a screen-by-screen guide"
type: guide
tags: [pathguide, setup, wearer, accessibility]
created: 2026-11-24
updated: 2026-11-24
related:
  - "[[DEMO-KIT]]"
  - "[[DEPLOY]]"
  - "[[PROTOCOL]]"
  - "[[0008-wearer-phone-location-via-telegram]]"
---

# Setting up the wearer's phone: a screen-by-screen guide

For the person helping (the owner or a caregiver, who can see the screen). It takes about 5 minutes and sets up the wearer's phone so the map shows where they are, with an SOS button they can use. The wearer's phone then guides itself, with numbered buttons and optional voice messages, so a blind wearer can do most of it alone. Nothing here has been tried with a real screen reader yet: do the first setup together with the wearer.

## What you need

- The PathGuide app open on your screen (the link, or `http://localhost:8787/`).
- The wearer's phone with **Telegram** installed and signed in.
- A few minutes outdoors at the end, to test the location.

## Part 1. On your screen: make the setup link

| # | You see | You do |
|---|---|---|
| 1 | The map and a panel with the chip **Not live**, the headline **No one is live** (until a phone shares its location), and the tag **No sign-in** (on your own PC the tag says **This computer**). At the top of the panel: **Admin** | Press **Admin** |
| 2 | A window titled **Admin** with three tabs: **Setup**, **Caregivers**, **Device** | Press the **Caregivers** tab |
| 3 | A list of caregivers and phones. Further down, the heading **Wearer's phone** with the line "No phone is paired as the wearer's" | Scroll down to it |
| 4 | A button **Make a wearer code** | Press it |
| 5 | A large **6-digit code**, and a line "Easiest: open this link on the wearer's phone and tap Start" with a link `https://t.me/...`. The message at the bottom says the code works once, for 10 minutes | Send the link to the wearer's phone (any messenger or email), or open it from the wearer's phone |

If the link does not show, the bot has not finished starting: wait a few seconds, close Admin and open it again. You can use the 6 digits instead (Part 2, "If you have no link").

## Part 2. On the wearer's phone: the guide takes over

Each message has numbered buttons, one per line. A screen reader reads them aloud; the buttons say "1. ...", "2. ...".

| # | The phone shows | Press |
|---|---|---|
| 1 | Open the link. Telegram opens the PathGuide bot with a **START** button | **Start** |
| 2 | "This phone is now paired as the wearer's phone." Then "Welcome to PathGuide setup..." with two buttons (and a voice message) | **1. Voice guidance on** (a voice message comes with each step) or **2. Text only** |
| 3 | "This phone is paired. Step 2. Sharing your location..." with buttons **1. I started sharing**, **2. Read this again**, **3. I need help** | Do the next row, then come back |
| 4 | In this chat, open the **plus** button (iPhone) or the **paperclip** (Android), choose **Location**, then **Share My Live Location**, and choose **for 8 hours**. **Not** "Send My Current Location" | Allow the permissions it asks for (see the table below) |
| 5 | The bot answers "Your location is being shared. Your caregivers can now see where you are." and moves on by itself | Nothing |
| 6 | (Shown while the owner's route learning switch is on, which it is by default) "Step 3. Usual routes..." with **1. Yes, learn my routes** and **2. No, do not** | The wearer's own choice. It is their yes |
| 7 | "Last step. Asking for help..." A big button is now at the bottom of the chat: **SOS - ask for help**, with **Repeat setup guide** and **Stop sharing location** | **1. I understand** |
| 8 | "Setup finished. This phone is paired. Your location is shared..." | Done |

**Permissions to allow** (the wording varies a little by phone):

| Phone | Allow |
|---|---|
| iPhone | Location for Telegram: **Always**, with **Precise Location** on. Settings > General > Background App Refresh on, and Low Power Mode off |
| Android | Location for Telegram: **Allow all the time**, with **Use precise location** on. Battery for Telegram: **Unrestricted** |

**If you have no link:** on the wearer's phone open the PathGuide bot, send `/initialize`, then press **2. Text only** or **1. Voice guidance on**, and when it asks, send just the 6 digits from Admin as a message. The code works once, for 10 minutes. If it expires, press **Make a wearer code** again.

## Part 3. Back on your screen: check it worked

| # | You see | It means |
|---|---|---|
| 1 | Admin, **Caregivers** tab, **Wearer's phone**: "*Name* is the wearer's phone. Sharing live location; last update 5 s ago." | The phone is paired and sharing |
| 2 | The map shows a pin where the wearer is, and the chip changes from **Not live** to **Live** | The position is arriving. The pin follows the wearer's phone, not the band |
| 3 | If the band is not connected yet, the headline says **Band not connected** while the pin still moves | Normal: the phone gives the location, the band gives obstacle alerts |

**Test the SOS together** (tell the wearer first): on the wearer's phone press **SOS - ask for help**, then **1. Send S O S now**. Caregivers get "SOS: the PathGuide user is asking for help!" in Telegram with the location, and the app shows a red SOS block. Press **I'm responding** in Telegram, or **Acknowledge SOS** in the app. To cancel instead, press **2. Cancel**.

**Test the location with the screen locked:** the steps are in [[DEMO-KIT]] and [[INTEGRATION]] ("The locked-screen location test").

## If something goes wrong

| What happens | What to do |
|---|---|
| "That wearer code did not work" | The code expired or was used. In Admin press **Make a wearer code** again and open the new link |
| The wearer sends `/wearer` and nothing else | Send `/wearer`, a space, then the 6 digits. Or use `/initialize` and send only the digits |
| "I have not received your location yet" | The wearer chose "Send My Current Location". Choose **Share My Live Location** instead, then press **1** again |
| The pin stops when the phone is locked | Check the permissions in the table above (Always or Allow all the time, Precise, battery Unrestricted) |
| The buttons stopped answering after a restart | Send `/initialize`, or press the bottom button **Repeat setup guide** |
| Start again from the beginning | Wearer: send `/unwearer`. Or you: Admin, Caregivers, **Remove the wearer's phone**. Then make a new code |
| Stop sharing | Wearer: press **Stop sharing location** (and stop the share in Telegram) |

Removing the wearer's phone also deletes any routes the map learned, because the wearer's yes goes with them.
