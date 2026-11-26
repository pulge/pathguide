import { NativeModules, Platform } from 'react-native';
import { autoRelayAddress, deriveGuardianAddress } from './relay';

function parsePort(raw: string | undefined, fallback: number): number {
  const n = Number(raw);
  return Number.isInteger(n) && n >= 1 && n <= 65535 ? n : fallback;
}

export interface DetectedServer {
  relayUrl: string | null;
  guardianUrl: string | null;
  pcIp: string | null;
}

export function detectedServerAddresses(): DetectedServer {
  const scriptURL: string | undefined =
    Platform.OS === 'web'
      ? (typeof globalThis !== 'undefined' && 'location' in globalThis
          ? (globalThis as { location?: { href?: string } }).location?.href
          : undefined)
      : (NativeModules?.SourceCode?.scriptURL as string | undefined);

  const relayPort = parsePort(process.env.EXPO_PUBLIC_RELAY_PORT, 8790);
  const guardianPort = parsePort(process.env.EXPO_PUBLIC_GUARDIAN_PORT, 8787);

  // Prefer the live Metro scriptURL host (guaranteed to be the PC this phone just connected to),
  // then fall back to EXPO_PUBLIC_PC_IP injected by `python tools/pathguide.py start --native`.
  const relayUrl = autoRelayAddress([scriptURL, process.env.EXPO_PUBLIC_PC_IP], relayPort);
  if (!relayUrl) return { relayUrl: null, guardianUrl: null, pcIp: null };

  const pcIp = relayUrl.replace(/^http:\/\//, '').split(':')[0];
  let guardianUrl: string | null = null;
  try {
    guardianUrl = deriveGuardianAddress(relayUrl, guardianPort);
  } catch {
    guardianUrl = null;
  }
  return { relayUrl, guardianUrl, pcIp };
}
