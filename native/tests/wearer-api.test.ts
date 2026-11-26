import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  fetchWearerStatus,
  pairWearer,
  sendWearerLocation,
  sendWearerSos,
  setWearerRoutes,
  stopWearerLocation,
  unpairWearer,
} from '../src/wearer-api.ts';

test('wearer API validates local private IPv4 and sends Bearer token & JSON payloads', async () => {
  await assert.rejects(() => pairWearer('https://example.com', '123456'), /IPv4|private/i);
  await assert.rejects(() => sendWearerSos('127.0.0.1:8787', 'tok'), /private/i);

  const calls: Array<{ url: string; method: string; auth: string | undefined; body: unknown }> = [];
  const origFetch = globalThis.fetch;
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const headers = (init?.headers ?? {}) as Record<string, string>;
    calls.push({
      url: String(input),
      method: init?.method ?? 'GET',
      auth: headers.Authorization,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    });
    const statusObj = {
      ok: true,
      paired: true,
      name: 'Wearer phone',
      sharing: true,
      last_location_ago: 0,
      routes_enabled: true,
      routes_consent: true,
      sos_active: false,
      band_online: false,
    };
    const payload = String(input).endsWith('/pair')
      ? { ok: true, token: 'wearer-tok-1', status: statusObj }
      : String(input).endsWith('/status')
        ? statusObj
        : { ok: true, status: statusObj };
    return new Response(JSON.stringify(payload), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }) as typeof fetch;

  try {
    const paired = await pairWearer('10.10.10.39', '654321');
    assert.equal(paired.token, 'wearer-tok-1');
    await fetchWearerStatus('10.10.10.39:8787', paired.token);
    await sendWearerLocation('10.10.10.39', paired.token, 14.6, 121.05, 8.5);
    await sendWearerSos('10.10.10.39', paired.token);
    await setWearerRoutes('10.10.10.39', paired.token, { consent: true });
    await stopWearerLocation('10.10.10.39', paired.token);
    await unpairWearer('10.10.10.39', paired.token);

    assert.equal(calls.length, 7);
    assert.equal(calls[0].url, 'http://10.10.10.39:8787/api/wearer/pair');
    assert.deepEqual(calls[0].body, { code: '654321', name: 'Wearer phone' });
    assert.equal(calls[1].auth, 'Bearer wearer-tok-1');
    assert.equal(calls[2].url, 'http://10.10.10.39:8787/api/wearer/location');
    assert.deepEqual(calls[2].body, { lat: 14.6, lon: 121.05, accuracy_m: 8.5 });
    assert.equal(calls[3].url, 'http://10.10.10.39:8787/api/wearer/sos');
    assert.deepEqual(calls[4].body, { consent: true });
    assert.equal(calls[5].url, 'http://10.10.10.39:8787/api/wearer/stop-location');
    assert.equal(calls[6].url, 'http://10.10.10.39:8787/api/wearer/unpair');
  } finally {
    globalThis.fetch = origFetch;
  }
});
