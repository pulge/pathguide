import { PermissionsAndroid, Platform } from 'react-native';
import { requireOptionalNativeModule } from 'expo-modules-core';
import { speakLoudly, stopSpeech } from './speech';
import { parseVoiceChoice, type VoiceChoice } from './voice-choice';

export type VoicePromptPhase = 'idle' | 'speaking' | 'listening' | 'ready' | 'muted';

interface VoiceCommandNative {
  isAvailable(): boolean;
  listenOnce(): Promise<{
    choice?: string;
    transcript?: string;
    available?: boolean;
    permissionDenied?: boolean;
    cancelled?: boolean;
    errorCode?: number;
  }>;
  stop(): Promise<void>;
}

const nativeVoice: VoiceCommandNative | null =
  Platform.OS === 'android'
    ? requireOptionalNativeModule<VoiceCommandNative>('VoiceCommand')
    : null;

export function isVoiceCommandSupported(): boolean {
  if (!nativeVoice || Platform.OS !== 'android') return false;
  try {
    return nativeVoice.isAvailable();
  } catch {
    return false;
  }
}

export function stopVoiceSession(): void {
  stopSpeech();
  if (nativeVoice) {
    void nativeVoice.stop().catch(() => {});
  }
}

async function ensureMicPermissionForVoice(): Promise<boolean> {
  if (Platform.OS !== 'android') return false;
  try {
    const granted = await PermissionsAndroid.check(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
    if (granted) return true;
    const res = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO, {
      title: 'Voice-guided setup',
      message: 'PathGuide uses your microphone to hear spoken choices like 1 or 2.',
      buttonPositive: 'Allow',
      buttonNegative: 'Not now',
    });
    return res === PermissionsAndroid.RESULTS.GRANTED;
  } catch {
    return false;
  }
}

export interface SpeakAndListenOptions {
  enabled: boolean;
  listenForChoice: boolean;
  onPhase: (phase: VoicePromptPhase) => void;
  onChoice: (choice: VoiceChoice, transcript: string) => void;
}

/**
 * Speaks a concise voice prompt immediately and—on Android builds with native
 * SpeechRecognizer—automatically listens for "1", "2", "repeat", or "SOS" once
 * the prompt finishes. Returns a cleanup function that cancels speech & listening.
 */
export function startVoicePromptSession(prompt: string, opts: SpeakAndListenOptions): () => void {
  let cancelled = false;

  if (!opts.enabled || Platform.OS === 'web') {
    stopVoiceSession();
    opts.onPhase(opts.enabled ? 'ready' : 'muted');
    return () => {
      cancelled = true;
    };
  }
  if (nativeVoice) {
    void nativeVoice.stop().catch(() => {});
  }

  const beginListening = async () => {
    if (cancelled) return;
    if (!opts.listenForChoice || !isVoiceCommandSupported() || !nativeVoice) {
      opts.onPhase('ready');
      return;
    }
    const ok = await ensureMicPermissionForVoice();
    if (cancelled) return;
    if (!ok) {
      opts.onPhase('ready');
      return;
    }
    opts.onPhase('listening');
    try {
      const result = await nativeVoice.listenOnce();
      if (cancelled) return;
      const transcript = result?.transcript ?? '';
      const rawChoice = result?.choice ? parseVoiceChoice(result.choice) : parseVoiceChoice(transcript);
      if (rawChoice) {
        opts.onPhase('ready');
        opts.onChoice(rawChoice, transcript);
        return;
      }
      opts.onPhase('ready');
    } catch {
      if (!cancelled) opts.onPhase('ready');
    }
  };

  opts.onPhase('speaking');
  const cancelSpeak = speakLoudly(prompt, {
    rate: 0.94,
    onDone: () => {
      if (!cancelled) void beginListening();
    },
    onStopped: () => {
      if (!cancelled) opts.onPhase('ready');
    },
    onError: () => {
      if (!cancelled) void beginListening();
    },
  });

  return () => {
    cancelled = true;
    cancelSpeak();
    stopVoiceSession();
  };
}
