package org.pathguide.noise

import java.util.LinkedHashSet

data class LanEvent(
  val id: String,
  val type: String,
  val acked: Boolean,
  val title: String,
)

data class LanAlertDiff(
  val newSos: LanEvent?,
  val newWarnings: List<LanEvent>,
)

/**
 * Pure event-diff tracker for Android locked-screen LAN Guardian monitoring.
 * Mirrors native/src/guardian-alert-logic.ts:
 * - First poll records existing history without spamming old warnings, while surfacing any already-open SOS.
 * - Subsequent polls emit each newly arrived unacked SOS or warning event once.
 */
class GuardianAlertTracker {
  private val seen = LinkedHashSet<String>()
  private var initialized = false

  fun reset() {
    seen.clear()
    initialized = false
  }

  fun accept(eventsOldestFirst: List<LanEvent>): LanAlertDiff {
    val activeSos = eventsOldestFirst.lastOrNull { it.type == "sos" && !it.acked }
    if (!initialized) {
      initialized = true
      for (ev in eventsOldestFirst) {
        if (ev.id.isNotEmpty()) seen.add(ev.id)
      }
      trimSeen()
      return LanAlertDiff(newSos = activeSos, newWarnings = emptyList())
    }

    val newSos = if (activeSos != null && activeSos.id.isNotEmpty() && !seen.contains(activeSos.id)) {
      activeSos
    } else {
      null
    }

    val newWarnings = ArrayList<LanEvent>()
    for (ev in eventsOldestFirst) {
      if (ev.id.isNotEmpty() && !seen.contains(ev.id) && WARNING_TYPES.contains(ev.type)) {
        newWarnings.add(ev)
      }
    }

    for (ev in eventsOldestFirst) {
      if (ev.id.isNotEmpty()) seen.add(ev.id)
    }
    trimSeen()
    return LanAlertDiff(newSos = newSos, newWarnings = newWarnings)
  }

  private fun trimSeen() {
    while (seen.size > 400) {
      val first = seen.iterator().next()
      seen.remove(first)
    }
  }

  companion object {
    private val WARNING_TYPES = setOf("offline", "route_departure", "hazard", "low_battery")

    fun defaultTitle(type: String): String = when (type) {
      "sos" -> "Emergency SOS — Wearer Needs Help"
      "offline" -> "Band went offline"
      "route_departure" -> "Wearer is away from familiar routes"
      "low_battery" -> "Bodyband battery is low"
      "hazard" -> "Obstacle or hazard detected"
      else -> "PathGuide alert"
    }
  }
}
