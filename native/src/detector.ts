/**
 * Pure TypeScript loudness detector matching native/modules/noise-listener/.../NoiseDetector.kt.
 * Relative digital levels (dBFS), NOT calibrated dB SPL or recognition of people/sirens.
 */
export class NoiseDetector {
  baseline = -90.0;
  level = -90.0;
  calibrated = false;
  private warmMs = 0;
  private warmTotal = 0;
  private lastAt = -1;
  private crowdMs = 0;
  private spikeArmed = true;
  private lastCrowd = -30_000;
  private lastSpike = -5_000;
  private quietUntil = 0;

  resetCalibration(): void {
    this.warmMs = 0;
    this.warmTotal = 0;
    this.calibrated = false;
    this.crowdMs = 0;
    this.spikeArmed = true;
    this.lastAt = -1;
  }

  accept(dbfs: number, nowMs: number, frameMs = 100): 'crowd' | 'spike' | null {
    if (!Number.isFinite(dbfs) || dbfs > 0 || frameMs < 1 || frameMs > 250 || nowMs < 0) {
      this.resetCalibration();
      return null;
    }
    if (this.lastAt >= 0 && (nowMs <= this.lastAt || nowMs - this.lastAt > 500)) {
      this.resetCalibration();
    }
    this.lastAt = nowMs;
    this.level = Math.max(-90.0, Math.min(0.0, dbfs));
    if (!this.calibrated) {
      this.warmMs += frameMs;
      this.warmTotal += this.level * frameMs;
      this.baseline = this.warmTotal / this.warmMs;
      this.calibrated = this.warmMs >= 3_000;
      return null;
    }
    if (nowMs < this.quietUntil) {
      this.crowdMs = 0;
      return null;
    }
    const crowd = this.level >= -38 && this.level - this.baseline >= 8;
    const spike = this.level >= -20 && this.level - this.baseline >= 18;
    if (this.level < Math.max(-20.0, this.baseline + 18) - 3) this.spikeArmed = true;
    this.crowdMs = crowd ? this.crowdMs + frameMs : 0;
    if (!crowd) this.baseline += (this.level - this.baseline) * (1 - Math.exp(-frameMs / 15_000.0));
    if (spike && this.spikeArmed) {
      this.spikeArmed = false;
      if (nowMs - this.lastSpike >= 5_000) {
        this.lastSpike = nowMs;
        this.quietUntil = nowMs + 2_200;
        this.crowdMs = 0;
        return 'spike';
      }
    }
    if (this.crowdMs >= 3_000 && nowMs - this.lastCrowd >= 30_000) {
      this.lastCrowd = nowMs;
      this.quietUntil = nowMs + 2_200;
      this.crowdMs = 0;
      return 'crowd';
    }
    return null;
  }

  static dbfsFromInt16(samples: Int16Array): number {
    if (samples.length === 0) return -90.0;
    let squares = 0;
    for (let i = 0; i < samples.length; i++) {
      const v = samples[i] / 32768;
      squares += v * v;
    }
    return Math.max(-90.0, Math.min(0.0, 10 * Math.log10(Math.max(squares / samples.length, 1e-9))));
  }

  static dbfsFromFloat32(samples: Float32Array): number {
    if (samples.length === 0) return -90.0;
    let squares = 0;
    for (let i = 0; i < samples.length; i++) {
      const v = samples[i];
      squares += v * v;
    }
    return Math.max(-90.0, Math.min(0.0, 10 * Math.log10(Math.max(squares / samples.length, 1e-9))));
  }
}
