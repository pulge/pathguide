import React from 'react';
import { Modal, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import { tapLight, tapSuccess } from './haptics';
import { applePalette, RADII } from './theme';

interface GuardianPrivacyModalProps {
  visible: boolean;
  isDark: boolean;
  onAccept: () => void;
  onCancel: () => void;
}

interface PolicyPoint {
  icon: 'location' | 'trail-sign' | 'mic-outline' | 'shield-checkmark';
  colorKey: 'blue' | 'green' | 'indigo' | 'orange';
  title: string;
  body: string;
}

const POINTS: readonly PolicyPoint[] = [
  {
    icon: 'location',
    colorKey: 'green',
    title: 'Live Location & Familiar Route Learning',
    body: 'For safety, live phone GPS and familiar route learning start on automatically whenever Wearer mode is used. Please inform the wearer that both features are active so they know caregivers can see their live pin and be alerted if they wander off usual paths. Route learning stores only rough 28-meter grid squares and the day (never exact trails) for 30 days, and all learned routes can be cleared anytime.',
  },
  {
    icon: 'mic-outline',
    colorKey: 'blue',
    title: 'On-Device Sound Level Monitoring',
    body: 'When the wearer turns on the microphone, PathGuide measures sound loudness locally on the phone to trigger bodyband vibration and voice alerts. No voice or room audio is ever recorded, saved, or uploaded.',
  },
  {
    icon: 'trail-sign',
    colorKey: 'indigo',
    title: 'Local-First Storage & Caregiver Access',
    body: 'Pairings, alert history, and location updates stay on your local PathGuide PC server over Wi-Fi unless you explicitly enable optional Telegram notifications.',
  },
  {
    icon: 'shield-checkmark',
    colorKey: 'orange',
    title: 'Safety Terms & Research Prototype Notice',
    body: 'PathGuide is an assistive safety research prototype. Network links, GPS accuracy, and battery levels can vary; PathGuide does not replace a white cane, guide dog, or caregiver supervision.',
  },
];

export function GuardianPrivacyModal({
  visible,
  isDark,
  onAccept,
  onCancel,
}: GuardianPrivacyModalProps) {
  const palette = applePalette(isDark);

  const toneFor = (key: PolicyPoint['colorKey']) => {
    switch (key) {
      case 'green':
        return { fg: palette.green, bg: palette.greenSoft };
      case 'indigo':
        return { fg: palette.indigo, bg: palette.blueSoft };
      case 'orange':
        return { fg: palette.orange, bg: palette.orangeSoft };
      default:
        return { fg: palette.blue, bg: palette.blueSoft };
    }
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onCancel}>
      <SafeAreaView style={{ flex: 1, backgroundColor: palette.canvas }}>
        <View style={{ alignItems: 'center', paddingTop: 10 }}>
          <View style={{ width: 38, height: 5, borderRadius: 3, backgroundColor: palette.fillStrong }} />
        </View>

        <View
          style={{
            flexDirection: 'row',
            alignItems: 'center',
            justifyContent: 'space-between',
            paddingHorizontal: 20,
            paddingTop: 12,
            paddingBottom: 10,
          }}
        >
          <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.4 }}>
            Privacy & Terms
          </Text>
          <TouchableOpacity
            activeOpacity={0.7}
            accessibilityRole="button"
            accessibilityLabel="Close privacy notice"
            onPress={() => { tapLight(); onCancel(); }}
            style={{
              width: 34,
              height: 34,
              borderRadius: 17,
              backgroundColor: palette.fill,
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Ionicons name="close" size={19} color={palette.secondaryLabel} accessibilityElementsHidden importantForAccessibility="no" />
          </TouchableOpacity>
        </View>

        <ScrollView contentContainerStyle={{ paddingHorizontal: 20, paddingBottom: 24, gap: 14 }}>
          <Text style={{ color: palette.secondaryLabel, fontSize: 14.5, lineHeight: 21 }}>
            Before opening Guardian mode for the first time, please review how PathGuide handles location, familiar routes, sound alerts, and safety responsibilities.
          </Text>

          {POINTS.map(point => {
            const tone = toneFor(point.colorKey);
            return (
              <View
                key={point.title}
                style={[
                  palette.cardShadow,
                  {
                    backgroundColor: palette.card,
                    borderRadius: RADII.card,
                    borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                    borderColor: palette.separator,
                    padding: 16,
                    flexDirection: 'row',
                    alignItems: 'flex-start',
                    gap: 12,
                  },
                ]}
              >
                <View
                  style={{
                    width: 38,
                    height: 38,
                    borderRadius: 12,
                    backgroundColor: tone.bg,
                    alignItems: 'center',
                    justifyContent: 'center',
                    marginTop: 1,
                  }}
                >
                  <Ionicons name={point.icon} size={20} color={tone.fg} accessibilityElementsHidden importantForAccessibility="no" />
                </View>
                <View style={{ flex: 1, gap: 4 }}>
                  <Text style={{ color: palette.label, fontSize: 15, fontWeight: '700' }}>
                    {point.title}
                  </Text>
                  <Text style={{ color: palette.secondaryLabel, fontSize: 13.5, lineHeight: 19.5 }}>
                    {point.body}
                  </Text>
                </View>
              </View>
            );
          })}
        </ScrollView>

        <View
          style={{
            paddingHorizontal: 20,
            paddingTop: 12,
            paddingBottom: 18,
            borderTopWidth: StyleSheet.hairlineWidth,
            borderTopColor: palette.separator,
            backgroundColor: palette.canvas,
            gap: 10,
          }}
        >
          <TouchableOpacity
            activeOpacity={0.8}
            accessibilityRole="button"
            accessibilityLabel="Accept Privacy and Terms and open Guardian mode"
            onPress={() => { tapSuccess(); onAccept(); }}
            style={{
              minHeight: 54,
              borderRadius: RADII.pill,
              backgroundColor: palette.blue,
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>
              Accept & Continue to Guardian
            </Text>
          </TouchableOpacity>
          <TouchableOpacity
            activeOpacity={0.75}
            accessibilityRole="button"
            accessibilityLabel="Cancel and stay on Role Picker"
            onPress={() => { tapLight(); onCancel(); }}
            style={{
              minHeight: 46,
              borderRadius: RADII.pill,
              backgroundColor: palette.fill,
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Text style={{ color: palette.label, fontSize: 15, fontWeight: '600' }}>
              Not Now
            </Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    </Modal>
  );
}
