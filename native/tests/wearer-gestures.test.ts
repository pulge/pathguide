import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  classifyStroke,
  classifyTapCount,
  ROLE_WELCOME_SPOKEN,
  SOS_TAP_THRESHOLD,
  type TouchPoint,
  WEARER_GUIDE_STEPS,
  WEARER_WELCOME_SPOKEN,
} from '../src/wearer-gestures.ts';

function line(x0: number, y0: number, x1: number, y1: number, steps = 10): TouchPoint[] {
  const pts: TouchPoint[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    pts.push({ x: x0 + (x1 - x0) * t, y: y0 + (y1 - y0) * t });
  }
  return pts;
}

test('classifyTapCount maps 1, 2, 3, 4-6 hint, and 7+ SOS cleanly', () => {
  assert.equal(classifyTapCount(0), null);
  assert.equal(classifyTapCount(1), 'status');
  assert.equal(classifyTapCount(2), 'repeat_guide');
  assert.equal(classifyTapCount(3), 'toggle_listening');
  assert.equal(classifyTapCount(4), 'sos_hint');
  assert.equal(classifyTapCount(6), 'sos_hint');
  assert.equal(classifyTapCount(SOS_TAP_THRESHOLD), 'sos');
  assert.equal(classifyTapCount(9), 'sos');
});

test('classifyStroke detects taps, 4 swipes (including vertical I down), L shape, and O circle', () => {
  assert.equal(classifyStroke([{ x: 100, y: 200 }, { x: 105, y: 203 }]), 'tap');

  assert.equal(classifyStroke(line(50, 200, 180, 205)), 'swipe_right');
  assert.equal(classifyStroke(line(180, 200, 50, 195)), 'swipe_left');
  assert.equal(classifyStroke(line(120, 100, 125, 240)), 'swipe_down');
  assert.equal(classifyStroke(line(120, 240, 118, 100)), 'swipe_up');

  // L shape: down 110px then right 100px
  const lShape = [...line(100, 100, 102, 210, 8), ...line(102, 210, 205, 212, 8).slice(1)];
  assert.equal(classifyStroke(lShape), 'shape_L');

  // Circle ('O' shape): radius 60px around (150, 250)
  const circle: TouchPoint[] = [];
  for (let i = 0; i <= 24; i++) {
    const a = (i / 24) * Math.PI * 2;
    circle.push({ x: 150 + Math.cos(a) * 60, y: 250 + Math.sin(a) * 60 });
  }
  assert.equal(classifyStroke(circle), 'shape_O');

  // Small ambiguous diagonal movement returns null
  assert.equal(classifyStroke(line(100, 100, 130, 130, 4)), null);
});

test('guide instruction deck has 5 ordered spoken steps', () => {
  assert.match(ROLE_WELCOME_SPOKEN, /Double tap anywhere on the screen for Wearer mode/i);
  assert.doesNotMatch(ROLE_WELCOME_SPOKEN, /Guardian/i);
  assert.ok(WEARER_WELCOME_SPOKEN.length < 180, 'Wearer welcome prompt should stay brief');
  assert.doesNotMatch(WEARER_WELCOME_SPOKEN, /microphone/i);
  assert.equal(WEARER_GUIDE_STEPS.length, 5);
  for (const step of WEARER_GUIDE_STEPS) {
    assert.ok(step.spoken.length > 20);
  }
  assert.match(WEARER_GUIDE_STEPS[0].spoken, /7 or more times/i);
  assert.match(WEARER_GUIDE_STEPS[1].spoken, /L shape/i);
  assert.doesNotMatch(WEARER_GUIDE_STEPS[1].spoken, /double tap/i);
  assert.match(WEARER_GUIDE_STEPS[2].spoken, /I line/i);
  assert.match(WEARER_GUIDE_STEPS[3].spoken, /Triple tap/i);
  assert.match(WEARER_GUIDE_STEPS[4].spoken, /phone battery/i);
});
