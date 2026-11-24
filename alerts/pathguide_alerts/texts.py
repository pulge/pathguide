"""All caregiver-facing text in one place (translate here)."""

# All text the bot sends, in one place, so it can be translated to Filipino.
#
# Two styles, on purpose:
#   * Caregiver messages (sighted people) use an icon at the start of each message and short lines, so they scan fast.
#   * Wearer messages (the "ob_" guide and the "wearer_" and "routes_" replies) are plain text with line breaks and NO emoji:
#     the wearer may use a screen reader, which reads an emoji aloud by its name ("police car light"). A test keeps "ob_" ASCII.
#     If you change an "ob_" text, run: python tools/make_voice_prompts.py (the voice clips are made from these words).
TEXT = {
    # --- guided setup for the wearer's phone (alerts/pathguide_alerts/onboarding.py). Short, plain, no symbols: a screen reader reads it aloud.
    "ob_welcome": "Welcome to PathGuide setup.\n\nI will guide you in a few short steps. At each step, press a numbered button.\n\nPress 1 if you want me to also send a voice message at each step.\nPress 2 for text only.",
    "ob_welcome_1": "1. Voice guidance on",
    "ob_welcome_2": "2. Text only",
    "ob_linked": "This phone is now paired as the wearer's phone.",
    "ob_code": "Step 1. Pairing this phone.\n\nAsk the person who set up PathGuide for the 6 digit code. Then send just the 6 digits here, as a message.\n\nOr ask them to send you a setup link, and tap it.",
    "ob_code_1": "1. Read this again",
    "ob_code_2": "2. I need help",
    "ob_code_help": "The person who set up PathGuide opens the PathGuide app, goes to Admin, then Caregivers, then Wearer's phone, and presses Make a wearer code.\n\nThey give you the 6 digits, or a link to tap.\nThe code works once, for 10 minutes. If it has expired, ask for a new one.",
    "ob_location": "This phone is paired. Step 2. Sharing your location.\n\nIn this chat, open the plus button or the paperclip.\nChoose Location.\nThen choose Share My Live Location, and choose for 8 hours.\nDo not choose Send My Current Location.\n\nWhen it works, I will tell you. Then press 1.",
    "ob_location_1": "1. I started sharing",
    "ob_location_2": "2. Read this again",
    "ob_location_3": "3. I need help",
    "ob_location_help": "On an iPhone, tap the plus button next to the message box, choose Location, then Share My Live Location.\n\nOn Android, tap the paperclip, choose Location, then Share My Live Location.\n\nAllow Telegram to use your location, always, with precise location on. Ask a helper if you get stuck.",
    "ob_location_wait": "I have not received your location yet.\n\nMake sure you chose Share My Live Location, and not Send My Current Location. Then press 1 again.",
    "ob_location_ok": "Your location is being shared. Your caregivers can now see where you are.",
    "ob_routes": "Step 3. Usual routes.\n\nPathGuide can remember the places you walk often, as a rough map, and tell your caregivers if you are far from your usual routes.\nIt never keeps a trail with times, and it deletes everything after 30 days.\nYou can stop it and delete it at any time.\n\nPress 1 to say yes. Press 2 to say no.",
    "ob_routes_1": "1. Yes, learn my routes",
    "ob_routes_2": "2. No, do not",
    "ob_routes_yes": "Thank you. PathGuide will learn your usual routes. To stop it and delete everything, send forget routes, or ask the owner.",
    "ob_routes_no": "OK. No routes will be learned.",
    "ob_sos": "Last step. Asking for help.\n\nAt the bottom of this chat there is now a big S O S button. Press it, then press 1 to confirm, and your caregivers are told at once, with your location.\n\nThere are two more buttons: Repeat setup guide, and Stop sharing location.\n\nPress 1 when you understand.",
    "ob_sos_1": "1. I understand",
    "ob_sos_2": "2. Read this again",
    "ob_keyboard": "The S O S button is now at the bottom of this chat.",
    "ob_done": "Setup finished.\n\nThis phone is paired. Your location is shared.\nTo ask for help, press the S O S button at the bottom.\nTo hear this guide again, press Repeat setup guide.\n\nStay safe.",
    "ob_sos_confirm": "Send an S O S to your caregivers now?\n\nPress 1 to send it.\nPress 2 to cancel.",
    "ob_sos_confirm_1": "1. Send S O S now",
    "ob_sos_confirm_2": "2. Cancel",
    "ob_sos_cancelled": "Cancelled. No S O S was sent.",
    "ob_kb_sos": "SOS - ask for help",
    "ob_kb_repeat": "Repeat setup guide",
    "ob_kb_stop": "Stop sharing location",

    # --- replies to the wearer's phone (plain text, line breaks, no emoji: see the note at the top)
    "wearer_paired": ("This Telegram account is paired as the PathGuide wearer's phone.\n"
                      "Location you share here will be visible to the paired caregivers.\n\n"
                      "To begin: open Attach > Location > Share My Live Location in this chat.\n"
                      "Allow precise and background location in your phone settings, and carry this phone with you.\n"
                      "A one-time location pin does not track your walk.\n\n"
                      "To ask your caregivers for help from this phone, send /sos.\n"
                      "To stop sharing, stop it in Telegram, or send /stoplocation to stop PathGuide accepting updates from this live share.\n"
                      "To disconnect this account and clear the current position, send /unwearer.\n\n"
                      "Pairing as wearer does not make you a caregiver or admin."),
    "wearer_sos_sent": "SOS sent.\nYour caregivers have been told, and they are reminded until one of them responds.",
    "wearer_sos_nobody": "SOS could not be sent: no caregiver is paired with PathGuide yet.\nAsk the owner to pair one.",
    "wearer_usage": ("To pair this phone as the wearer's, send /wearer and the 6-digit code in one message, like this:\n\n/wearer <code>\n\n"
                     "Type the number in place of <code>, without the brackets.\nFor example: /wearer 123456\n\n"
                     "The owner makes the code in the app: Admin > Caregivers > Wearer's phone > Make a wearer code."),
    "wearer_sharing": ("Live location received.\nYour caregivers can now see where you are on the map.\n\n"
                       "Keep sharing on and keep this phone with you.\nSend /stoplocation to stop."),
    "routes_not_enabled": "The owner has not turned route learning on yet.\nAsk them to switch it on in the app (Admin > Device > Familiar routes), then send /learnroutes again.",
    "routes_consent": ("OK.\n\nPathGuide will now remember the places you walk, as a rough map, so your caregivers are told if you are far from your usual routes.\n"
                       "It keeps only a rough map of where you walked and the day, never a trail with times, and deletes it after 30 days.\n\n"
                       "Send /forgetroutes at any time to stop it and delete everything."),
    "routes_forgotten": "Done.\nPathGuide stopped learning your routes and deleted everything it had.",
    "wearer_bad_code": ("That wearer code did not work.\n\nCheck that you typed /wearer, a space, then all 6 digits, with no brackets.\n"
                        "If it was right, the code may have expired or been used: ask the owner for a new one in Admin > Caregivers > Wearer's phone.\nIt works once, for 10 minutes."),
    "wearer_save_failed": "The wearer setting could not be saved.\nPlease try again, or ask the owner to check the bot's data folder.",
    "wearer_live_needed": "Please choose Share My Live Location, not Send My Current Location.\nA single pin cannot provide ongoing tracking.",
    "wearer_stopped": ("PathGuide has stopped accepting updates from this live share.\n"
                       "Caregivers may still see the last known position and its age.\n\n"
                       "Also stop sharing in Telegram. To resume, send a new Live Location message."),
    "wearer_removed": ("This account is no longer the wearer's location source.\n"
                       "The current position was cleared.\n\n"
                       "Stop the Live Location share in Telegram too."),

    # --- caregivers (an icon first, then short lines)
    "need_code": ("👋 Hi! To receive PathGuide alerts, send /start and the pairing code in one message, like this:\n\n/start <pairing code>\n\n"
                  "Type the number you were given in place of <pairing code>, without the brackets.\nFor example: /start 123456"),
    "bad_code": "❌ That pairing code is incorrect.",
    "paired": ("✅ You're now paired with PathGuide, {name}.\n"
               "You'll get SOS, offline and low-battery alerts here.\n\n{help}"),
    "already": "ℹ️ You're already paired.",
    "joined": "👤 {name} is now receiving PathGuide alerts.",
    "not_paired": "🔒 You're not paired yet.\nSend /start <pairing code>.",
    "unpaired": "👋 You've been unpaired and won't receive alerts anymore.",
    "pair_locked": "⛔ Too many wrong pairing codes.\nTry again in {mins} minutes.",
    "app_code": ("📱 Guardian app code: {code}\n\nType it into the PathGuide app within {mins} minutes.\n"
                 "It works once. Don't share it."),
    "help": ("🤖 PathGuide commands\n\n"
             "📍 /where - last known location\n"
             "🗺️ /track - live location on a map\n"
             "⏹️ /stoptrack - stop live location\n"
             "📊 /status - device status\n"
             "📱 /appcode - code to sign in to the guardian app\n"
             "🔑 /makeadmin - make a caregiver an admin (admins)\n"
             "👑 /makeowner - hand ownership to another caregiver (owner)\n"
             "🚪 /unpair - stop receiving alerts"),
    "no_fix": "📍 No wearer location yet.",
    "where": "📍 Last known location ({ago}, {time}):\n{link}",
    "sos": "🚨 SOS: the PathGuide user is asking for help!\n\n🕒 Time: {time}\n{loc}",
    "sos_reminder": "🚨 SOS REMINDER {n}/{max}\nNo one has responded yet.\n\n{loc}",
    "sos_loc": "📍 Location ({ago}): {link}",
    "sos_noloc": "📍 Location: unknown (no wearer position yet)",
    "ack_button": "✅ I'm responding",
    "acked": "✅ {name} is responding to the SOS ({time}).",
    "ack_thanks": "Thanks. Other caregivers have been told.",
    "ack_done": "Already handled by {name}.",
    "ack_old": "This SOS is no longer active.",
    "sos_unanswered": "⚠️ The SOS was sent {n} times with no response.\nPlease check on the user.",
    "offline": "📴 PathGuide has been offline for {ago}.\n\n{loc}",
    "online": "✅ PathGuide is back online.",
    "low_batt": "🔋 PathGuide battery is low ({pct}%).",
    "hazard_obstacle_close": "🚧 Obstacle warning\nPathGuide alerted the wearer to something {near}.",
    "hazard_vehicle_ahead": "🚗 Possible vehicle nearby\nThe PathGuide camera AI saw what may be a vehicle near the wearer.\nIt is an AI guess, so please check on them if you can.",
    "hazard_stairs_ahead": "🪜 Possible stairs or a drop ahead\nThe PathGuide camera AI saw what may be stairs or a drop ahead of the wearer.\nIt is an AI guess, so please check on them if you can.",
    "hazard_crowd_ahead": "👥 Possible crowd ahead\nThe PathGuide camera AI saw what may be a crowded place ahead of the wearer.\nIt is an AI guess, so please check on them if you can.",
    "route_departure": "🧭 The wearer has been away from their familiar routes for {minutes} min, about {meters} m from the nearest one.\n\n{loc}",
    "mock_tag": "[TEST] ",
    "admin_test": "✅ Test message from the PathGuide admin page.\nIf you can read this, caregiver alerts work.",
    "admin_made": "👑 You are the PathGuide owner: the first caregiver to pair is always an admin and cannot be removed.",
    "owner_cannot_unpair": ("🚫 You are the PathGuide owner, so you cannot unpair yourself: that would remove the only admin who can never be removed.\n\nTo leave, hand ownership to another caregiver first: send /makeowner."),
    "you_are_admin": "🔑 You are now a PathGuide admin ({by} made you one).\nYou can open Admin in the guardian app.",
    "role_pick_owner": "👑 Hand over ownership\n\nWho should be the new owner? The new owner can remove admins and change the pair code, and you will stay an admin.\n\nChoose a caregiver:",
    "role_pick_admin": "🔑 Make an admin\n\nChoose a caregiver to give the Admin page:",
    "role_nobody": "ℹ️ There is no one else to choose: no other caregiver is paired.",
    "role_nobody_admin": "ℹ️ Everyone who is paired is already an admin.",
    "role_owner_only": "🚫 Only the owner can do that.",
    "role_admin_only": "🚫 Only an admin can do that.",
    "role_confirm_owner": "⚠️ Make {name} the owner?\n\nYou will stay an admin and will then be able to /unpair. Only the new owner can undo this.",
    "role_confirm_yes": "Yes, make {name} the owner",
    "role_confirm_no": "No, cancel",
    "role_cancelled": "ℹ️ Cancelled. Nothing changed.",
    "role_gone": "ℹ️ That caregiver is no longer paired.",
    "owner_done": "✅ {name} is now the PathGuide owner.\nYou are still an admin, and you can now /unpair.",
    "owner_new": "👑 You are now the PathGuide owner ({by} handed it to you).\nYou are always an admin. To leave, hand ownership on with /makeowner.",
    "admin_done": "✅ {name} is now an admin.",
    "you_not_admin": "ℹ️ You are no longer a PathGuide admin.",
    "track_start": "🗺️ Live location started for {mins} minutes.\nUse /stoptrack to stop.",
    "track_stop": "⏹️ Live location stopped.",
    "track_none": "ℹ️ Live location isn't running.",
    "status": ("📊 PathGuide status\n\n"
               "📶 Device: {state}\n"
               "🕒 Last signal: {seen}\n"
               "{batt}"
               "📍 Location: {gps}\n"
               "🆘 Active SOS: {sos}\n"
               "👥 Caregivers paired: {n}"),
}
