import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NoiseDetector } from '../src/detector.ts';

class Walk {
  detector = new NoiseDetector();
  time = 0;
  frame(level: number) { this.time += 100; return this.detector.accept(level, this.time); }
  warm(level = -55.0) {
    for (let i = 0; i < 30; i++) assert.equal(this.frame(level), null);
    assert.equal(this.detector.calibrated, true);
  }
}

test('TS detector matches Kotlin PCM levels, calibration, spike, crowd, cooldowns and echo hold', () => {
  assert.equal(NoiseDetector.dbfsFromInt16(new Int16Array(1600)), -90.0);
  assert.ok(Math.abs(NoiseDetector.dbfsFromInt16(new Int16Array(100).fill(16384)) + 6.0206) < 0.001);
  assert.equal(NoiseDetector.dbfsFromFloat32(new Float32Array(100).fill(0)), -90.0);

  const spikeWalk = new Walk();
  spikeWalk.warm();
  assert.equal(spikeWalk.frame(-12.0), 'spike');
  for (let i = 0; i < 100; i++) assert.notEqual(spikeWalk.frame(-12.0), 'spike');

  const crowdWalk = new Walk();
  crowdWalk.warm();
  for (let i = 0; i < 29; i++) assert.equal(crowdWalk.frame(-32.0), null);
  assert.equal(crowdWalk.frame(-32.0), 'crowd');
  // Echo hold suppresses spike right after crowd
  for (let i = 0; i < 21; i++) assert.equal(crowdWalk.frame(-12.0), null);

  const gapWalk = new Walk();
  gapWalk.warm();
  gapWalk.time += 2_000;
  assert.equal(gapWalk.frame(-32.0), null);
  assert.equal(gapWalk.detector.calibrated, false);
});
