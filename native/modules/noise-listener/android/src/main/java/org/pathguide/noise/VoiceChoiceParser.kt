package org.pathguide.noise

/**
 * Pure parser mapping Android SpeechRecognizer hypotheses to simple numbered choices
 * ('1', '2', 'repeat', 'sos') for hands-free onboarding. Mirrors native/src/voice-choice.ts.
 */
object VoiceChoiceParser {
  private val choice1 = setOf(
    "1", "one", "won", "first", "wearer", "yes", "yeah", "yep", "voice", "share", "pair", "confirm", "start"
  )
  private val choice2 = setOf(
    "2", "two", "too", "to", "second", "guardian", "caregiver", "no", "nope", "text", "skip", "cancel", "back", "stop"
  )
  private val repeatTokens = setOf("repeat", "again", "pardon", "what")
  private val sosTokens = setOf("sos", "help", "emergency")

  fun parse(candidates: List<String>): String? {
    for (raw in candidates) {
      val clean = raw.lowercase().replace(Regex("[^a-z0-9\\s]"), " ").trim()
      if (clean.isEmpty()) continue
      if (clean.contains("s o s") || clean.contains("emergency") || clean.contains("need help")) {
        return "sos"
      }
      val words = clean.split(Regex("\\s+"))
      if (words.any { it in sosTokens }) return "sos"
      if (words.any { it in repeatTokens }) return "repeat"
      for (w in words) {
        if (w in choice1) return "1"
        if (w in choice2) return "2"
      }
    }
    return null
  }
}
