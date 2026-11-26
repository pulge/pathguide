import React, { useEffect, useState } from 'react';
import { Modal, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import { GroupedRow, GroupedSection, Hairline } from './AppleUI';
import { tapLight, tapMedium, tapSuccess, tapWarning } from './haptics';
import { applePalette, RADII } from './theme';
import { pairWearer, setWearerRoutes, unpairWearer, type WearerServerStatus } from './wearer-api';
import { speakPrompt, stopSpeaking } from './wearer-gps';
import {
  isVoiceCommandSupported,
  startVoicePromptSession,
  stopVoiceSession,
  type VoicePromptPhase,
} from './voice-commands';

type Step = 'welcome' | 'code' | 'location' | 'routes' | 'done';

const STEP_INDEX: Record<Step, number> = { welcome: 1, code: 2, location: 3, routes: 4, done: 4 };

interface WearerSetupModalProps {
  visible: boolean;
  isDark: boolean;
  serverUrl: string;
  wearerToken: string;
  wearerStatus: WearerServerStatus | null;
  voiceGuidance: boolean;
  gpsActive: boolean;
  onVoiceChange: (enabled: boolean) => void;
  onPaired: (token: string, status: WearerServerStatus) => void;
  onStatusChange: (status: WearerServerStatus) => void;
  onUnpaired: () => void;
  onStartGps: () => Promise<boolean>;
  onClose: () => void;
}

export function WearerSetupModal({
  visible,
  isDark,
  serverUrl,
  wearerToken,
  wearerStatus,
  voiceGuidance,
  gpsActive,
  onVoiceChange,
  onPaired,
  onStatusChange,
  onUnpaired,
  onStartGps,
  onClose,
}: WearerSetupModalProps) {
  const [step, setStep] = useState<Step>('welcome');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [voicePhase, setVoicePhase] = useState<VoicePromptPhase>('idle');
  const [promptTick, setPromptTick] = useState(0);
  const palette = applePalette(isDark);
  const sttReady = isVoiceCommandSupported();

  useEffect(() => {
    if (!visible) {
      stopVoiceSession();
      stopSpeaking();
      return;
    }
    setError('');
    setCode('');
    setStep(wearerToken ? 'done' : 'welcome');
  }, [visible, wearerToken]);

  useEffect(() => {
    if (!visible) return;
    const prompts: Record<Step, string> = {
      welcome:
        'Welcome to PathGuide wearer setup. Say 1 for voice and text, or say 2 for text only.',
      code:
        'Pairing step. Enter the 6 digit wearer code from the PC window or Guardian Admin, then confirm to pair this phone.',
      location:
        'Live location step. Live GPS and route learning start on by default. Say 1 to turn on live location now, or say 2 to skip.',
      routes:
        'Familiar route learning is on by default for safety. You can keep it on or turn it off anytime. Say 1 to keep it on, or say 2 to turn it off.',
      done:
        'Setup complete. Wearer mode and Emergency SOS are ready.',
    };
    const wantsChoice = step === 'welcome' || step === 'location' || step === 'routes';
    return startVoicePromptSession(prompts[step], {
      enabled: voiceGuidance || step === 'welcome',
      listenForChoice: wantsChoice,
      onPhase: setVoicePhase,
      onChoice: choice => {
        if (choice === 'repeat') {
          setPromptTick(t => t + 1);
          return;
        }
        if (step === 'welcome') {
          if (choice === '1') {
            onVoiceChange(true);
            setStep(wearerToken ? 'location' : 'code');
          } else if (choice === '2') {
            onVoiceChange(false);
            stopVoiceSession();
            setStep(wearerToken ? 'location' : 'code');
          }
        } else if (step === 'location') {
          if (choice === '1') void chooseGps(true);
          else if (choice === '2') void chooseGps(false);
        } else if (step === 'routes') {
          if (choice === '1') void chooseRoutes(true);
          else if (choice === '2') void chooseRoutes(false);
        }
      },
    });
  }, [visible, step, voiceGuidance, promptTick, sttReady]);

  async function submitCode() {
    if (busy) return;
    tapMedium();
    setError('');
    if (!serverUrl) {
      setError('PC address is missing. Set your PC relay address on the Wearer screen first.');
      return;
    }
    const clean = code.replace(/\D/g, '');
    if (clean.length !== 6) {
      setError('Enter the 6-digit wearer code (numbers only).');
      return;
    }
    setBusy(true);
    try {
      const res = await pairWearer(serverUrl, clean);
      let nextStatus = res.status;
      if (nextStatus.routes_enabled && !nextStatus.routes_consent) {
        try {
          nextStatus = await setWearerRoutes(serverUrl, res.token, { consent: true });
        } catch {
          // Keep paired status even if route default request fails.
        }
      }
      onPaired(res.token, nextStatus);
      setStep('location');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not pair this phone.');
    } finally {
      setBusy(false);
    }
  }

  async function chooseGps(share: boolean) {
    if (busy) return;
    tapLight();
    setError('');
    if (share) {
      setBusy(true);
      const ok = await onStartGps();
      setBusy(false);
      if (!ok) {
        setError('Could not start GPS. Allow Location access and try again, or skip for now.');
        return;
      }
    }
    if (wearerStatus?.routes_enabled && !wearerStatus.routes_consent) {
      setStep('routes');
    } else {
      setStep('done');
    }
  }

  async function chooseRoutes(consent: boolean) {
    if (busy || !wearerToken || !serverUrl) return;
    tapMedium();
    setError('');
    setBusy(true);
    try {
      const next = await setWearerRoutes(serverUrl, wearerToken, { consent });
      onStatusChange(next);
      tapSuccess();
      setStep('done');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save route choice.');
    } finally {
      setBusy(false);
    }
  }

  async function forgetRoutes() {
    if (busy || !wearerToken || !serverUrl) return;
    tapWarning();
    setError('');
    setBusy(true);
    try {
      const next = await setWearerRoutes(serverUrl, wearerToken, { forget: true });
      onStatusChange(next);
      speakPrompt('All learned routes deleted.', voiceGuidance);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not delete routes.');
    } finally {
      setBusy(false);
    }
  }

  async function doUnpair() {
    if (busy || !wearerToken || !serverUrl) return;
    tapWarning();
    setError('');
    setBusy(true);
    try {
      await unpairWearer(serverUrl, wearerToken);
      onUnpaired();
      setStep('welcome');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not unpair wearer phone.');
    } finally {
      setBusy(false);
    }
  }

  const activeIndex = STEP_INDEX[step];

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: palette.canvas }}>
        {/* iOS Sheet Grabber + Clean Navigation Header */}
        <View style={{ alignItems: 'center', paddingTop: 10 }}>
          <View style={{ width: 38, height: 5, borderRadius: 3, backgroundColor: palette.fillStrong }} />
        </View>
        <View
          style={{
            flexDirection: 'row',
            alignItems: 'center',
            justifyContent: 'space-between',
            paddingHorizontal: 18,
            paddingTop: 10,
            paddingBottom: 14,
          }}
        >
          <Text style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.4 }}>
            Wearer Setup
          </Text>
          <TouchableOpacity
            activeOpacity={0.7}
            accessibilityRole="button"
            accessibilityLabel="Close wearer setup"
            onPress={() => { tapLight(); stopSpeaking(); onClose(); }}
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

        {/* Step Progress Indicator */}
        {step !== 'done' && (
          <View style={{ flexDirection: 'row', gap: 6, paddingHorizontal: 18, paddingBottom: 12 }}>
            {[1, 2, 3, 4].map(n => (
              <View
                key={n}
                style={{
                  flex: 1,
                  height: 4,
                  borderRadius: 2,
                  backgroundColor: n <= activeIndex ? palette.blue : palette.fillStrong,
                }}
              />
            ))}
          </View>
        )}

        {/* Voice Guide / Listening Status Banner */}
        <View style={{ paddingHorizontal: 18, paddingBottom: 6 }}>
          <View
            accessibilityLiveRegion="polite"
            style={{
              borderRadius: RADII.control,
              backgroundColor: voicePhase === 'listening' ? palette.greenSoft : (voiceGuidance || step === 'welcome') ? palette.blueSoft : palette.fill,
              paddingHorizontal: 12,
              paddingVertical: 9,
              flexDirection: 'row',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <Ionicons
              name={voicePhase === 'listening' ? 'mic' : (voiceGuidance || step === 'welcome') ? 'volume-high' : 'volume-mute'}
              size={16}
              color={voicePhase === 'listening' ? palette.green : (voiceGuidance || step === 'welcome') ? palette.blue : palette.secondaryLabel}
              accessibilityElementsHidden
              importantForAccessibility="no"
            />
            <Text
              style={{
                flex: 1,
                color: voicePhase === 'listening' ? palette.green : palette.label,
                fontSize: 13,
                fontWeight: '700',
              }}
            >
              {voicePhase === 'listening'
                ? 'Listening — Say 1 or 2'
                : voicePhase === 'speaking'
                  ? 'Voice Guide Speaking…'
                  : (voiceGuidance || step === 'welcome')
                    ? (sttReady ? 'Listening Ready — Say 1 or 2' : 'Voice Guide Active')
                    : 'Voice Guide Off'}
            </Text>
            {(voiceGuidance || step === 'welcome') && (
              <TouchableOpacity
                activeOpacity={0.75}
                onPress={() => { tapLight(); setPromptTick(t => t + 1); }}
                style={{ paddingHorizontal: 10, paddingVertical: 5, borderRadius: RADII.pill, backgroundColor: palette.card }}
              >
                <Text style={{ color: palette.blue, fontSize: 12, fontWeight: '700' }}>Repeat</Text>
              </TouchableOpacity>
            )}
          </View>
        </View>

        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 18, paddingBottom: 40 }}>
          <View style={{ width: '100%', maxWidth: 520, alignSelf: 'center', gap: 18 }}>
            {step === 'welcome' && (
              <View
                style={[
                  palette.cardShadow,
                  {
                    backgroundColor: palette.card,
                    borderRadius: RADII.card,
                    borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                    borderColor: palette.separator,
                    padding: 22,
                    gap: 14,
                  },
                ]}
              >
                <View style={{ width: 52, height: 52, borderRadius: 16, backgroundColor: palette.blueSoft, alignItems: 'center', justifyContent: 'center' }}>
                  <Ionicons name="accessibility" size={28} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
                </View>
                <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 24, fontWeight: '700', letterSpacing: -0.4 }}>
                  Welcome to PathGuide
                </Text>
                <Text style={{ color: palette.secondaryLabel, fontSize: 15, lineHeight: 22 }}>
                  Guided setup. Would you like spoken voice prompts on?
                </Text>
                <TouchableOpacity
                  activeOpacity={0.8}
                  accessibilityRole="button"
                  accessibilityLabel="Voice and Text. Choice 1."
                  onPress={() => { onVoiceChange(true); setStep(wearerToken ? 'location' : 'code'); }}
                  style={{
                    minHeight: 58,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.blue,
                    flexDirection: 'row',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 8,
                  }}
                >
                  <Ionicons name="volume-high" size={20} color={palette.onBlue} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>Voice and Text</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  accessibilityLabel="Text Only. Choice 2."
                  onPress={() => { onVoiceChange(false); stopSpeaking(); setStep(wearerToken ? 'location' : 'code'); }}
                  style={{
                    minHeight: 58,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.fill,
                    flexDirection: 'row',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 8,
                  }}
                >
                  <Ionicons name="document-text-outline" size={19} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.label, fontSize: 16, fontWeight: '600' }}>Text Only</Text>
                </TouchableOpacity>
              </View>
            )}

            {step === 'code' && (
              <View
                style={[
                  palette.cardShadow,
                  {
                    backgroundColor: palette.card,
                    borderRadius: RADII.card,
                    borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                    borderColor: palette.separator,
                    padding: 22,
                    gap: 14,
                  },
                ]}
              >
                <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.3 }}>
                  Pair This Phone
                </Text>
                <Text style={{ color: palette.secondaryLabel, fontSize: 15, lineHeight: 22 }}>
                  Enter the 6-digit Wearer setup code from the PC window or Guardian Admin (Caregivers → Wearer’s phone).
                </Text>
                <TextInput
                  accessibilityLabel="6-digit wearer code"
                  value={code}
                  onChangeText={t => setCode(t.replace(/\D/g, '').slice(0, 6))}
                  keyboardType="number-pad"
                  maxLength={6}
                  placeholder="123456"
                  placeholderTextColor={palette.tertiaryLabel}
                  style={{
                    minHeight: 60,
                    borderRadius: RADII.control,
                    backgroundColor: palette.fill,
                    color: palette.label,
                    textAlign: 'center',
                    fontSize: 28,
                    fontWeight: '700',
                    letterSpacing: 8,
                    fontVariant: ['tabular-nums'],
                  }}
                />
                <TouchableOpacity
                  activeOpacity={0.8}
                  accessibilityRole="button"
                  disabled={busy}
                  onPress={() => void submitCode()}
                  style={{
                    minHeight: 58,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.blue,
                    alignItems: 'center',
                    justifyContent: 'center',
                    opacity: busy ? 0.5 : 1,
                  }}
                >
                  <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>
                    {busy ? 'Pairing…' : 'Pair This Phone'}
                  </Text>
                </TouchableOpacity>
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  onPress={() => { tapLight(); setStep('welcome'); }}
                  style={{
                    minHeight: 48,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.fill,
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Text style={{ color: palette.label, fontSize: 15, fontWeight: '600' }}>Back</Text>
                </TouchableOpacity>
              </View>
            )}

            {step === 'location' && (
              <View
                style={[
                  palette.cardShadow,
                  {
                    backgroundColor: palette.card,
                    borderRadius: RADII.card,
                    borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                    borderColor: palette.separator,
                    padding: 22,
                    gap: 14,
                  },
                ]}
              >
                <View style={{ width: 52, height: 52, borderRadius: 16, backgroundColor: palette.greenSoft, alignItems: 'center', justifyContent: 'center' }}>
                  <Ionicons name="location" size={28} color={palette.green} accessibilityElementsHidden importantForAccessibility="no" />
                </View>
                <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.3 }}>
                  Live Location & Familiar Routes
                </Text>
                <Text style={{ color: palette.secondaryLabel, fontSize: 15, lineHeight: 22 }}>
                  Live GPS and familiar route learning are default safety features while using PathGuide. They help your caregiver see your live pin and know if you wander off your usual routes (keeping only rough 28 m squares for 30 days).
                </Text>
                <TouchableOpacity
                  activeOpacity={0.8}
                  accessibilityRole="button"
                  disabled={busy}
                  onPress={() => void chooseGps(true)}
                  style={{
                    minHeight: 58,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.blue,
                    flexDirection: 'row',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 8,
                    opacity: busy ? 0.5 : 1,
                  }}
                >
                  <Ionicons name="location" size={20} color={palette.onBlue} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>
                    {busy ? 'Starting GPS…' : 'Share Live GPS Now'}
                  </Text>
                </TouchableOpacity>
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  accessibilityLabel="Skip for Now. Choice 2."
                  disabled={busy}
                  onPress={() => void chooseGps(false)}
                  style={{
                    minHeight: 54,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.fill,
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Text style={{ color: palette.label, fontSize: 15, fontWeight: '600' }}>Skip for Now</Text>
                </TouchableOpacity>
              </View>
            )}

            {step === 'routes' && (
              <View
                style={[
                  palette.cardShadow,
                  {
                    backgroundColor: palette.card,
                    borderRadius: RADII.card,
                    borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                    borderColor: palette.separator,
                    padding: 22,
                    gap: 14,
                  },
                ]}
              >
                <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.3 }}>
                  Familiar Route Learning
                </Text>
                <Text style={{ color: palette.secondaryLabel, fontSize: 15, lineHeight: 22 }}>
                  Familiar route learning starts on by default as part of PathGuide safety so caregivers are notified if you wander off your regular walks. It stores only rough 28 m grid squares and the day (never exact trails) for 30 days, and you can delete all route data anytime.
                </Text>
                <TouchableOpacity
                  activeOpacity={0.8}
                  accessibilityRole="button"
                  disabled={busy}
                  onPress={() => void chooseRoutes(true)}
                  style={{
                    minHeight: 58,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.blue,
                    alignItems: 'center',
                    justifyContent: 'center',
                    opacity: busy ? 0.5 : 1,
                  }}
                >
                  <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>Yes, Learn Usual Routes</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  accessibilityLabel="No, Do Not Learn Routes. Choice 2."
                  disabled={busy}
                  onPress={() => void chooseRoutes(false)}
                  style={{
                    minHeight: 54,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.fill,
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Text style={{ color: palette.label, fontSize: 15, fontWeight: '600' }}>No, Do Not Learn Routes</Text>
                </TouchableOpacity>
              </View>
            )}

            {step === 'done' && (
              <>
                <View
                  style={[
                    palette.cardShadow,
                    {
                      backgroundColor: palette.card,
                      borderRadius: RADII.card,
                      borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                      borderColor: palette.separator,
                      padding: 20,
                      gap: 12,
                    },
                  ]}
                >
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
                    <View style={{ width: 46, height: 46, borderRadius: 14, backgroundColor: palette.greenSoft, alignItems: 'center', justifyContent: 'center' }}>
                      <Ionicons name="checkmark-circle" size={28} color={palette.green} accessibilityElementsHidden importantForAccessibility="no" />
                    </View>
                    <View style={{ flex: 1 }}>
                      <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 20, fontWeight: '700' }}>
                        Wearer Phone Ready
                      </Text>
                      <Text style={{ color: palette.green, fontSize: 13, fontWeight: '600', marginTop: 1 }}>
                        {wearerStatus?.name || 'Paired'} · {gpsActive ? 'GPS live' : 'GPS paused'} · Routes {wearerStatus?.routes_consent ? 'on' : 'off'}
                      </Text>
                    </View>
                  </View>
                  <Text style={{ color: palette.secondaryLabel, fontSize: 14, lineHeight: 20 }}>
                    Emergency SOS on the main screen now alerts the Guardian map directly after a 2-step confirmation.
                  </Text>
                  <TouchableOpacity
                    activeOpacity={0.8}
                    accessibilityRole="button"
                    onPress={() => { tapLight(); stopSpeaking(); onClose(); }}
                    style={{
                      minHeight: 54,
                      borderRadius: RADII.pill,
                      backgroundColor: palette.blue,
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}
                  >
                    <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>Done</Text>
                  </TouchableOpacity>
                </View>

                <GroupedSection palette={palette} title="Preferences & Privacy">
                  <GroupedRow
                    palette={palette}
                    icon="volume-high"
                    iconBg={palette.indigo}
                    title="Voice Prompts"
                    subtitle="Speak setup steps and SOS confirmation"
                    onPress={() => onVoiceChange(!voiceGuidance)}
                    trailing={
                      <View
                        style={{
                          paddingHorizontal: 12,
                          paddingVertical: 5,
                          borderRadius: RADII.pill,
                          backgroundColor: voiceGuidance ? palette.greenSoft : palette.fill,
                        }}
                      >
                        <Text style={{ color: voiceGuidance ? palette.green : palette.secondaryLabel, fontSize: 13, fontWeight: '700' }}>
                          {voiceGuidance ? 'On' : 'Off'}
                        </Text>
                      </View>
                    }
                  />
                  <Hairline palette={palette} />
                  <GroupedRow
                    palette={palette}
                    icon="refresh"
                    iconBg={palette.blue}
                    title="Repeat Guided Setup"
                    subtitle="Walk through voice, GPS and route steps"
                    chevron
                    onPress={() => { tapLight(); setStep('welcome'); }}
                  />
                  {wearerStatus?.routes_enabled && (
                    <>
                      <Hairline palette={palette} />
                      <GroupedRow
                        palette={palette}
                        icon={wearerStatus.routes_consent ? 'trash' : 'trail-sign'}
                        iconBg={wearerStatus.routes_consent ? palette.orange : palette.green}
                        title={wearerStatus.routes_consent ? 'Forget All Learned Routes' : 'Allow Learning Usual Routes'}
                        subtitle={wearerStatus.routes_consent ? 'Deletes all 28 m route cells immediately' : 'Opt in to 30-day familiar route learning'}
                        disabled={busy}
                        onPress={() => void (wearerStatus.routes_consent ? forgetRoutes() : chooseRoutes(true))}
                      />
                    </>
                  )}
                </GroupedSection>

                <GroupedSection palette={palette}>
                  <TouchableOpacity
                    activeOpacity={0.7}
                    accessibilityRole="button"
                    disabled={busy}
                    onPress={() => void doUnpair()}
                    style={{
                      minHeight: 54,
                      alignItems: 'center',
                      justifyContent: 'center',
                      opacity: busy ? 0.5 : 1,
                    }}
                  >
                    <Text style={{ color: palette.red, fontSize: 16, fontWeight: '600' }}>Unpair Wearer Phone</Text>
                  </TouchableOpacity>
                </GroupedSection>
              </>
            )}

            {!!error && (
              <View style={{ borderRadius: RADII.control, backgroundColor: palette.redSoft, padding: 14 }}>
                <Text accessibilityRole="alert" style={{ color: palette.red, fontSize: 14, fontWeight: '600' }}>{error}</Text>
              </View>
            )}
          </View>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}
