"""All caregiver-facing text in one place (translate here)."""

# All caregiver-facing text in one place so it can be translated to Filipino.
TEXT = {
    "need_code": "Hi! To receive PathGuide alerts, send:\n/start <pairing code>",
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
    "no_fix": "No GPS location yet.",
    "where": "Last known location ({ago}, {time}):\n{link}",
    "sos": "🚨 SOS: the PathGuide user is asking for help!\nTime: {time}\n{loc}",
    "sos_reminder": "🚨 SOS REMINDER {n}/{max}: no one has responded yet.\n{loc}",
    "sos_loc": "Location ({ago}): {link}",
    "sos_noloc": "Location: unknown (no GPS fix yet)",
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
               "Battery: {batt}\nGPS: {gps}\nActive SOS: {sos}\nCaregivers paired: {n}"),
}
