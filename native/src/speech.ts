import { Platform } from 'react-native';
import { Asset } from 'expo-asset';
import { createAudioPlayer, type AudioPlayer } from 'expo-audio';
import { requireOptionalNativeModule } from 'expo-modules-core';
import * as Speech from 'expo-speech';
import { resolveVoiceClip } from './voice-clips';

interface ExpoAudioModeMod {
  setAudioModeAsync?: (mode: Record<string, unknown>) => Promise<void>;
  setIsAudioActiveAsync?: (isActive: boolean) => Promise<void>;
}

let speechGen = 0;
let recordingActive = false;
let activePlayer: AudioPlayer | null = null;
let activePlayerSub: { remove: () => void } | null = null;
let cachedBestVoiceId: string | null | undefined = undefined;
const resolvedClipUriCache = new Map<number, string>();

async function resolveLocalClipSource(assetId: number): Promise<number | { uri: string }> {
  const cached = resolvedClipUriCache.get(assetId);
  if (cached) return { uri: cached };
  try {
    const asset = Asset.fromModule(assetId);
    if (!asset.localUri) {
      await asset.downloadAsync();
    }
    const uri = asset.localUri ?? asset.uri;
    if (uri) {
      if (asset.localUri) resolvedClipUriCache.set(assetId, asset.localUri);
      return { uri };
    }
  } catch {
    // Fall back to direct module asset ID if Asset download fails.
  }
  return assetId;
}

export function setSpeechRecordingActive(active: boolean): void {
  recordingActive = active;
}

function disposeActivePlayer(): void {
  if (activePlayerSub) {
    try {
      activePlayerSub.remove();
    } catch {
      // ignore
    }
    activePlayerSub = null;
  }
  if (activePlayer) {
    try {
      activePlayer.pause();
    } catch {
      // ignore
    }
    try {
      activePlayer.remove();
    } catch {
      // ignore
    }
    activePlayer = null;
  }
}

/**
 * Configures and activates the iOS/Android audio session in full-volume loudspeaker
 * playback mode (`.playback` + `mode: .default` + `setActive(true)` on iOS),
 * avoiding the quiet earpiece / `.playAndRecord` attenuation when mic is off.
 */
async function ensureAudibleSpeechSession(): Promise<void> {
  if (Platform.OS === 'web') return;
  if (recordingActive) return;
  try {
    const mod = requireOptionalNativeModule<ExpoAudioModeMod>('ExpoAudio');
    if (!mod?.setAudioModeAsync || recordingActive) return;
    await mod.setAudioModeAsync({
      allowsRecording: false,
      playsInSilentMode: true,
      shouldRouteThroughEarpiece: false,
      interruptionMode: 'doNotMix',
    });
    if (mod.setIsAudioActiveAsync && !recordingActive) {
      await mod.setIsAudioActiveAsync(true);
    }
  } catch {
    // Ignore if audio module is unavailable; fallback playback still runs.
  }
}

/**
 * Picks the clearest available on-device English TTS voice (for dynamic phrases
 * like live battery readings), preferring Enhanced/Premium/neural voices over
 * legacy compact voices like iOS compact Samantha.
 */
async function pickBestSystemVoice(): Promise<string | undefined> {
  if (cachedBestVoiceId !== undefined) return cachedBestVoiceId ?? undefined;
  try {
    const voices = await Speech.getAvailableVoicesAsync();
    const enUs = voices.filter(v => {
      const lang = (v.language || '').toLowerCase().replace('_', '-');
      return lang === 'en-us' || lang.startsWith('en-us-');
    });
    const pool = enUs.length > 0 ? enUs : voices.filter(v => (v.language || '').toLowerCase().startsWith('en'));

    const score = (v: Speech.Voice): number => {
      const id = (v.identifier || '').toLowerCase();
      const name = (v.name || '').toLowerCase();
      const q = String(v.quality || '').toLowerCase();
      let s = 0;
      if (q === 'enhanced') s += 100;
      if (id.includes('premium') || name.includes('premium')) s += 90;
      if (id.includes('enhanced') || name.includes('enhanced')) s += 80;
      if (id.includes('siri') || name.includes('siri')) s += 70;
      if (id.includes('ava') || id.includes('allison') || id.includes('zoe') || id.includes('evan') || id.includes('tom')) {
        s += 40;
      }
      // Prefer Google neural voices on Android (e.g., en-us-x-sfg-local / network)
      if (Platform.OS === 'android' && id.includes('en-us-x-')) s += 50;
      // Penalize novelty / robotic iOS voices
      if (
        id.includes('novelty') ||
        id.includes('eloquence') ||
        name.includes('zarvox') ||
        name.includes('trinoids') ||
        name.includes('whisper') ||
        name.includes('albert') ||
        name.includes('fred')
      ) {
        s -= 200;
      }
      if ((v.language || '').toLowerCase().replace('_', '-') === 'en-us') s += 15;
      return s;
    };

    pool.sort((a, b) => score(b) - score(a));
    cachedBestVoiceId = pool[0]?.identifier ?? null;
  } catch {
    cachedBestVoiceId = null;
  }
  return cachedBestVoiceId ?? undefined;
}

export function stopSpeech(): void {
  speechGen += 1;
  if (Platform.OS === 'web') return;
  disposeActivePlayer();
  void Speech.stop().catch(() => {});
}

export interface SpeakOptions {
  rate?: number;
  pitch?: number;
  onStart?: () => void;
  onDone?: () => void;
  onStopped?: () => void;
  onError?: () => void;
}

async function speakWithSystemTts(gen: number, text: string, opts: SpeakOptions): Promise<void> {
  if (gen !== speechGen) return;
  const bestVoice = await pickBestSystemVoice();
  if (gen !== speechGen) return;

  try {
    Speech.speak(text, {
      language: 'en-US',
      ...(bestVoice ? { voice: bestVoice } : {}),
      rate: opts.rate ?? 0.94,
      pitch: opts.pitch ?? 1.0,
      volume: 1.0,
      ...(Platform.OS === 'ios' ? { useApplicationAudioSession: true } : {}),
      onStart: () => {
        if (gen === speechGen) opts.onStart?.();
      },
      onDone: () => {
        if (gen === speechGen) opts.onDone?.();
      },
      onStopped: () => {
        if (gen === speechGen) opts.onStopped?.();
      },
      onError: () => {
        if (gen === speechGen) opts.onError?.();
      },
    });
  } catch {
    if (gen === speechGen) opts.onError?.();
  }
}

/**
 * Reliable cross-platform voice guide helper.
 *
 * 1. For known PathGuide prompts, plays bundled open-source Piper neural TTS clips
 *    (`en_US-lessac-high`, loudness-normalized to -13 LUFS) via `expo-audio` at full
 *    loudspeaker volume — crisp enunciation and dramatically louder than OS TTS.
 * 2. For dynamic runtime text (e.g., live battery %), uses `expo-speech` with the
 *    highest-quality available Enhanced/Premium voice on the device.
 */
export function speakLoudly(text: string, opts: SpeakOptions = {}): () => void {
  const gen = ++speechGen;
  if (Platform.OS === 'web' || !text.trim()) {
    opts.onDone?.();
    return () => {};
  }

  void (async () => {
    disposeActivePlayer();
    await ensureAudibleSpeechSession();
    if (gen !== speechGen) return;

    try {
      const speaking = await Speech.isSpeakingAsync();
      if (gen !== speechGen) return;
      if (speaking) {
        await Speech.stop();
        await new Promise(resolve => setTimeout(resolve, 90));
      }
    } catch {
      // Proceed even if isSpeakingAsync fails.
    }

    if (gen !== speechGen) return;

    const clipAsset = resolveVoiceClip(text);
    if (clipAsset !== null) {
      try {
        const localSource = await resolveLocalClipSource(clipAsset);
        if (gen !== speechGen) return;

        const player = createAudioPlayer(localSource, {
          updateInterval: 100,
          keepAudioSessionActive: true,
        });
        if (gen !== speechGen) {
          player.remove();
          return;
        }
        activePlayer = player;
        player.volume = 1.0;

        let started = false;
        let settled = false;

        const sub = player.addListener('playbackStatusUpdate', status => {
          if (gen !== speechGen || settled) return;
          if (status.error) {
            settled = true;
            disposeActivePlayer();
            void speakWithSystemTts(gen, text, opts);
            return;
          }
          if (status.playing && !started) {
            started = true;
            opts.onStart?.();
          }
          if (status.didJustFinish) {
            settled = true;
            disposeActivePlayer();
            opts.onDone?.();
          }
        });
        activePlayerSub = sub;
        player.play();
        return;
      } catch {
        disposeActivePlayer();
        if (gen !== speechGen) return;
      }
    }

    await speakWithSystemTts(gen, text, opts);
  })();

  return () => {
    if (gen === speechGen) {
      stopSpeech();
    }
  };
}
