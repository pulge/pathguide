import { test } from 'node:test';
import assert from 'node:assert/strict';
import { detectNewGuardianAlerts, formatAlertNotification } from '../src/guardian-alert-logic.ts';
import type { GuardianEvent } from '../src/guardian-api.ts';

function makeEvent(overrides: Partial<GuardianEvent> & { id: string; type: string }): GuardianEvent {
  return {
    ts: 1_700_000_000_000,
    ...overrides,
  };
}

test('initial load ignores historical warnings but surfaces an already-open SOS', () => {
  const events: GuardianEvent[] = [
    makeEvent({ id: 'sos-1', type: 'sos' }),
    makeEvent({ id: 'haz-1', type: 'hazard', detail: { hazard: 'obstacle_close', distance_cm: 65 } }),
    makeEvent({ id: 'off-1', type: 'offline' }),
  ];

  const diff = detectNewGuardianAlerts(new Set(), events, false);
  assert.equal(diff.activeSos?.id, 'sos-1');
  assert.equal(diff.newSos?.id, 'sos-1');
  assert.deepEqual(diff.newWarnings, []);
  assert.ok(diff.nextIds.has('sos-1'));
  assert.ok(diff.nextIds.has('haz-1'));
  assert.ok(diff.nextIds.has('off-1'));
});

test('initial load with already-acknowledged SOS does not trigger an alarm', () => {
  const events: GuardianEvent[] = [
    makeEvent({ id: 'sos-old', type: 'sos', ack: { by: 'Mom', ts: 1_700_000_005_000 } }),
    makeEvent({ id: 'haz-old', type: 'hazard' }),
  ];

  const diff = detectNewGuardianAlerts(new Set(), events, false);
  assert.equal(diff.activeSos, null);
  assert.equal(diff.newSos, null);
  assert.deepEqual(diff.newWarnings, []);
});

test('subsequent polls notify once per new SOS or warning and ignore info events', () => {
  const seed = detectNewGuardianAlerts(
    new Set(),
    [makeEvent({ id: 'old-1', type: 'hazard' })],
    false,
  );

  // Poll 2: new SOS + new obstacle + new online info event arrive (newest-first).
  const events2: GuardianEvent[] = [
    makeEvent({ id: 'sos-2', type: 'sos' }),
    makeEvent({ id: 'online-1', type: 'online' }),
    makeEvent({ id: 'haz-2', type: 'hazard', detail: { hazard: 'obstacle_close', distance_cm: 50 } }),
    makeEvent({ id: 'off-2', type: 'offline' }),
    makeEvent({ id: 'old-1', type: 'hazard' }),
  ];
  const diff2 = detectNewGuardianAlerts(seed.nextIds, events2, true);
  assert.equal(diff2.activeSos?.id, 'sos-2');
  assert.equal(diff2.newSos?.id, 'sos-2');
  // Returned oldest-first and excludes 'online' info event.
  assert.deepEqual(diff2.newWarnings.map(e => e.id), ['off-2', 'haz-2']);

  // Poll 3: same events again -> activeSos still active, but no duplicate newSos or newWarnings.
  const diff3 = detectNewGuardianAlerts(diff2.nextIds, events2, true);
  assert.equal(diff3.activeSos?.id, 'sos-2');
  assert.equal(diff3.newSos, null);
  assert.deepEqual(diff3.newWarnings, []);

  // Poll 4: SOS is acknowledged -> activeSos becomes null.
  const events4: GuardianEvent[] = [
    makeEvent({ id: 'sos-2', type: 'sos', ack: { by: 'Caregiver', ts: 1_700_000_010_000 } }),
    ...events2.slice(1),
  ];
  const diff4 = detectNewGuardianAlerts(diff3.nextIds, events4, true);
  assert.equal(diff4.activeSos, null);
  assert.equal(diff4.newSos, null);
});

test('formatAlertNotification builds clear titles and spoken alerts', () => {
  const sos = formatAlertNotification(makeEvent({ id: 's', type: 'sos' }));
  assert.equal(sos.critical, true);
  assert.match(sos.title, /SOS/i);
  assert.match(sos.spoken, /Wearer needs help/i);

  const haz = formatAlertNotification(
    makeEvent({ id: 'h', type: 'hazard', detail: { hazard: 'vehicle_ahead' } }),
  );
  assert.equal(haz.critical, false);
  assert.match(haz.body, /camera AI guess/i);
  assert.doesNotMatch(haz.spoken, /camera AI guess/i);

  const route = formatAlertNotification(
    makeEvent({ id: 'r', type: 'route_departure', detail: { meters: 240 } }),
  );
  assert.equal(route.critical, false);
  assert.match(route.body, /240 m/);
  assert.match(route.spoken, /familiar routes/i);
});
