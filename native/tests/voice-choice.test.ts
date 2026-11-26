import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseVoiceChoice } from '../src/voice-choice.ts';

test('parseVoiceChoice recognizes spoken numbers, roles, confirmations, and repeat', () => {
  assert.equal(parseVoiceChoice('1'), '1');
  assert.equal(parseVoiceChoice('option one'), '1');
  assert.equal(parseVoiceChoice('I am the wearer'), '1');
  assert.equal(parseVoiceChoice('yes share now'), '1');

  assert.equal(parseVoiceChoice('2'), '2');
  assert.equal(parseVoiceChoice('say two please'), '2');
  assert.equal(parseVoiceChoice('guardian'), '2');
  assert.equal(parseVoiceChoice('no skip for now'), '2');

  assert.equal(parseVoiceChoice('repeat that'), 'repeat');
  assert.equal(parseVoiceChoice('say again'), 'repeat');

  assert.equal(parseVoiceChoice('S O S'), 'sos');
  assert.equal(parseVoiceChoice('help me'), 'sos');

  assert.equal(parseVoiceChoice(['mumble', 'two']), '2');
  assert.equal(parseVoiceChoice(''), null);
  assert.equal(parseVoiceChoice('hello there'), null);
});
