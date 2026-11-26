import React, { useEffect, useRef, useState } from 'react';
import { Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import { LiquidGlass } from './AppleUI';
import { GuardianPrivacyModal } from './GuardianPrivacyModal';
import { tapLight, tapMedium, tapSuccess } from './haptics';
import { applePalette, RADII } from './theme';
import { startVoicePromptSession, stopVoiceSession, type VoicePromptPhase } from './voice-commands';
import { ROLE_WELCOME_SPOKEN } from './wearer-gestures';

export type AppRole = 'wearer' | 'guardian';

interface RolePickerScreenProps {
  isDark: boolean;
  reduceTransparency: boolean;
  voiceGuidance: boolean;
  guardianPrivacyAccepted: boolean;
  onAcceptGuardianPrivacy: () => void;
  onToggleVoice: () => void;
  onToggleTheme: () => void;
  onSelectRole: (role: AppRole) => void;
}

const DOUBLE_TAP_WINDOW_MS = 450;

export function RolePickerScreen({
  isDark,
  reduceTransparency,
  voiceGuidance,
  guardianPrivacyAccepted,
  onAcceptGuardianPrivacy,
  onToggleVoice,
  onToggleTheme,
  onSelectRole,
}: RolePickerScreenProps) {
  const palette = applePalette(isDark);
  const [phase, setPhase] = useState<VoicePromptPhase>(() => (voiceGuidance ? 'speaking' : 'muted'));
  const [promptTick, setPromptTick] = useState(0);
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const lastTapAtRef = useRef<number>(0);
  const repeatTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (repeatTimerRef.current) {
      clearTimeout(repeatTimerRef.current);
      repeatTimerRef.current = null;
    }
    if (privacyOpen) {
      stopVoiceSession();
      return;
    }

    const cancel = startVoicePromptSession(ROLE_WELCOME_SPOKEN, {
      enabled: voiceGuidance,
      listenForChoice: true,
      onPhase: nextPhase => {
        setPhase(nextPhase);
        if (nextPhase === 'ready' && voiceGuidance) {
          if (repeatTimerRef.current) clearTimeout(repeatTimerRef.current);
          repeatTimerRef.current = setTimeout(() => {
            setPromptTick(t => t + 1);
          }, 3000);
        }
      },
      onChoice: choice => {
        if (choice === '1') {
          choose('wearer');
        } else if (choice === '2') {
          requestGuardian();
        } else if (choice === 'repeat') {
          setPromptTick(t => t + 1);
        }
      },
    });
    return () => {
      if (repeatTimerRef.current) {
        clearTimeout(repeatTimerRef.current);
        repeatTimerRef.current = null;
      }
      cancel();
    };
  }, [voiceGuidance, promptTick, privacyOpen]);

  function choose(role: AppRole) {
    if (repeatTimerRef.current) {
      clearTimeout(repeatTimerRef.current);
      repeatTimerRef.current = null;
    }
    stopVoiceSession();
    tapSuccess();
    onSelectRole(role);
  }

  function requestGuardian() {
    if (repeatTimerRef.current) {
      clearTimeout(repeatTimerRef.current);
      repeatTimerRef.current = null;
    }
    stopVoiceSession();
    if (!guardianPrivacyAccepted) {
      tapLight();
      setPrivacyOpen(true);
      return;
    }
    choose('guardian');
  }

  function handleCanvasPress() {
    const now = Date.now();
    if (now - lastTapAtRef.current <= DOUBLE_TAP_WINDOW_MS) {
      lastTapAtRef.current = 0;
      choose('wearer');
      return;
    }
    lastTapAtRef.current = now;
    tapLight();
  }

  function handleCanvasLongPress() {
    lastTapAtRef.current = 0;
    tapMedium();
    if (!voiceGuidance) {
      onToggleVoice();
    } else {
      setPromptTick(t => t + 1);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: palette.canvas }}>
      {/* Top Bar Only: Voice toggle on left, Guardian + Theme toggle on right */}
      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          paddingHorizontal: 18,
          paddingTop: 10,
          gap: 8,
        }}
      >
        <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
          <TouchableOpacity
            activeOpacity={0.7}
            accessibilityRole="button"
            accessibilityLabel={voiceGuidance ? 'Mute voice guide' : 'Turn on voice guide'}
            onPress={() => {
              tapLight();
              stopVoiceSession();
              onToggleVoice();
            }}
            style={{ width: 40, height: 40, alignItems: 'center', justifyContent: 'center' }}
          >
            <Ionicons
              name={phase === 'listening' ? 'mic' : voiceGuidance ? 'volume-high' : 'volume-mute'}
              size={18}
              color={phase === 'listening' ? palette.green : voiceGuidance ? palette.blue : palette.secondaryLabel}
              accessibilityElementsHidden
              importantForAccessibility="no"
            />
          </TouchableOpacity>
        </LiquidGlass>

        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel="Open Guardian mode"
              onPress={requestGuardian}
              style={{
                minHeight: 40,
                paddingHorizontal: 14,
                flexDirection: 'row',
                alignItems: 'center',
                gap: 6,
              }}
            >
              <Ionicons name="map" size={16} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 13.5, fontWeight: '700' }}>Guardian</Text>
            </TouchableOpacity>
          </LiquidGlass>

          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel={`Switch to ${isDark ? 'light' : 'dark'} appearance`}
              onPress={() => { tapLight(); onToggleTheme(); }}
              style={{ width: 40, height: 40, alignItems: 'center', justifyContent: 'center' }}
            >
              <Ionicons name={isDark ? 'sunny' : 'moon'} size={17} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
            </TouchableOpacity>
          </LiquidGlass>
        </View>
      </View>

      {/* Open Gesture-Only Space (Middle to Bottom — Zero Buttons) */}
      <TouchableOpacity
        activeOpacity={1}
        delayLongPress={500}
        accessibilityRole="button"
        accessibilityLabel="Wearer mode gesture area"
        accessibilityHint="Double tap anywhere on the screen for Wearer mode. Hold to repeat voice guide."
        onPress={handleCanvasPress}
        onLongPress={handleCanvasLongPress}
        style={{
          flex: 1,
          alignItems: 'center',
          justifyContent: 'center',
          paddingHorizontal: 32,
          paddingBottom: 48,
        }}
      >
        <View style={{ alignItems: 'center', gap: 14 }}>
          <View
            style={[
              palette.cardShadow,
              {
                width: 84,
                height: 84,
                borderRadius: 26,
                backgroundColor: palette.blue,
                alignItems: 'center',
                justifyContent: 'center',
              },
            ]}
          >
            <Ionicons name="navigate" size={42} color="#FFFFFF" accessibilityElementsHidden importantForAccessibility="no" />
          </View>

          <Text
            accessibilityRole="header"
            style={{
              color: palette.label,
              fontSize: 36,
              fontWeight: '700',
              letterSpacing: -0.8,
              textAlign: 'center',
            }}
          >
            PathGuide
          </Text>

          <Text
            style={{
              color: palette.label,
              fontSize: 17,
              fontWeight: '600',
              textAlign: 'center',
              marginTop: 10,
            }}
          >
            Double-tap anywhere for Wearer
          </Text>

          <Text
            style={{
              color: palette.secondaryLabel,
              fontSize: 13.5,
              textAlign: 'center',
            }}
          >
            Repeats every 3s · Guardian at top right
          </Text>
        </View>
      </TouchableOpacity>

      <GuardianPrivacyModal
        visible={privacyOpen}
        isDark={isDark}
        onAccept={() => {
          setPrivacyOpen(false);
          onAcceptGuardianPrivacy();
          choose('guardian');
        }}
        onCancel={() => {
          setPrivacyOpen(false);
        }}
      />
    </SafeAreaView>
  );
}
