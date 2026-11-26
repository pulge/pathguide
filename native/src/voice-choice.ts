export type VoiceChoice = '1' | '2' | 'repeat' | 'sos';

const CHOICE_1_TOKENS = new Set([
  '1', 'one', 'won', 'first', 'wearer', 'yes', 'yeah', 'yep', 'voice', 'share', 'pair', 'confirm', 'start',
]);

const CHOICE_2_TOKENS = new Set([
  '2', 'two', 'too', 'to', 'second', 'guardian', 'caregiver', 'no', 'nope', 'text', 'skip', 'cancel', 'back', 'stop',
]);

const REPEAT_TOKENS = new Set(['repeat', 'again', 'pardon', 'what']);
const SOS_TOKENS = new Set(['sos', 'help', 'emergency']);

/**
 * Pure parser that maps a spoken transcript (or array of recognition hypotheses)
 * into a simple numbered choice ('1' | '2' | 'repeat' | 'sos') for eyes-free onboarding.
 */
export function parseVoiceChoice(input: string | readonly string[]): VoiceChoice | null {
  const candidates = typeof input === 'string' ? [input] : input;
  for (const raw of candidates) {
    const clean = raw.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').trim();
    if (!clean) continue;
    if (clean.includes('s o s') || clean.includes('emergency') || clean.includes('need help')) {
      return 'sos';
    }
    const words = clean.split(/\s+/);
    for (const w of words) {
      if (SOS_TOKENS.has(w)) return 'sos';
    }
    for (const w of words) {
      if (REPEAT_TOKENS.has(w)) return 'repeat';
    }
    for (const w of words) {
      if (CHOICE_1_TOKENS.has(w)) return '1';
      if (CHOICE_2_TOKENS.has(w)) return '2';
    }
  }
  return null;
}
