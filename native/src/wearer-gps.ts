import { Platform } from 'react-native';
import * as Battery from 'expo-battery';
import * as Location from 'expo-location';
import { speakLoudly, stopSpeech } from './speech';

export interface GpsFix {
  lat: number;
  lon: number;
  accuracyM: number | null;
}

export interface PhoneBatteryInfo {
  battery: number;
  charging: boolean;
}

/**
 * Reads the wearer's phone battery via expo-battery.
 * Returns null on web or simulators where battery level is unavailable (-1),
 * so we never invent or fake a battery percentage.
 */
export async function readPhoneBattery(): Promise<PhoneBatteryInfo | null> {
  if (Platform.OS === 'web') return null;
  try {
    const [level, state] = await Promise.all([
      Battery.getBatteryLevelAsync(),
      Battery.getBatteryStateAsync(),
    ]);
    if (typeof level !== 'number' || !Number.isFinite(level) || level < 0 || level > 1) {
      return null;
    }
    const pct = Math.max(0, Math.min(100, Math.round(level * 100)));
    const charging =
      state === Battery.BatteryState.CHARGING || state === Battery.BatteryState.FULL;
    return { battery: pct, charging };
  } catch {
    return null;
  }
}

export function speakPrompt(text: string, enabled: boolean): void {
  if (!enabled || Platform.OS === 'web') return;
  speakLoudly(text, { rate: 0.95 });
}

export function stopSpeaking(): void {
  stopSpeech();
}

export async function startWearerGps(
  onFix: (fix: GpsFix) => void,
  onError: (message: string) => void,
): Promise<() => void> {
  if (Platform.OS === 'web') {
    throw new Error('Phone GPS sharing is available on iPhone and Android.');
  }
  const perm = await Location.requestForegroundPermissionsAsync();
  if (perm.status !== 'granted') {
    throw new Error('Location permission is needed to share live GPS with your caregiver.');
  }
  try {
    const initial = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
    onFix({
      lat: initial.coords.latitude,
      lon: initial.coords.longitude,
      accuracyM: initial.coords.accuracy ?? null,
    });
  } catch {
    // Watch callback will deliver the first fix once GPS locks.
  }
  const sub = await Location.watchPositionAsync(
    {
      accuracy: Location.Accuracy.Balanced,
      timeInterval: 5000,
      distanceInterval: 5,
    },
    pos => {
      onFix({
        lat: pos.coords.latitude,
        lon: pos.coords.longitude,
        accuracyM: pos.coords.accuracy ?? null,
      });
    },
  );
  return () => {
    try {
      sub.remove();
    } catch {
      onError('Could not cleanly stop GPS watcher.');
    }
  };
}
