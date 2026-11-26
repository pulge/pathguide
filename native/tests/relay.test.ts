import { test } from 'node:test';
import assert from 'node:assert/strict';
import { autoRelayAddress, deriveGuardianAddress, extractPrivateHost, guardianAddress, relayAddress, linkLabel, type ListeningStatus } from '../src/relay.ts';

test('auto-detects private IPv4 host from Metro scriptURL or EXPO_PUBLIC_PC_IP and rejects loopback/public', () => {
  assert.equal(extractPrivateHost('http://10.10.10.39:8081/index.bundle?platform=ios&dev=true'), '10.10.10.39');
  assert.equal(extractPrivateHost('exp://192.168.43.10:8081'), '192.168.43.10');
  assert.equal(extractPrivateHost('172.16.4.9'), '172.16.4.9');
  assert.equal(extractPrivateHost('http://127.0.0.1:8081/index.bundle'), null);
  assert.equal(extractPrivateHost('http://localhost:8081/index.bundle'), null);
  assert.equal(extractPrivateHost('https://expo.dev/project'), null);
  assert.equal(extractPrivateHost('file:///app/index.bundle'), null);
  assert.equal(autoRelayAddress(['http://127.0.0.1:8081/index.bundle', '10.10.10.39']), 'http://10.10.10.39:8790');
  assert.equal(autoRelayAddress(['http://192.168.1.50:8081/index.bundle', '10.10.10.39'], 8800), 'http://192.168.1.50:8800');
  assert.equal(autoRelayAddress([undefined, null, 'http://localhost:8081']), null);
});

test('accepts local PC addresses and normalizes port', () => {
  assert.equal(relayAddress(' 192.168.43.10 '), 'http://192.168.43.10:8790');
  assert.equal(relayAddress('http://10.0.0.2:8800/'), 'http://10.0.0.2:8800');
  assert.equal(relayAddress('172.31.2.3'), 'http://172.31.2.3:8790');
  assert.equal(guardianAddress('10.10.5.95'), 'http://10.10.5.95:8787');
  assert.equal(deriveGuardianAddress('http://10.10.5.95:8790'), 'http://10.10.5.95:8787');
});
test('rejects public, loopback, malformed and decorated endpoints', () => {
  for (const input of ['https://192.168.1.2', '8.8.8.8', '127.0.0.1', '172.32.0.1', '172.15.0.1', '192.168.256.1', '192.168.1.2:0', '10.0.0.2:65536', 'http://user@192.168.1.2', '192.168.1.2/noise', '192.168.1.2?x=1', 'pc.local', '[::1]', '0xC0.168.1.2']) {
    assert.throws(() => relayAddress(input), undefined, input);
    assert.throws(() => guardianAddress(input), undefined, input);
  }
});
test('connection labels distinguish stale health, disconnected band and missing audio', () => {
  const status = { running: true, relay: true, band: true, audio: true, healthAgeMs: 100 } as ListeningStatus;
  assert.equal(linkLabel(status), 'Band and speaker links connected');
  assert.match(linkLabel({ ...status, audio: false }), /speaker link unavailable/);
  assert.match(linkLabel({ ...status, band: false }), /band disconnected/);
  assert.match(linkLabel({ ...status, healthAgeMs: 6001 }), /unavailable/);
  assert.match(linkLabel({ ...status, relay: false }), /unavailable/);
  assert.match(linkLabel({ ...status, running: false }), /stopped/);
});
