/**
 * Maps static PathGuide voice prompts to bundled, loudness-normalized (-13 LUFS)
 * open-source Piper neural TTS clips (`en_US-lessac-high`, MIT license).
 *
 * Regenerate clips with:
 *   native/.tools/tts-venv/Scripts/python.exe tools/make_native_voice_clips.py
 */

function normalizeKey(text: string): string {
  return text.trim().replace(/\s+/g, ' ');
}

const CLIP_TABLE: Readonly<Record<string, number>> = {
  [normalizeKey(
    'Welcome to PathGuide. Double tap anywhere on the screen for Wearer mode.',
  )]: require('../assets/voice/role_welcome.mp3'),

  [normalizeKey(
    'Wearer mode opened. Swipe right to hear the 5 gesture instructions, swipe left to go back, or draw a circle to mute.',
  )]: require('../assets/voice/wearer_welcome.mp3'),

  [normalizeKey(
    'Instruction 1 of 5. Emergency S O S. Tap the screen 7 or more times quickly to alert your caregivers right away. Swipe right for the next instruction, or draw a circle to mute.',
  )]: require('../assets/voice/guide_1.mp3'),

  [normalizeKey(
    'Instruction 2 of 5. Live location and route learning start on automatically. Draw an L shape, down then right, to turn location sharing on or off.',
  )]: require('../assets/voice/guide_2.mp3'),

  [normalizeKey(
    'Instruction 3 of 5. Swipe down in an I line anytime to restart these instructions. Swipe right for next, swipe left to go back, double tap to repeat, or draw a circle to mute speech.',
  )]: require('../assets/voice/guide_3.mp3'),

  [normalizeKey(
    'Instruction 4 of 5. Microphone alerts. Triple tap anywhere to turn the microphone on or off. It listens for sudden loud sounds and crowded areas to alert your bodyband.',
  )]: require('../assets/voice/guide_4.mp3'),

  [normalizeKey(
    'Instruction 5 of 5. Status and battery. Tap once for quick status. Hold the screen, or swipe up, to hear your band connection, phone battery, and latest alert.',
  )]: require('../assets/voice/guide_5.mp3'),

  [normalizeKey('Wearer mode opened.')]: require('../assets/voice/wearer_opened.mp3'),
  [normalizeKey('Guardian mode opened.')]: require('../assets/voice/guardian_opened.mp3'),
  [normalizeKey('Live location sharing started.')]: require('../assets/voice/gps_on.mp3'),
  [normalizeKey('Location sharing stopped.')]: require('../assets/voice/gps_off.mp3'),
  [normalizeKey('Send an SOS alert now? Say 1 for yes, send SOS, or say 2 to cancel.')]:
    require('../assets/voice/sos_confirm.mp3'),
  [normalizeKey('SOS alert sent to your caregivers.')]: require('../assets/voice/sos_sent.mp3'),
  [normalizeKey('SOS cancelled.')]: require('../assets/voice/sos_cancelled.mp3'),
  [normalizeKey('Tap 7 or more times quickly to send Emergency S O S.')]:
    require('../assets/voice/sos_hint.mp3'),
  [normalizeKey('Emergency S O S. Wearer needs help.')]: require('../assets/voice/sos_alarm.mp3'),
  [normalizeKey('Alert. Band went offline.')]: require('../assets/voice/alert_offline.mp3'),
  [normalizeKey('Alert. Wearer is away from familiar routes.')]:
    require('../assets/voice/alert_route.mp3'),
  [normalizeKey('Alert. Bodyband battery is low.')]:
    require('../assets/voice/alert_low_battery.mp3'),
  [normalizeKey(
    'Phone is not paired yet. Switch to UI mode at the top right to pair with your caregiver.',
  )]: require('../assets/voice/not_paired_sos.mp3'),
  [normalizeKey('Phone is not paired yet. Switch to UI mode at the top right to pair.')]:
    require('../assets/voice/not_paired_gps.mp3'),
  [normalizeKey('Microphone active for loud sound and crowd alerts.')]:
    require('../assets/voice/mic_on.mp3'),
  [normalizeKey('Microphone paused.')]: require('../assets/voice/mic_off.mp3'),
};

export function resolveVoiceClip(text: string): number | null {
  return CLIP_TABLE[normalizeKey(text)] ?? null;
}
