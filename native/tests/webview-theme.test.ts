import { test } from 'node:test';
import assert from 'node:assert/strict';
import { themeSyncScript } from '../src/webview-theme.ts';

test('themeSyncScript sets pathguide.theme and data-theme for light and dark', () => {
  const dark = themeSyncScript('dark');
  assert.match(dark, /localStorage\.setItem\('pathguide\.theme','dark'\)/);
  assert.match(dark, /setAttribute\('data-theme','dark'\)/);
  assert.ok(dark.endsWith('true;'));

  const light = themeSyncScript('light');
  assert.match(light, /localStorage\.setItem\('pathguide\.theme','light'\)/);
  assert.match(light, /setAttribute\('data-theme','light'\)/);
});
