"""All caregiver-facing text in one place (translate here)."""

# All caregiver-facing text in one place so it can be translated to Filipino.
TEXT = {
    # --- guided setup for the wearer's phone (alerts/pathguide_alerts/onboarding.py). Short, plain, no symbols: a screen reader reads it aloud.
    "ob_welcome": "Welcome to PathGuide setup. I will guide you in a few short steps. At each step, press a numbered button. Press 1 if you want me to also send a voice message at each step. Press 2 for text only.",
    "ob_welcome_1": "1. Voice guidance on",
    "ob_welcome_2": "2. Text only",
    "ob_linked": "This phone is now paired as the wearer's phone.",
    "ob_code": "Step 1. Pairing this phone. Ask the person who set up PathGuide for the 6 digit code. Then send just the 6 digits here, as a message. Or ask them to send you a setup link, and tap it.",
    "ob_code_1": "1. Read this again",
    "ob_code_2": "2. I need help",
    "ob_code_help": "The person who set up PathGuide opens the PathGuide app, goes to Admin, then Caregivers, then Wearer's phone, and presses Make a wearer code. They give you the 6 digits, or a link to tap. The code works once, for 10 minutes. If it has expired, ask for a new one.",
    "ob_location": "This phone is paired. Step 2. Sharing your location. In this chat, open the plus button or the paperclip. Choose Location. Then choose Share My Live Location, and choose for 8 hours. Do not choose Send My Current Location. When it works, I will tell you. Then press 1.",
    "ob_location_1": "1. I started sharing",
    "ob_location_2": "2. Read this again",
    "ob_location_3": "3. I need help",
    "ob_location_help": "On an iPhone, tap the plus button next to the message box, choose Location, then Share My Live Location. On Android, tap the paperclip, choose Location, then Share My Live Location. Allow Telegram to use your location, always, with precise location on. Ask a helper if you get stuck.",
    "ob_location_wait": "I have not received your location yet. Make sure you chose Share My Live Location, and not Send My Current Location. Then press 1 again.",
    "ob_location_ok": "Your location is being shared. Your caregivers can now see where you are.",
    "ob_routes": "Step 3. Usual routes. PathGuide can remember the places you walk often, as a rough map, and tell your caregivers if you are far from your usual routes. It never keeps a trail with times, and it deletes everything after 30 days. You can stop it and delete it at any time. Press 1 to say yes. Press 2 to say no.",
    "ob_routes_1": "1. Yes, learn my routes",
    "ob_routes_2": "2. No, do not",
    "ob_routes_yes": "Thank you. PathGuide will learn your usual routes. To stop it and delete everything, send forget routes, or ask the owner.",
    "ob_routes_no": "OK. No routes will be learned.",
    "ob_sos": "Last step. Asking for help. At the bottom of this chat there is now a big S O S button. Press it, then press 1 to confirm, and your caregivers are told at once, with your location. There are two more buttons: Repeat setup guide, and Stop sharing location. Press 1 when you understand.",
    "ob_sos_1": "1. I understand",
    "ob_sos_2": "2. Read this again",
    "ob_keyboard": "The S O S button is now at the bottom of this chat.",
    "ob_done": "Setup finished. This phone is paired. Your location is shared. To ask for help, press the S O S button at the bottom. To hear this guide again, press Repeat setup guide. Stay safe.",
    "ob_sos_confirm": "Send an S O S to your caregivers now? Press 1 to send it. Press 2 to cancel.",
    "ob_sos_confirm_1": "1. Send S O S now",
    "ob_sos_confirm_2": "2. Cancel",
    "ob_sos_cancelled": "Cancelled. No S O S was sent.",
    "ob_kb_sos": "SOS - ask for help",
    "ob_kb_repeat": "Repeat setup guide",
    "ob_kb_stop": "Stop sharing location",
    "wearer_paired": ("This Telegram account is paired as the PathGuide wearer's phone. "
                      "Location you share here will be visible to the paired caregivers.\n\n"
                      "To begin, open Attach > Location > Share My Live Location in this chat. "
                      "Allow precise and background location in your phone settings. Carry this phone with you. "
                      "A one-time location pin does not track your walk.\n\n"
                      "To ask your caregivers for help from this phone, send /sos. You can stop sharing in Telegram, or send /stoplocation to stop PathGuide accepting updates "
                      "from this live share. Send /unwearer to disconnect this account and clear the current position. "
                      "Pairing as wearer does not make you a caregiver or admin."),
    "wearer_sos_sent": "SOS sent. Your caregivers have been told, and they are reminded until one of them responds.",
    "wearer_sos_nobody": "SOS could not be sent: no caregiver is paired with PathGuide yet. Ask the owner to pair one.",
    "wearer_usage": ("To pair this phone as the wearer's, send /wearer and the 6-digit code in one message, like this:\n/wearer <code>\n"
                     "Type the number in place of <code>, without the brackets. For example: /wearer 123456\n"
                     "The owner makes the code in the app: Admin > Caregivers > Wearer's phone > Make a wearer code."),
    "wearer_sharing": ("Live location received. Your caregivers can now see where you are on the map. "
                       "Keep sharing on and keep this phone with you. Send /stoplocation to stop."),
    "route_departure": "⚠️ The wearer has been away from their familiar routes for {minutes} min, about {meters} m from the nearest one.\n{loc}",
    "routes_not_enabled": "The owner has not turned route learning on yet. Ask them to switch it on in the app (Admin > Device > Familiar routes), then send /learnroutes again.",
    "routes_consent": ("OK. PathGuide will now remember the places you walk, as a rough map, so your caregivers are told if you are far from your usual routes. "
                       "It keeps only a rough map of where you walked and the day, never a trail with times, and deletes it after 30 days. "
                       "Send /forgetroutes at any time to stop it and delete everything."),
    "routes_forgotten": "Done. PathGuide stopped learning your routes and deleted everything it had.",
    "wearer_bad_code": ("That wearer code did not work. Check that you typed /wearer, a space, then all 6 digits, with no brackets. "
                        "If it was right, the code may have expired or been used: ask the owner for a new one in Admin > Caregivers > Wearer's phone. It works once, for 10 minutes."),
    "wearer_save_failed": "The wearer setting could not be saved. Please try again or ask the owner to check the bot's data folder.",
    "wearer_live_needed": "Please choose Share My Live Location, not Send My Current Location. A single pin cannot provide ongoing tracking.",
    "wearer_stopped": "PathGuide has stopped accepting updates from this live share. Caregivers may still see the last known position and its age. Also stop sharing in Telegram. To resume, send a new Live Location message.",
    "wearer_removed": "This account is no longer the wearer's location source. The current position was cleared. Stop the Live Location share in Telegram too.",
    "need_code": ("Hi! To receive PathGuide alerts, send /start and the pairing code in one message, like this:\n/start <pairing code>\n"
                  "Type the number you were given in place of <pairing code>, without the brackets. For example: /start 123456"),
    "bad_code": "That pairing code is incorrect.",
    "paired": ("You're now paired with PathGuide, {name}. You'll get SOS, "
               "offline and low-battery alerts here.\n\n{help}"),
    "already": "You're already paired.",
    "joined": "{name} is now receiving PathGuide alerts.",
    "not_paired": "You're not paired yet. Send /start <pairing code>.",
    "unpaired": "You've been unpaired and won't receive alerts anymore.",
    "pair_locked": "Too many wrong pairing codes. Try again in {mins} minutes.",
    "app_code": ("📱 Guardian app code: {code}\nType it into the PathGuide app within {mins} "
                 "minutes. It works once. Don't share it."),
    "help": ("Commands:\n/where - last known location\n/track - live location "
             "on a map\n/stoptrack - stop live location\n/status - device "
             "status\n/appcode - code to sign in to the guardian app\n"
             "/unpair - stop receiving alerts"),
    "no_fix": "No wearer location yet.",
    "where": "Last known location ({ago}, {time}):\n{link}",
    "sos": "🚨 SOS: the PathGuide user is asking for help!\nTime: {time}\n{loc}",
    "sos_reminder": "🚨 SOS REMINDER {n}/{max}: no one has responded yet.\n{loc}",
    "sos_loc": "Location ({ago}): {link}",
    "sos_noloc": "Location: unknown (no wearer position yet)",
    "ack_button": "✅ I'm responding",
    "acked": "✅ {name} is responding to the SOS ({time}).",
    "ack_thanks": "Thanks. Other caregivers have been told.",
    "ack_done": "Already handled by {name}.",
    "ack_old": "This SOS is no longer active.",
    "sos_unanswered": "⚠️ The SOS was sent {n} times with no response. Please check on the user.",
    "offline": "⚠️ PathGuide has been offline for {ago}.\n{loc}",
    "online": "✅ PathGuide is back online.",
    "low_batt": "🔋 PathGuide battery is low ({pct}%).",
    "hazard_obstacle_close": "⚠️ Obstacle warning: PathGuide alerted the wearer to something {near}.",
    "mock_tag": "[TEST] ",
    "admin_test": "✅ Test message from the PathGuide admin page. If you can read this, caregiver alerts work.",
    "admin_made": "You are the PathGuide owner: the first caregiver to pair is always an admin and cannot be removed.",
    "owner_cannot_unpair": "You are the PathGuide owner, so you cannot unpair yourself: that would remove the only admin who can never be removed.",
    "you_are_admin": "You are now a PathGuide admin ({by} made you one). You can open Admin in the guardian app.",
    "you_not_admin": "You are no longer a PathGuide admin.",
    "track_start": "Live location started for {mins} minutes. Use /stoptrack to stop.",
    "track_stop": "Live location stopped.",
    "track_none": "Live location isn't running.",
    "status": ("PathGuide status\nDevice: {state}\nLast signal: {seen}\n"
               "Band battery: {batt}\nLocation: {gps}\nActive SOS: {sos}\nCaregivers paired: {n}"),
}
