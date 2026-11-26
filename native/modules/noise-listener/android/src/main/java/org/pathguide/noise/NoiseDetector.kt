package org.pathguide.noise

import kotlin.math.*

/** Relative PCM levels, NOT calibrated dB SPL or recognition of people/sirens. */
class NoiseDetector {
  var baseline = -90.0; private set
  var level = -90.0; private set
  var calibrated = false; private set
  private var warmMs = 0L
  private var warmTotal = 0.0
  private var lastAt = -1L
  private var crowdMs = 0L
  private var spikeArmed = true
  private var lastCrowd = -30_000L
  private var lastSpike = -5_000L
  private var quietUntil = 0L

  fun resetCalibration() {
    warmMs = 0; warmTotal = 0.0; calibrated = false
    crowdMs = 0; spikeArmed = true; lastAt = -1
  }

  fun accept(dbfs: Double, nowMs: Long, frameMs: Long = 100): String? {
    if (!dbfs.isFinite() || dbfs > 0 || frameMs !in 1..250 || nowMs < 0) {
      resetCalibration(); return null
    }
    if (lastAt >= 0 && (nowMs <= lastAt || nowMs - lastAt > 500)) resetCalibration()
    lastAt = nowMs
    level = dbfs.coerceIn(-90.0, 0.0)
    if (!calibrated) {
      warmMs += frameMs; warmTotal += level * frameMs
      baseline = warmTotal / warmMs
      calibrated = warmMs >= 3_000
      return null
    }
    if (nowMs < quietUntil) { crowdMs = 0; return null }
    val crowd = level >= -38 && level - baseline >= 8
    val spike = level >= -20 && level - baseline >= 18
    if (level < max(-20.0, baseline + 18) - 3) spikeArmed = true
    crowdMs = if (crowd) crowdMs + frameMs else 0
    if (!crowd) baseline += (level - baseline) * (1 - exp(-frameMs / 15_000.0))
    if (spike && spikeArmed) {
      spikeArmed = false
      if (nowMs - lastSpike >= 5_000) {
        lastSpike = nowMs; quietUntil = nowMs + 2_200; crowdMs = 0
        return "spike"
      }
    }
    if (crowdMs >= 3_000 && nowMs - lastCrowd >= 30_000) {
      lastCrowd = nowMs; quietUntil = nowMs + 2_200; crowdMs = 0
      return "crowd"
    }
    return null
  }

  companion object {
    fun dbfs(samples: ShortArray, count: Int = samples.size): Double {
      require(count in 1..samples.size)
      var squares = 0.0
      for (i in 0 until count) { val v = samples[i].toDouble() / 32768; squares += v * v }
      return (10 * log10(max(squares / count, 1e-9))).coerceIn(-90.0, 0.0)
    }
  }
}
