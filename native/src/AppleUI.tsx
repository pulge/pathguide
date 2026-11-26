import React, { useEffect, useState } from 'react';
import { AccessibilityInfo, Platform, StyleSheet, Text, TouchableOpacity, View, type StyleProp, type ViewStyle } from 'react-native';
import { BlurView } from 'expo-blur';
import Ionicons from '@expo/vector-icons/Ionicons';
import { type ApplePalette, dbfsFraction, RADII } from './theme';

export function useReduceTransparency(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (Platform.OS === 'web') return;
    let mounted = true;
    void AccessibilityInfo.isReduceTransparencyEnabled()
      .then(v => { if (mounted) setReduced(Boolean(v)); })
      .catch(() => {});
    const sub = AccessibilityInfo.addEventListener('reduceTransparencyChanged', v => {
      setReduced(Boolean(v));
    });
    return () => {
      mounted = false;
      sub.remove();
    };
  }, []);
  return reduced;
}

interface LiquidGlassProps {
  palette: ApplePalette;
  reduceTransparency: boolean;
  borderRadius?: number;
  style?: StyleProp<ViewStyle>;
  children: React.ReactNode;
}

/**
 * Apple HIG Liquid Glass control-layer container.
 * Reserved strictly for floating navigation & control islands (never content cards).
 * Falls back to an opaque high-contrast fill when Reduce Transparency is enabled.
 */
export function LiquidGlass({
  palette,
  reduceTransparency,
  borderRadius = RADII.pill,
  style,
  children,
}: LiquidGlassProps) {
  const useBlur = !reduceTransparency && Platform.OS !== 'web';
  return (
    <View
      style={[
        palette.glassShadow,
        {
          borderRadius,
          borderWidth: StyleSheet.hairlineWidth * 2,
          borderColor: palette.glassBorder,
          backgroundColor: useBlur ? (palette.isDark ? 'rgba(28,28,30,0.55)' : 'rgba(255,255,255,0.62)') : palette.glassFallback,
        },
        style,
      ]}
    >
      <View style={{ borderRadius, overflow: 'hidden' }}>
        {useBlur ? (
          <BlurView intensity={75} tint={palette.glassTint} style={{ width: '100%' }}>
            {children}
          </BlurView>
        ) : (
          children
        )}
      </View>
    </View>
  );
}

interface GroupedSectionProps {
  palette: ApplePalette;
  title?: string;
  footer?: string;
  children: React.ReactNode;
}

/** Apple HIG Inset Grouped List container (standard content material, concentric geometry). */
export function GroupedSection({ palette, title, footer, children }: GroupedSectionProps) {
  return (
    <View style={{ gap: 7 }}>
      {!!title && (
        <Text
          accessibilityRole="header"
          style={{
            color: palette.secondaryLabel,
            fontSize: 13,
            fontWeight: '600',
            paddingHorizontal: 16,
            letterSpacing: -0.08,
          }}
        >
          {title}
        </Text>
      )}
      <View
        style={[
          palette.cardShadow,
          {
            backgroundColor: palette.card,
            borderRadius: RADII.card,
            borderWidth: palette.isDark ? StyleSheet.hairlineWidth : 0,
            borderColor: palette.separator,
            overflow: 'hidden',
          },
        ]}
      >
        {children}
      </View>
      {!!footer && (
        <Text
          style={{
            color: palette.secondaryLabel,
            fontSize: 12.5,
            lineHeight: 17,
            paddingHorizontal: 16,
          }}
        >
          {footer}
        </Text>
      )}
    </View>
  );
}

export function Hairline({ palette, inset = 60 }: { palette: ApplePalette; inset?: number }) {
  return (
    <View
      style={{
        height: StyleSheet.hairlineWidth,
        backgroundColor: palette.separator,
        marginLeft: inset,
      }}
    />
  );
}

interface GroupedRowProps {
  palette: ApplePalette;
  icon: React.ComponentProps<typeof Ionicons>['name'];
  iconBg: string;
  iconColor?: string;
  title: string;
  subtitle?: string;
  trailing?: React.ReactNode;
  chevron?: boolean;
  disabled?: boolean;
  onPress?: () => void;
  accessibilityLabel?: string;
  accessibilityState?: { expanded?: boolean; disabled?: boolean };
}

export function GroupedRow({
  palette,
  icon,
  iconBg,
  iconColor = '#FFFFFF',
  title,
  subtitle,
  trailing,
  chevron = false,
  disabled = false,
  onPress,
  accessibilityLabel,
  accessibilityState,
}: GroupedRowProps) {
  const inner = (
    <View
      style={{
        minHeight: 58,
        flexDirection: 'row',
        alignItems: 'center',
        gap: 13,
        paddingHorizontal: 16,
        paddingVertical: 11,
        opacity: disabled ? 0.48 : 1,
      }}
    >
      <View
        style={{
          width: 34,
          height: 34,
          borderRadius: RADII.badge,
          backgroundColor: iconBg,
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <Ionicons name={icon} size={19} color={iconColor} accessibilityElementsHidden importantForAccessibility="no" />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={{ color: palette.label, fontSize: 16, fontWeight: '600', letterSpacing: -0.2 }} numberOfLines={1}>
          {title}
        </Text>
        {!!subtitle && (
          <Text style={{ color: palette.secondaryLabel, fontSize: 13, marginTop: 1 }} numberOfLines={2}>
            {subtitle}
          </Text>
        )}
      </View>
      {trailing}
      {chevron && (
        <Ionicons name="chevron-forward" size={18} color={palette.tertiaryLabel} accessibilityElementsHidden importantForAccessibility="no" />
      )}
    </View>
  );

  if (!onPress) return inner;
  return (
    <TouchableOpacity
      activeOpacity={0.68}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ ...accessibilityState, disabled }}
      disabled={disabled}
      onPress={onPress}
    >
      {inner}
    </TouchableOpacity>
  );
}

export function SoundLevelBar({
  palette,
  dbfs,
  baseline,
}: {
  palette: ApplePalette;
  dbfs: number;
  baseline: number;
}) {
  const levelPct = Math.round(dbfsFraction(dbfs) * 100);
  const basePct = Math.round(dbfsFraction(baseline) * 100);
  const elevated = dbfs - baseline >= 8;
  return (
    <View style={{ gap: 6, marginTop: 4 }}>
      <View
        style={{
          height: 8,
          borderRadius: RADII.pill,
          backgroundColor: palette.fill,
          overflow: 'hidden',
          position: 'relative',
        }}
      >
        <View
          style={{
            height: '100%',
            width: `${levelPct}%`,
            borderRadius: RADII.pill,
            backgroundColor: elevated ? palette.orange : palette.green,
          }}
        />
        <View
          style={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            left: `${basePct}%`,
            width: 2,
            backgroundColor: palette.label,
            opacity: 0.5,
          }}
        />
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={{ color: palette.secondaryLabel, fontSize: 12, fontVariant: ['tabular-nums'] }}>
          Level {dbfs.toFixed(1)} dBFS
        </Text>
        <Text style={{ color: palette.secondaryLabel, fontSize: 12, fontVariant: ['tabular-nums'] }}>
          Baseline {baseline.toFixed(1)} dBFS
        </Text>
      </View>
    </View>
  );
}
