const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const app = require('../app.json').expo;

test('local relay has Android cleartext opt-in and iOS local network exception', async () => {
  const plugin = require('../plugins/with-local-relay.cjs');
  const config = plugin({ name: 'test', slug: 'test' });
  // Execute the plugin's actual manifest transformation against a minimal manifest.
  const result = await config.mods.android.manifest({
    ...config,
    modRequest: { nextMod: async value => value },
    modResults: { manifest: { application: [{ $: {} }] } },
  });
  assert.equal(result.modResults.manifest.application[0].$['android:usesCleartextTraffic'], 'true');
  assert.equal(app.ios.infoPlist.NSAppTransportSecurity.NSAllowsLocalNetworking, true);
  assert.ok(app.ios.infoPlist.NSLocalNetworkUsageDescription);
});

test('custom Android services are private and declare foreground service types and permissions', () => {
  const manifest = fs.readFileSync(path.join(root, 'modules/noise-listener/android/src/main/AndroidManifest.xml'), 'utf8');
  assert.match(manifest, /ListeningService[\s\S]*android:exported="false"[\s\S]*android:foregroundServiceType="microphone"/);
  assert.match(manifest, /GuardianMonitorService[\s\S]*android:exported="false"[\s\S]*android:foregroundServiceType="dataSync"/);
  for (const permission of ['RECORD_AUDIO', 'FOREGROUND_SERVICE_MICROPHONE', 'FOREGROUND_SERVICE_DATA_SYNC', 'WAKE_LOCK', 'INTERNET']) {
    assert.ok(app.android.permissions.includes(permission));
    assert.ok(manifest.includes(`android.permission.${permission}`));
  }
  assert.deepEqual(require('../modules/noise-listener/expo-module.config.json').platforms, ['android']);
});
