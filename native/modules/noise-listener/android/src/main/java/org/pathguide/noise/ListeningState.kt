package org.pathguide.noise

import android.os.SystemClock

/** Per-session state. A late completion from an old session cannot overwrite a new one. */
class ListeningState(val relayUrl: String = "") {
  var running = false
  var calibrated = false
  var message = "Stopped"
  var relay = false
  var band = false
  var audio = false
  var checkedAt = -1L
  var dbfs = -90.0
  var baseline = -90.0
  var lastEvent = ""
  @Synchronized fun update(block: ListeningState.() -> Unit) { block() }
  @Synchronized fun snapshot(): Map<String, Any> = mapOf(
    "running" to running, "calibrated" to calibrated, "message" to message,
    "relayUrl" to relayUrl, "relay" to relay, "band" to band, "audio" to audio,
    "healthAgeMs" to if (checkedAt < 0) -1L else SystemClock.elapsedRealtime() - checkedAt,
    "dbfs" to dbfs, "baseline" to baseline, "lastEvent" to lastEvent
  )
}
