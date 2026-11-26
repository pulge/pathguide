// Use a literal private IPv4 address: no cloud URL, credentials or DNS rebinding.
function localPrivateUrl(input: string, defaultPort: number, example: string): string {
  const value = input.trim();
  const match = /^(?:http:\/\/)?(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{1,5}))?\/?$/.exec(value);
  if (!match) throw new Error(`Enter the PC’s local IPv4 address, for example ${example}.`);
  const parts = match[1].split('.').map(Number);
  const port = Number(match[2] ?? defaultPort);
  const [a, b] = parts;
  if (parts.some(n => n > 255) || !(a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)) || port < 1 || port > 65535) {
    throw new Error('Use a private local network address and a port from 1 to 65535.');
  }
  return `http://${parts.join('.')}:${port}`;
}

export function relayAddress(input: string): string {
  return localPrivateUrl(input, 8790, '192.168.43.10:8790');
}

export function guardianAddress(input: string): string {
  return localPrivateUrl(input, 8787, '192.168.43.10:8787');
}

export function deriveGuardianAddress(relayInput: string, port = 8787): string {
  const normalized = relayAddress(relayInput);
  const host = normalized.replace(/^http:\/\//, '').split(':')[0];
  return guardianAddress(`${host}:${port}`);
}

export function extractPrivateHost(source?: string | null): string | null {
  if (!source) return null;
  const match = /^(?:(?:https?|exp|ws):\/\/)?(\d{1,3}(?:\.\d{1,3}){3})(?::\d{1,5})?(?:[/?#].*)?$/i.exec(source.trim());
  if (!match) return null;
  try {
    const normalized = relayAddress(match[1]);
    return normalized.replace(/^http:\/\//, '').split(':')[0];
  } catch {
    return null;
  }
}

export function autoRelayAddress(sources: Array<string | null | undefined>, port = 8790): string | null {
  for (const src of sources) {
    const host = extractPrivateHost(src);
    if (host) {
      try {
        return relayAddress(`${host}:${port}`);
      } catch {
        return null;
      }
    }
  }
  return null;
}

export interface ListeningStatus {
  running: boolean;
  calibrated: boolean;
  message: string;
  relayUrl: string;
  relay: boolean;
  band: boolean;
  audio: boolean;
  healthAgeMs: number;
  dbfs: number;
  baseline: number;
  lastEvent: string;
}

export function linkLabel(s: ListeningStatus): string {
  if (!s.running) return 'Not checked — listening is stopped';
  if (!s.relay || s.healthAgeMs < 0 || s.healthAgeMs > 6000) return 'Relay unavailable — noise alerts cannot be confirmed';
  if (!s.band) return 'Relay reached — band disconnected';
  if (!s.audio) return 'Band connected — speaker link unavailable';
  return 'Band and speaker links connected';
}
