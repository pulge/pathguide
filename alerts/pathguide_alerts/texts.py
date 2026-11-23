"""All caregiver-facing text in one place (translate here)."""

# All caregiver-facing text in one place so it can be translated to Filipino.
TEXT = {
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
