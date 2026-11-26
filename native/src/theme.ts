import { Platform, type ViewStyle } from 'react-native';

export interface ApplePalette {
  isDark: boolean;
  // Content Layer (never glass-on-glass)
  canvas: string;
  card: string;
  cardPressed: string;
  fill: string;
  fillStrong: string;
  separator: string;
  // Labels
  label: string;
  secondaryLabel: string;
  tertiaryLabel: string;
  // Apple Semantic System Colors (AA/AAA legible)
  blue: string;
  blueSoft: string;
  onBlue: string;
  green: string;
  greenSoft: string;
  orange: string;
  orangeSoft: string;
  red: string;
  redSoft: string;
  indigo: string;
  // Liquid Glass Control Layer (navigation & floating controls only)
  glassFallback: string;
  glassTint: 'systemChromeMaterialLight' | 'systemChromeMaterialDark';
  glassBorder: string;
  glassActivePill: string;
  // Subtle elevation
  cardShadow: ViewStyle;
  glassShadow: ViewStyle;
}

export const RADII = {
  card: 24,
  control: 18,
  input: 14,
  badge: 9,
  pill: 999,
} as const;

export function applePalette(isDark: boolean): ApplePalette {
  if (isDark) {
    return {
      isDark: true,
      canvas: '#000000',
      card: '#1C1C1E',
      cardPressed: '#2C2C2E',
      fill: 'rgba(120, 120, 128, 0.24)',
      fillStrong: 'rgba(120, 120, 128, 0.36)',
      separator: 'rgba(84, 84, 88, 0.55)',
      label: '#FFFFFF',
      secondaryLabel: 'rgba(235, 235, 245, 0.68)',
      tertiaryLabel: 'rgba(235, 235, 245, 0.42)',
      blue: '#0A84FF',
      blueSoft: 'rgba(10, 132, 255, 0.18)',
      onBlue: '#FFFFFF',
      green: '#30D158',
      greenSoft: 'rgba(48, 209, 88, 0.18)',
      orange: '#FF9F0A',
      orangeSoft: 'rgba(255, 159, 10, 0.18)',
      red: '#FF453A',
      redSoft: 'rgba(255, 69, 58, 0.18)',
      indigo: '#5E5CE6',
      glassFallback: 'rgba(28, 28, 30, 0.94)',
      glassTint: 'systemChromeMaterialDark',
      glassBorder: 'rgba(255, 255, 255, 0.16)',
      glassActivePill: 'rgba(255, 255, 255, 0.14)',
      cardShadow: Platform.select({
        ios: { shadowColor: '#000', shadowOpacity: 0.28, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
        default: { elevation: 2 },
      }) as ViewStyle,
      glassShadow: Platform.select({
        ios: { shadowColor: '#000', shadowOpacity: 0.48, shadowRadius: 20, shadowOffset: { width: 0, height: 8 } },
        default: { elevation: 8 },
      }) as ViewStyle,
    };
  }
  return {
    isDark: false,
    canvas: '#F2F2F7',
    card: '#FFFFFF',
    cardPressed: '#E5E5EA',
    fill: 'rgba(120, 120, 128, 0.12)',
    fillStrong: 'rgba(120, 120, 128, 0.2)',
    separator: 'rgba(60, 60, 67, 0.14)',
    label: '#000000',
    secondaryLabel: 'rgba(60, 60, 67, 0.68)',
    tertiaryLabel: 'rgba(60, 60, 67, 0.44)',
    blue: '#007AFF',
    blueSoft: 'rgba(0, 122, 255, 0.12)',
    onBlue: '#FFFFFF',
    green: '#248A3D',
    greenSoft: 'rgba(36, 138, 61, 0.13)',
    orange: '#B25000',
    orangeSoft: 'rgba(255, 149, 0, 0.15)',
    red: '#D70015',
    redSoft: 'rgba(215, 0, 21, 0.11)',
    indigo: '#5856D6',
    glassFallback: 'rgba(255, 255, 255, 0.94)',
    glassTint: 'systemChromeMaterialLight',
    glassBorder: 'rgba(255, 255, 255, 0.72)',
    glassActivePill: 'rgba(0, 122, 255, 0.13)',
    cardShadow: Platform.select({
      ios: { shadowColor: '#000', shadowOpacity: 0.05, shadowRadius: 10, shadowOffset: { width: 0, height: 2 } },
      default: { elevation: 1 },
    }) as ViewStyle,
    glassShadow: Platform.select({
      ios: { shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 18, shadowOffset: { width: 0, height: 8 } },
      default: { elevation: 6 },
    }) as ViewStyle,
  };
}

/** Normalize digital dBFS (-80..0) into a 0..1 bar fraction for visual acoustic feedback. */
export function dbfsFraction(dbfs: number): number {
  if (!Number.isFinite(dbfs)) return 0;
  return Math.max(0, Math.min(1, (dbfs + 70) / 65));
}
