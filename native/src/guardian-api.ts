import { guardianAddress } from './relay.ts';

export interface GuardianFix {
  v?: number;
  ts: number;
  lat: number;
  lon: number;
  accuracy_m?: number | null;
  battery?: number | null;
  source?: 'gps' | 'mock' | 'phone';
}

export interface GuardianState {
  v: number;
  server_ts: number;
  fix: GuardianFix | null;
  online: boolean;
  battery: number | null;
  source: 'gps' | 'mock' | null;
  phone_location?: {
    paired: boolean;
    name: string | null;
    sharing: boolean;
    last_location_ago: number | null;
    battery?: number | null;
    charging?: boolean | null;
  } | null;
  sos_active: boolean;
  me: {
    name: string;
    admin: boolean;
    owner: boolean;
    local?: boolean;
    open?: boolean;
  } | null;
}

export interface GuardianEvent {
  id: string;
  ts: number;
  type: string;
  lat?: number | null;
  lon?: number | null;
  battery?: number | null;
  source?: string | null;
  detail?: Record<string, unknown> | null;
  ack?: { by: string; ts: number } | null;
}

export interface GuardianPlace {
  id: string;
  lat: number;
  lon: number;
  days: number;
  label: string | null;
}

export interface GuardianRoutes {
  enabled: boolean;
  cells: [number, number][];
  places: GuardianPlace[];
  cell_m: number;
}

export interface AdminOverview {
  v: number;
  checks: Array<{ id: string; state: 'ok' | 'warn' | 'todo'; label: string; detail: string }>;
  phones: Array<{ id: string; name: string; role: string; admin: boolean; current: boolean; last_seen_ago: number | null }>;
  me: { owner: boolean };
  caregivers: Array<{ id: string; name: string; role: string; admin: boolean; via_config: boolean }>;
  device: {
    online: boolean;
    last_event_ago: number | null;
    last_real_ago: number | null;
    last_test_ago: number | null;
    battery: number | null;
  };
  settings: { accept_mock_events: boolean; offline_after_sec: number };
  wearer: { paired: boolean; name: string | null; sharing: boolean; last_location_ago: number | null };
  routes: {
    enabled: boolean;
    consent: boolean;
    consent_by: string | null;
    recording: boolean;
    walks: number;
    needed: number;
    familiar_cells: number;
    places: number;
    has_sample: boolean;
    settings: { familiar_walks: number; depart_m: number; depart_min: number };
    retention_days: number;
  };
}

export class AuthRequiredError extends Error {
  constructor(message = 'Sign-in required') {
    super(message);
    this.name = 'AuthRequiredError';
  }
}

export function formatAge(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms)) return 'Never';
  const sec = Math.max(0, Math.floor(ms / 1000));
  if (sec < 5) return 'Just now';
  if (sec < 60) return `${sec}s ago`;
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.floor(min / 60);
  return `${hr}h ago`;
}

export function eventSummary(ev: GuardianEvent): { title: string; severity: 'critical' | 'warning' | 'info' } {
  const d = (ev.detail ?? {}) as Record<string, unknown>;
  switch (ev.type) {
    case 'sos':
      return { title: ev.ack ? `SOS · Acknowledged by ${ev.ack.by}` : 'SOS — Needs help', severity: 'critical' };
    case 'sos_ack':
      return { title: `Responded by ${String(d.by ?? 'caregiver')}`, severity: 'info' };
    case 'offline':
      return { title: 'Band went offline', severity: 'warning' };
    case 'online':
      return { title: 'Band back online', severity: 'info' };
    case 'low_battery':
      return { title: `Low battery (${String(d.pct ?? ev.battery ?? '?')}%)`, severity: 'warning' };
    case 'route_departure':
      return { title: `Away from familiar routes (${String(d.meters ?? '?')} m)`, severity: 'warning' };
    case 'hazard': {
      const kind = String(d.hazard ?? 'obstacle_close');
      if (kind === 'obstacle_close') {
        const cm = d.distance_cm != null ? ` (${String(d.distance_cm)} cm)` : '';
        return { title: `Obstacle ahead${cm}`, severity: 'warning' };
      }
      const labels: Record<string, string> = {
        vehicle_ahead: 'Possible vehicle nearby (camera AI guess)',
        stairs_ahead: 'Possible stairs ahead (camera AI guess)',
        crowd_ahead: 'Possible crowd ahead (camera AI guess)',
      };
      return { title: labels[kind] ?? `Hazard: ${kind}`, severity: 'warning' };
    }
    default:
      return { title: ev.type, severity: 'info' };
  }
}

async function callApi<T>(
  serverInput: string,
  path: string,
  opts: { method?: 'GET' | 'POST'; token?: string; body?: Record<string, unknown> } = {},
): Promise<T> {
  const base = guardianAddress(serverInput);
  const headers: Record<string, string> = {};
  if (opts.token) headers.Authorization = `Bearer ${opts.token}`;
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  const res = await fetch(`${base}${path}`, {
    method: opts.method ?? 'GET',
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  let data: Record<string, unknown> = {};
  try {
    data = (await res.json()) as Record<string, unknown>;
  } catch {
    // Non-JSON response
  }
  if (res.status === 401) {
    throw new AuthRequiredError(typeof data.error === 'string' ? data.error : 'Sign-in code required.');
  }
  if (!res.ok) {
    throw new Error(typeof data.error === 'string' ? data.error : `Server returned ${res.status}`);
  }
  return data as unknown as T;
}

export async function guardianPair(serverInput: string, rawCode: string): Promise<{ token: string; name: string }> {
  const digits = rawCode.replace(/\D/g, '');
  if (digits.length < 4) throw new Error('Enter the 4-digit sign-in code.');
  return callApi<{ token: string; name: string }>(serverInput, '/api/pair', {
    method: 'POST',
    body: { code: `PG-${digits.slice(0, 4)}` },
  });
}

export async function guardianSignOut(serverInput: string, token: string): Promise<void> {
  try {
    await callApi(serverInput, '/api/signout', { method: 'POST', token });
  } catch {
    // Drop local session regardless of network state
  }
}

export async function fetchGuardianBundle(
  serverInput: string,
  token: string,
): Promise<{ state: GuardianState; events: GuardianEvent[]; routes: GuardianRoutes }> {
  const [state, evRes, routes] = await Promise.all([
    callApi<GuardianState>(serverInput, '/api/state', { token }),
    callApi<{ events: GuardianEvent[] }>(serverInput, '/api/events', { token }),
    callApi<GuardianRoutes>(serverInput, '/api/routes', { token }).catch(() => ({
      enabled: false,
      cells: [] as [number, number][],
      places: [] as GuardianPlace[],
      cell_m: 28,
    })),
  ]);
  return { state, events: [...(evRes.events ?? [])].reverse(), routes };
}

export async function ackGuardianSos(serverInput: string, token: string, eventId: string): Promise<void> {
  await callApi(serverInput, `/api/events/${encodeURIComponent(eventId)}/ack`, { method: 'POST', token });
}

export async function labelFrequentPlace(serverInput: string, token: string, placeId: string, label: string): Promise<void> {
  await callApi(serverInput, `/api/routes/places/${encodeURIComponent(placeId)}/label`, {
    method: 'POST',
    token,
    body: { label },
  });
}

export function fetchAdminOverview(serverInput: string, token: string): Promise<AdminOverview> {
  return callApi<AdminOverview>(serverInput, '/api/admin/overview', { token });
}

export function adminTestEvent(serverInput: string, token: string, what: 'sos' | 'hazard' | 'battery'): Promise<{ ok: boolean }> {
  return callApi(serverInput, '/api/admin/test-event', { method: 'POST', token, body: { what } });
}

export function adminSetSettings(
  serverInput: string,
  token: string,
  body: { accept_mock_events?: boolean; offline_after_sec?: number },
): Promise<{ ok: boolean }> {
  return callApi(serverInput, '/api/admin/settings', { method: 'POST', token, body });
}

export function adminWearerCode(serverInput: string, token: string): Promise<{ ok: boolean; code: string; expires_in: number }> {
  return callApi(serverInput, '/api/admin/wearer-code', { method: 'POST', token, body: {} });
}

export function adminRevokeWearer(serverInput: string, token: string): Promise<{ ok: boolean }> {
  return callApi(serverInput, '/api/admin/wearer/revoke', { method: 'POST', token, body: {} });
}

export function adminRevokePhone(serverInput: string, token: string, id: string): Promise<{ ok: boolean }> {
  return callApi(serverInput, `/api/admin/sessions/${encodeURIComponent(id)}/revoke`, { method: 'POST', token, body: {} });
}

export function adminNewPairCode(serverInput: string, token: string): Promise<{ ok: boolean; code: string }> {
  return callApi(serverInput, '/api/admin/pair-code', { method: 'POST', token, body: {} });
}

export function adminRoutesAction(
  serverInput: string,
  token: string,
  action: 'settings' | 'sample' | 'delete',
  body: Record<string, unknown> = {},
): Promise<{ ok: boolean }> {
  return callApi(serverInput, `/api/admin/routes/${action}`, { method: 'POST', token, body });
}
