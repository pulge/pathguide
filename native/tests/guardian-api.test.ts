import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  AuthRequiredError,
  eventSummary,
  fetchGuardianBundle,
  formatAge,
  guardianPair,
} from '../src/guardian-api.ts';

test('guardian API enforces local private IPv4, normalizes PG- codes, and formats events', async () => {
  await assert.rejects(() => guardianPair('https://example.com', '1234'), /IPv4|private/i);
  await assert.rejects(() => guardianPair('10.10.10.39', '12'), /4-digit/i);

  assert.equal(formatAge(2000), 'Just now');
  assert.equal(formatAge(18000), '18s ago');
  assert.equal(formatAge(125000), '2m ago');
  assert.equal(formatAge(null), 'Never');

  assert.equal(eventSummary({ id: '1', ts: 0, type: 'sos' }).severity, 'critical');
  assert.match(eventSummary({ id: '2', ts: 0, type: 'hazard', detail: { hazard: 'obstacle_close', distance_cm: 85 } }).title, /85 cm/);
  assert.match(eventSummary({ id: '3', ts: 0, type: 'hazard', detail: { hazard: 'vehicle_ahead' } }).title, /camera AI guess/);

  const origFetch = globalThis.fetch;
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith('/api/pair')) {
      const body = JSON.parse(String(init?.body ?? '{}'));
      assert.equal(body.code, 'PG-4821');
      return new Response(JSON.stringify({ ok: true, token: 'g-tok', name: 'Local guardian' }), { status: 200 });
    }
    if (url.endsWith('/api/state')) {
      const auth = (init?.headers as Record<string, string>)?.Authorization;
      if (auth !== 'Bearer g-tok') return new Response(JSON.stringify({ error: 'not signed in' }), { status: 401 });
      return new Response(JSON.stringify({ v: 1, server_ts: 1000, fix: null, online: false, battery: null, source: null, sos_active: false, me: { name: 'Local', admin: true, owner: true } }), { status: 200 });
    }
    if (url.endsWith('/api/events')) {
      return new Response(JSON.stringify({ v: 1, events: [{ id: '1', ts: 10, type: 'online' }, { id: '2', ts: 20, type: 'sos' }] }), { status: 200 });
    }
    return new Response(JSON.stringify({ enabled: true, cells: [], places: [], cell_m: 28 }), { status: 200 });
  }) as typeof fetch;

  try {
    const paired = await guardianPair('10.10.10.39', '4821');
    assert.equal(paired.token, 'g-tok');
    await assert.rejects(() => fetchGuardianBundle('10.10.10.39', ''), AuthRequiredError);
    const bundle = await fetchGuardianBundle('10.10.10.39', paired.token);
    assert.equal(bundle.events[0].id, '2'); // newest first
    assert.equal(bundle.state.me?.admin, true);
  } finally {
    globalThis.fetch = origFetch;
  }
});
