import { Platform } from 'react-native';
import { requireOptionalNativeModule } from 'expo-modules-core';
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake';

export interface LanMonitorStatus {
  running: boolean;
  serverUrl: string;
  lastOkAt: number;
  lastError: string;
}

interface GuardianMonitorNative {
  status(): LanMonitorStatus;
  start(serverUrl: string, token: string): Promise<void>;
  stop(): Promise<void>;
}

const KEEP_AWAKE_TAG = 'pathguide-guardian-lan';

const nativeMonitor: GuardianMonitorNative | null =
  Platform.OS === 'android'
    ? requireOptionalNativeModule<GuardianMonitorNative>('GuardianMonitor')
    : null;

/** True only on Android native/APK builds where GuardianMonitorService is compiled in. */
export const lanBackgroundServiceSupported = nativeMonitor !== null;

export function getLanMonitorStatus(): LanMonitorStatus {
  if (!nativeMonitor) {
    return { running: false, serverUrl: '', lastOkAt: 0, lastError: '' };
  }
  try {
    return nativeMonitor.status();
  } catch {
    return { running: false, serverUrl: '', lastOkAt: 0, lastError: '' };
  }
}

export async function startLanBackgroundMonitor(serverUrl: string, token: string): Promise<boolean> {
  if (!nativeMonitor) return false;
  await nativeMonitor.start(serverUrl, token);
  return true;
}

export async function stopLanBackgroundMonitor(): Promise<void> {
  if (!nativeMonitor) return;
  try {
    await nativeMonitor.stop();
  } catch {
    // Ignore stop errors if service was not running.
  }
}

export async function setGuardianKeepAwake(enabled: boolean): Promise<void> {
  if (Platform.OS === 'web') return;
  try {
    if (enabled) {
      await activateKeepAwakeAsync(KEEP_AWAKE_TAG);
    } else {
      await deactivateKeepAwake(KEEP_AWAKE_TAG);
    }
  } catch {
    // Ignore keep-awake errors on unsupported platforms.
  }
}
