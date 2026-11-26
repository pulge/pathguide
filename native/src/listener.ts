import { requireOptionalNativeModule } from 'expo-modules-core';
import { createExpoListener } from './expo-listener';
import type { ListeningStatus } from './relay';

export interface Listener {
  start(address: string): Promise<void>;
  stop(): Promise<void>;
  status(): ListeningStatus;
}

export type EngineMode = 'android-service' | 'expo-audio' | 'preview';

const nativeAndroidListener = requireOptionalNativeModule<Listener>('NoiseListener');
const expoFallbackListener = nativeAndroidListener ? null : createExpoListener();

export const listener: Listener | null = nativeAndroidListener ?? expoFallbackListener;
export const engineMode: EngineMode = nativeAndroidListener
  ? 'android-service'
  : expoFallbackListener
    ? 'expo-audio'
    : 'preview';

export const stopped: ListeningStatus = {
  running: false, calibrated: false, message: 'Stopped', relayUrl: '',
  relay: false, band: false, audio: false, healthAgeMs: -1,
  dbfs: -90, baseline: -90, lastEvent: '',
};
