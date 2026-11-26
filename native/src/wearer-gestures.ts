export interface TouchPoint {
  x: number;
  y: number;
}

export type StrokeGesture =
  | 'tap'
  | 'swipe_left'
  | 'swipe_right'
  | 'swipe_up'
  | 'swipe_down'
  | 'shape_L'
  | 'shape_O';

export type TapAction =
  | 'status'
  | 'repeat_guide'
  | 'toggle_listening'
  | 'sos_hint'
  | 'sos';

export interface GuideInstruction {
  id: string;
  label: string;
  spoken: string;
}

export const SOS_TAP_THRESHOLD = 7;

export const ROLE_WELCOME_SPOKEN =
  'Welcome to PathGuide. Double tap anywhere on the screen for Wearer mode.';

export const WEARER_WELCOME_SPOKEN =
  'Wearer mode opened. Swipe right to hear the 5 gesture instructions, swipe left to go back, or draw a circle to mute.';

export const WEARER_GUIDE_STEPS: readonly GuideInstruction[] = [
  {
    id: 'sos',
    label: '1 / 5 · Emergency SOS',
    spoken: 'Instruction 1 of 5. Emergency S O S. Tap the screen 7 or more times quickly to alert your caregivers right away. Swipe right for the next instruction, or draw a circle to mute.',
  },
  {
    id: 'location',
    label: '2 / 5 · Live Location & Routes',
    spoken: 'Instruction 2 of 5. Live location and route learning start on automatically. Draw an L shape, down then right, to turn location sharing on or off.',
  },
  {
    id: 'guide',
    label: '3 / 5 · Instructions & Mute',
    spoken: 'Instruction 3 of 5. Swipe down in an I line anytime to restart these instructions. Swipe right for next, swipe left to go back, double tap to repeat, or draw a circle to mute speech.',
  },
  {
    id: 'mic',
    label: '4 / 5 · Microphone Alerts',
    spoken: 'Instruction 4 of 5. Microphone alerts. Triple tap anywhere to turn the microphone on or off. It listens for sudden loud sounds and crowded areas to alert your bodyband.',
  },
  {
    id: 'status',
    label: '5 / 5 · Status & Battery',
    spoken: 'Instruction 5 of 5. Status and battery. Tap once for quick status. Hold the screen, or swipe up, to hear your band connection, phone battery, and latest alert.',
  },
];

export function classifyTapCount(count: number): TapAction | null {
  if (count <= 0) return null;
  if (count === 1) return 'status';
  if (count === 2) return 'repeat_guide';
  if (count === 3) return 'toggle_listening';
  if (count >= SOS_TAP_THRESHOLD) return 'sos';
  return 'sos_hint';
}

function dist(a: TouchPoint, b: TouchPoint): number {
  return Math.hypot(b.x - a.x, b.y - a.y);
}

/**
 * Pure geometric recognizer for eyes-free 1-finger gestures:
 * - 'tap': minimal finger movement (< 24 px)
 * - 'shape_O': closed circle/loop (silence voice)
 * - 'shape_L': downward stroke followed by sharp rightward turn (toggle GPS location)
 * - 'swipe_down': straight vertical I stroke (instructions guide)
 * - 'swipe_up': full status & battery
 * - 'swipe_right' / 'swipe_left': next / previous instruction
 */
export function classifyStroke(points: readonly TouchPoint[]): StrokeGesture | null {
  if (points.length === 0) return null;
  const start = points[0];
  const end = points[points.length - 1];

  let minX = start.x;
  let maxX = start.x;
  let minY = start.y;
  let maxY = start.y;
  let pathLength = 0;
  let maxFromStart = 0;

  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
    const d0 = dist(start, p);
    if (d0 > maxFromStart) maxFromStart = d0;
    if (i > 0) pathLength += dist(points[i - 1], p);
  }

  if (maxFromStart < 24 && pathLength < 34) {
    return 'tap';
  }

  const width = maxX - minX;
  const height = maxY - minY;
  const diag = Math.hypot(width, height);
  const startToEnd = dist(start, end);

  // 1. Circle / loop ('O' shape): closed loop covering both axes with real angular sweep.
  if (
    points.length >= 10 &&
    pathLength >= 200 &&
    width >= 60 &&
    height >= 60 &&
    startToEnd <= Math.max(75, diag * 0.42) &&
    pathLength >= diag * 1.9
  ) {
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    let sweep = 0;
    let prevAngle = Math.atan2(points[0].y - cy, points[0].x - cx);
    for (let i = 1; i < points.length; i++) {
      const a = Math.atan2(points[i].y - cy, points[i].x - cx);
      let delta = a - prevAngle;
      while (delta > Math.PI) delta -= Math.PI * 2;
      while (delta < -Math.PI) delta += Math.PI * 2;
      sweep += delta;
      prevAngle = a;
    }
    if (Math.abs(sweep) >= 3.8) {
      return 'shape_O';
    }
  }

  // 2. 'L' shape (down then sharp right turn): find best corner point where leg 1 goes down and leg 2 goes right.
  if (points.length >= 5 && height >= 55 && width >= 50) {
    let bestCornerScore = 0;
    for (let i = 1; i < points.length - 1; i++) {
      const c = points[i];
      const dx1 = c.x - start.x;
      const dy1 = c.y - start.y;
      const dx2 = end.x - c.x;
      const dy2 = end.y - c.y;
      if (dy1 >= 55 && Math.abs(dx1) <= dy1 * 0.65 && dx2 >= 50 && Math.abs(dy2) <= dx2 * 0.65) {
        const score = dy1 + dx2;
        if (score > bestCornerScore) bestCornerScore = score;
      }
    }
    if (bestCornerScore > 0) {
      return 'shape_L';
    }
  }

  // 3. Straight directional swipes (including straight vertical 'I' stroke down for instructions).
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const absX = Math.abs(dx);
  const absY = Math.abs(dy);

  if (absX >= 60 && absX >= absY * 1.25) {
    return dx > 0 ? 'swipe_right' : 'swipe_left';
  }
  if (absY >= 65 && absY >= absX * 1.25) {
    return dy > 0 ? 'swipe_down' : 'swipe_up';
  }

  return null;
}
