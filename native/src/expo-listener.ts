import { Platform } from 'react-native';
import { requireOptionalNativeModule } from 'expo-modules-core';
import { NoiseDetector } from './detector';
import { relayAddress, type ListeningStatus } from './relay';
import { setSpeechRecordingActive } from './speech';
import type { Listener } from './listener';

/** Minimal LOW_QUALITY + metering recording options (matches expo-audio RecordingPresets.LOW_QUALITY without importing expo-asset). */
const METERING_OPTIONS = {
  extension: '.m4a',
  sampleRate: 16_000,
  numberOfChannels: 1,
  bitRate: 64_000,
  isMeteringEnabled: true,
  android: { extension: '.3gp', outputFormat: '3gp', audioEncoder: 'amr_nb' },
  ios: { audioQuality: 32, outputFormat: 'aac ', linearPCMBitDepth: 16, linearPCMIsBigEndian: false, linearPCMIsFloat: false },
  web: { mimeType: 'audio/webm', bitsPerSecond: 64_000 },
};

interface ExpoAudioNative {
  requestRecordingPermissionsAsync(): Promise<{ granted: boolean }>;
  setAudioModeAsync(mode: Record<string, unknown>): Promise<void>;
  AudioRecorder: new (options: Record<string, unknown>) => {
    prepareToRecordAsync(options?: Record<string, unknown>): Promise<void>;
    record(): void;
    stop(): Promise<void>;
    getStatus(): { isRecording: boolean; metering?: number };
  };
  AudioStream?: new (options: { sampleRate: number; channels: number; encoding: string }) => {
    addListener(event: string, cb: (payload: { data?: ArrayBuffer; sampleRate?: number }) => void): { remove(): void };
    start(): Promise<void>;
    stop(): void;
  };
}

function nowMonotonic(): number {
  return typeof performance !== 'undefined' && typeof performance.now === 'function'
    ? Math.round(performance.now())
    : Date.now();
}

async function fetchWithTimeout(url: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Expo Go / iOS fallback listener built on expo-audio.
 * Prefers in-memory AudioStream PCM when available; falls back to AudioRecorder metering.
 * Note: locked-screen reliability on iOS inside Expo Go is unverified (iOS may suspend JS timers).
 */
export function createExpoListener(): Listener | null {
  if (Platform.OS === 'web') return null;
  const audioMod = requireOptionalNativeModule<ExpoAudioNative>('ExpoAudio');
  if (!audioMod) return null;

  let active = false;
  let sending = false;
  let checkedAt = -1;
  let healthTimer: ReturnType<typeof setInterval> | null = null;
  let meterTimer: ReturnType<typeof setInterval> | null = null;
  let streamSub: { remove(): void } | null = null;
  let activeStream: { stop(): void } | null = null;
  let activeRecorder: { stop(): Promise<void>; getStatus(): { isRecording: boolean; metering?: number } } | null = null;
  let state: ListeningStatus = {
    running: false, calibrated: false, message: 'Stopped', relayUrl: '',
    relay: false, band: false, audio: false, healthAgeMs: -1,
    dbfs: -90, baseline: -90, lastEvent: '',
  };

  async function checkHealth(url: string) {
    if (!active) return;
    try {
      const res = await fetchWithTimeout(`${url}/health`, { method: 'GET' }, 900);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const body = (await res.json()) as { band?: boolean; audio?: boolean };
      if (!active) return;
      checkedAt = nowMonotonic();
      state = { ...state, relay: true, band: Boolean(body.band), audio: Boolean(body.audio) };
    } catch {
      if (!active) return;
      checkedAt = nowMonotonic();
      state = { ...state, relay: false, band: false, audio: false };
    }
  }

  function sendEvent(url: string, kind: 'crowd' | 'spike', detectedAt: number) {
    if (!active || sending) return;
    sending = true;
    state = { ...state, lastEvent: `${kind} detected; contacting relay` };
    void (async () => {
      try {
        if (!active) return;
        if (nowMonotonic() - detectedAt > 250) {
          state = { ...state, lastEvent: `${kind}: expired before send; not retried` };
          return;
        }
        const res = await fetchWithTimeout(
          `${url}/noise`,
          { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind }) },
          900,
        );
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const result = (await res.json()) as { sent?: boolean; reason?: string; motor_ms?: number | null; voice?: boolean };
        const elapsed = nowMonotonic() - detectedAt;
        const description = !result.sent
          ? `held: ${result.reason || 'relay declined'}`
          : result.motor_ms != null && result.voice
            ? 'relay reports motor and voice sent'
            : 'relay reports incomplete output';
        if (active) {
          state = { ...state, lastEvent: `${kind}: ${description} (${elapsed} ms to reply; playback unconfirmed)` };
        }
      } catch {
        if (active) {
          state = { ...state, lastEvent: `${kind}: relay reply unavailable; delivery unknown, not retried` };
        }
      } finally {
        sending = false;
      }
    })();
  }

  async function cleanup(message: string) {
    active = false;
    setSpeechRecordingActive(false);
    if (healthTimer) { clearInterval(healthTimer); healthTimer = null; }
    if (meterTimer) { clearInterval(meterTimer); meterTimer = null; }
    if (streamSub) { streamSub.remove(); streamSub = null; }
    if (activeStream) {
      try { activeStream.stop(); } catch { /* ignore */ }
      activeStream = null;
    }
    if (activeRecorder) {
      try { await activeRecorder.stop(); } catch { /* ignore */ }
      activeRecorder = null;
    }
    try {
      await audioMod?.setAudioModeAsync({
        allowsRecording: false,
        playsInSilentMode: true,
        shouldRouteThroughEarpiece: false,
        interruptionMode: 'doNotMix',
      });
    } catch {
      // Ignore audio mode reset errors on cleanup.
    }
    checkedAt = -1;
    state = {
      ...state, running: false, calibrated: false, message,
      relay: false, band: false, audio: false, healthAgeMs: -1,
    };
  }

  return {
    async start(address: string) {
      if (active) return;
      const url = relayAddress(address);
      setSpeechRecordingActive(true);
      try {
        const perm = await audioMod.requestRecordingPermissionsAsync();
        if (!perm.granted) {
          setSpeechRecordingActive(false);
          throw new Error('Microphone permission is needed. Allow it in device settings to start listening.');
        }
        await audioMod.setAudioModeAsync({
          allowsRecording: true,
          playsInSilentMode: true,
          shouldRouteThroughEarpiece: false,
          shouldPlayInBackground: true,
          allowsBackgroundRecording: true,
          interruptionMode: 'mixWithOthers',
        });
      } catch (e) {
        setSpeechRecordingActive(false);
        throw e;
      }

      const detector = new NoiseDetector();
      active = true;
      checkedAt = -1;
      state = {
        running: true, calibrated: false, message: 'Learning quiet level — wait 3 seconds',
        relayUrl: url, relay: false, band: false, audio: false, healthAgeMs: -1,
        dbfs: -90, baseline: -90, lastEvent: '',
      };

      const feed = (dbfs: number, frameMs: number) => {
        if (!active) return;
        const now = nowMonotonic();
        const kind = detector.accept(dbfs, now, frameMs);
        state = {
          ...state,
          calibrated: detector.calibrated,
          dbfs: detector.level,
          baseline: detector.baseline,
          message: detector.calibrated ? 'Listening (Expo Go)' : 'Learning quiet level — wait 3 seconds',
        };
        if (kind) sendEvent(url, kind, now);
      };

      let startedStream = false;
      if (typeof audioMod.AudioStream === 'function') {
        try {
          const stream = new audioMod.AudioStream({ sampleRate: 16_000, channels: 1, encoding: 'int16' });
          let pending: number[] = [];
          streamSub = stream.addListener('audioStreamBuffer', buf => {
            if (!active || !buf?.data) return;
            const samples = new Int16Array(buf.data);
            const rate = buf.sampleRate && buf.sampleRate > 0 ? buf.sampleRate : 16_000;
            const windowSize = Math.max(160, Math.round(rate / 10));
            for (let i = 0; i < samples.length; i++) pending.push(samples[i]);
            while (pending.length >= windowSize) {
              const slice = Int16Array.from(pending.splice(0, windowSize));
              feed(NoiseDetector.dbfsFromInt16(slice), 100);
            }
          });
          await stream.start();
          activeStream = stream;
          startedStream = true;
        } catch {
          if (streamSub) { streamSub.remove(); streamSub = null; }
          activeStream = null;
        }
      }

      if (!startedStream) {
        try {
          const options = METERING_OPTIONS;
          const recorder = new audioMod.AudioRecorder(options);
          await recorder.prepareToRecordAsync(options);
          recorder.record();
          activeRecorder = recorder;
          let lastPoll = nowMonotonic();
          meterTimer = setInterval(() => {
            if (!active || !activeRecorder) return;
            try {
              const st = activeRecorder.getStatus();
              if (!st.isRecording) return;
              const now = nowMonotonic();
              const dt = Math.max(20, Math.min(250, now - lastPoll));
              lastPoll = now;
              if (typeof st.metering === 'number' && Number.isFinite(st.metering)) {
                feed(st.metering, dt);
              }
            } catch {
              void cleanup('Listening stopped: microphone error');
            }
          }, 100);
        } catch (err) {
          await cleanup(`Cannot start listening: ${err instanceof Error ? err.message : 'microphone unavailable'}`);
          throw err;
        }
      }

      void checkHealth(url);
      healthTimer = setInterval(() => { void checkHealth(url); }, 2000);
    },

    async stop() {
      await cleanup('Stopped');
    },

    status(): ListeningStatus {
      return {
        ...state,
        healthAgeMs: checkedAt < 0 ? -1 : nowMonotonic() - checkedAt,
      };
    },
  };
}
