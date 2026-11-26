import { guardianAddress } from './relay.ts';

export interface WearerServerStatus {
  ok: boolean;
  paired: boolean;
  name: string | null;
  sharing: boolean;
  last_location_ago: number | null;
  phone_battery?: number | null;
  phone_charging?: boolean | null;
  routes_enabled: boolean;
  routes_consent: boolean;
  sos_active: boolean;
  band_online: boolean;
}

export interface PairWearerResult {
  token: string;
  status: WearerServerStatus;
}

async function requestJson<T>(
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
    // Non-JSON error body
  }
  if (!res.ok) {
    const msg = typeof data.error === 'string' ? data.error : `Server returned ${res.status}`;
    throw new Error(msg);
  }
  return data as unknown as T;
}

export function pairWearer(serverInput: string, code: string, name = 'Wearer phone'): Promise<PairWearerResult> {
  return requestJson<PairWearerResult>(serverInput, '/api/wearer/pair', {
    method: 'POST',
    body: { code: code.trim(), name },
  });
}

export function fetchWearerStatus(serverInput: string, token: string): Promise<WearerServerStatus> {
  return requestJson<WearerServerStatus>(serverInput, '/api/wearer/status', {
    method: 'GET',
    token,
  });
}

export async function sendWearerLocation(
  serverInput: string,
  token: string,
  lat: number,
  lon: number,
  accuracyM?: number | null,
  battery?: number | null,
  charging?: boolean | null,
): Promise<WearerServerStatus> {
  const body: Record<string, unknown> = { lat, lon };
  if (accuracyM != null) body.accuracy_m = accuracyM;
  if (battery != null) body.battery = Math.max(0, Math.min(100, Math.round(battery)));
  if (typeof charging === 'boolean') body.charging = charging;
  const res = await requestJson<{ status: WearerServerStatus }>(serverInput, '/api/wearer/location', {
    method: 'POST',
    token,
    body,
  });
  return res.status;
}

export async function sendWearerBattery(
  serverInput: string,
  token: string,
  battery: number,
  charging?: boolean | null,
): Promise<WearerServerStatus> {
  const body: Record<string, unknown> = { battery: Math.max(0, Math.min(100, Math.round(battery))) };
  if (typeof charging === 'boolean') body.charging = charging;
  const res = await requestJson<{ status: WearerServerStatus }>(serverInput, '/api/wearer/battery', {
    method: 'POST',
    token,
    body,
  });
  return res.status;
}

export async function stopWearerLocation(serverInput: string, token: string): Promise<WearerServerStatus> {
  const res = await requestJson<{ status: WearerServerStatus }>(serverInput, '/api/wearer/stop-location', {
    method: 'POST',
    token,
    body: {},
  });
  return res.status;
}

export async function sendWearerSos(serverInput: string, token: string): Promise<WearerServerStatus> {
  const res = await requestJson<{ status: WearerServerStatus }>(serverInput, '/api/wearer/sos', {
    method: 'POST',
    token,
    body: {},
  });
  return res.status;
}

export async function setWearerRoutes(
  serverInput: string,
  token: string,
  action: { consent: boolean } | { forget: true },
): Promise<WearerServerStatus> {
  const res = await requestJson<{ status: WearerServerStatus }>(serverInput, '/api/wearer/routes', {
    method: 'POST',
    token,
    body: action,
  });
  return res.status;
}

export async function unpairWearer(serverInput: string, token: string): Promise<void> {
  await requestJson<{ ok: boolean }>(serverInput, '/api/wearer/unpair', {
    method: 'POST',
    token,
    body: {},
  });
}
