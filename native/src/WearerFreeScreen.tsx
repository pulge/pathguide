import React, { useEffect, useMemo, useRef, useState } from 'react';
import { PanResponder, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import { LiquidGlass, SoundLevelBar } from './AppleUI';
import { tapLight, tapMedium, tapSuccess, tapWarning } from './haptics';
import { type ListeningStatus } from './relay';
import { speakLoudly, stopSpeech } from './speech';
import { applePalette, RADII } from './theme';
import { readPhoneBattery } from './wearer-gps';
import {
  classifyStroke,
  classifyTapCount,
  SOS_TAP_THRESHOLD,
  type TouchPoint,
  WEARER_GUIDE_STEPS,
  WEARER_WELCOME_SPOKEN,
} from './wearer-gestures';

interface WearerFreeScreenProps {
  isDark: boolean;
  reduceTransparency: boolean;
  status: ListeningStatus;
  error: string;
  gpsActive: boolean;
  paired: boolean;
  voiceGuidance: boolean;
  onToggleTheme: () => void;
  onSwitchRole: () => void;
  onSwitchToUiMode: () => void;
  onToggleListening: () => Promise<void>;
  onPauseMicForSpeech: () => Promise<boolean>;
  onResumeMicAfterSpeech: () => Promise<void>;
  onToggleGps: () => Promise<void>;
  onTriggerSos: () => Promise<void>;
}

const TAP_SETTLE_MS = 430;
const LONG_PRESS_MS = 600;
const SOS_COOLDOWN_MS = 3500;
const AUTO_REPEAT_MS = 3000;

export function WearerFreeScreen({
  isDark,
  reduceTransparency,
  status,
  error,
  gpsActive,
  paired,
  voiceGuidance,
  onToggleTheme,
  onSwitchRole,
  onSwitchToUiMode,
  onToggleListening,
  onPauseMicForSpeech,
  onResumeMicAfterSpeech,
  onToggleGps,
  onTriggerSos,
}: WearerFreeScreenProps) {
  const palette = applePalette(isDark);
  // -1 = initial welcome orientation; 0..4 = Instruction 1..5
  const [guideIndex, setGuideIndex] = useState(-1);
  const [guideMuted, setGuideMuted] = useState(false);
  const [speakingGuide, setSpeakingGuide] = useState(false);
  const [caption, setCaption] = useState('Swipe → for the 5 gesture instructions · Draw O to mute');

  const pointsRef = useRef<TouchPoint[]>([]);
  const tapCountRef = useRef(0);
  const tapTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const holdTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const repeatTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const holdFiredRef = useRef(false);
  const lastSosAtRef = useRef(0);
  const guideIndexRef = useRef(-1);
  const guideMutedRef = useRef(false);
  const resumeMicAfterGuideRef = useRef(false);
  const speakSessionRef = useRef(0);

  // Keep latest props in a ref so the PanResponder never holds stale closures.
  const latestRef = useRef({
    status,
    gpsActive,
    paired,
    voiceGuidance,
    onToggleListening,
    onPauseMicForSpeech,
    onResumeMicAfterSpeech,
    onToggleGps,
    onTriggerSos,
  });
  latestRef.current = {
    status,
    gpsActive,
    paired,
    voiceGuidance,
    onToggleListening,
    onPauseMicForSpeech,
    onResumeMicAfterSpeech,
    onToggleGps,
    onTriggerSos,
  };

  function clearRepeatTimer() {
    if (repeatTimerRef.current) {
      clearTimeout(repeatTimerRef.current);
      repeatTimerRef.current = null;
    }
  }

  function clearTapSequence() {
    tapCountRef.current = 0;
    if (tapTimerRef.current) {
      clearTimeout(tapTimerRef.current);
      tapTimerRef.current = null;
    }
  }

  function clearHoldTimer() {
    if (holdTimerRef.current) {
      clearTimeout(holdTimerRef.current);
      holdTimerRef.current = null;
    }
  }

  /**
   * Speaks cleanly at full iOS loudspeaker volume by pausing an active mic first,
   * then either auto-repeating (for instructions) or resuming the mic (for one-shot status).
   */
  function speakWithYield(
    text: string,
    opts: { displayCaption?: string; repeatGuide?: boolean; unmute?: boolean } = {},
  ) {
    clearRepeatTimer();
    const sessionId = ++speakSessionRef.current;
    if (opts.unmute) {
      guideMutedRef.current = false;
      setGuideMuted(false);
    }
    if (opts.displayCaption) setCaption(opts.displayCaption);
    if (!latestRef.current.voiceGuidance || guideMutedRef.current) {
      setSpeakingGuide(false);
      return;
    }

    void (async () => {
      const wasRunning = await latestRef.current.onPauseMicForSpeech();
      if (wasRunning) {
        resumeMicAfterGuideRef.current = true;
      }
      if (sessionId !== speakSessionRef.current) return;

      setSpeakingGuide(true);
      speakLoudly(text, {
        rate: 0.94,
        onDone: () => {
          if (sessionId !== speakSessionRef.current) return;
          setSpeakingGuide(false);
          if (opts.repeatGuide && !guideMutedRef.current && !latestRef.current.status.running) {
            clearRepeatTimer();
            repeatTimerRef.current = setTimeout(() => {
              if (sessionId !== speakSessionRef.current || guideMutedRef.current) return;
              if (guideIndexRef.current < 0) {
                speakWelcome(false);
              } else {
                speakGuideAt(guideIndexRef.current, false);
              }
            }, AUTO_REPEAT_MS);
          } else if (!opts.repeatGuide && resumeMicAfterGuideRef.current) {
            resumeMicAfterGuideRef.current = false;
            void latestRef.current.onResumeMicAfterSpeech();
          }
        },
        onStopped: () => {
          if (sessionId === speakSessionRef.current) setSpeakingGuide(false);
        },
        onError: () => {
          if (sessionId === speakSessionRef.current) setSpeakingGuide(false);
        },
      });
    })();
  }

  function speakWelcome(unmute = true) {
    guideIndexRef.current = -1;
    setGuideIndex(-1);
    speakWithYield(WEARER_WELCOME_SPOKEN, {
      displayCaption: 'Swipe → for the 5 gesture instructions · Draw O to mute',
      repeatGuide: true,
      unmute,
    });
  }

  function speakGuideAt(index: number, unmute = true) {
    const safeIdx = ((index % WEARER_GUIDE_STEPS.length) + WEARER_GUIDE_STEPS.length) % WEARER_GUIDE_STEPS.length;
    guideIndexRef.current = safeIdx;
    setGuideIndex(safeIdx);
    const step = WEARER_GUIDE_STEPS[safeIdx];
    speakWithYield(step.spoken, { displayCaption: step.label, repeatGuide: true, unmute });
  }

  function silenceGuide() {
    speakSessionRef.current += 1;
    clearRepeatTimer();
    guideMutedRef.current = true;
    setGuideMuted(true);
    setSpeakingGuide(false);
    stopSpeech();
    setCaption('Voice muted · Hold for status or Swipe ↓ for guide');
    if (resumeMicAfterGuideRef.current) {
      resumeMicAfterGuideRef.current = false;
      void latestRef.current.onResumeMicAfterSpeech();
    }
  }

  function speakQuickStatus() {
    const cur = latestRef.current;
    const listenPart = cur.status.running || resumeMicAfterGuideRef.current
      ? 'Microphone is on for loud sound and crowd alerts.'
      : 'Microphone is off. Triple tap to turn on the microphone.';
    const bandPart = cur.status.band ? 'Band connected.' : 'Band not connected.';
    const gpsPart = cur.gpsActive ? 'Location sharing on.' : cur.paired ? 'Location sharing off.' : 'Phone not paired.';
    speakWithYield([listenPart, bandPart, gpsPart].join(' '), {
      displayCaption: `${cur.status.running ? 'Mic on' : 'Mic off'} · ${cur.gpsActive ? 'GPS on' : 'GPS off'}`,
      repeatGuide: false,
      unmute: true,
    });
  }

  function speakFullStatusAndBattery() {
    const cur = latestRef.current;
    void readPhoneBattery().then(info => {
      const listenPart = cur.status.running || resumeMicAfterGuideRef.current
        ? 'Microphone is on for loud sound and crowd alerts.'
        : 'Microphone is off. Triple tap to turn it on.';
      const bandPart = cur.status.band ? 'Band connected.' : 'Band offline.';
      const gpsPart = cur.gpsActive ? 'Live location is on.' : 'Live location is off.';
      const battPart = info
        ? `Phone battery ${info.battery} percent${info.charging ? ', charging' : ''}.`
        : '';
      const eventPart = cur.status.lastEvent ? `Last alert: ${cur.status.lastEvent}.` : 'No recent noise alerts.';
      speakWithYield([listenPart, bandPart, gpsPart, battPart, eventPart].filter(Boolean).join(' '), {
        displayCaption: info ? `Phone ${info.battery}% · ${cur.status.band ? 'Band on' : 'Band off'}` : 'Status spoken',
        repeatGuide: false,
        unmute: true,
      });
    });
  }

  function triggerEmergencySos() {
    const now = Date.now();
    if (now - lastSosAtRef.current < SOS_COOLDOWN_MS) return;
    lastSosAtRef.current = now;
    clearRepeatTimer();
    tapWarning();
    if (!latestRef.current.paired) {
      speakWithYield(
        'Phone is not paired yet. Switch to UI mode at the top right to pair with your caregiver.',
        { displayCaption: 'Not paired — open UI Mode to pair', repeatGuide: false, unmute: true },
      );
      return;
    }
    setCaption('Sending Emergency SOS…');
    void latestRef.current.onTriggerSos();
  }

  // On entering Wearer Free Screen: mic is strictly OFF; speak a calm welcome orientation first
  // (instead of jumping straight into Instruction 1), repeating every 3s until acted on or muted.
  useEffect(() => {
    guideMutedRef.current = false;
    setGuideMuted(false);
    resumeMicAfterGuideRef.current = false;
    const timer = setTimeout(() => {
      speakWelcome(true);
    }, 320);
    return () => {
      clearTimeout(timer);
      speakSessionRef.current += 1;
      clearRepeatTimer();
      clearTapSequence();
      clearHoldTimer();
      stopSpeech();
    };
  }, []);

  const panResponder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: () => true,
        onPanResponderGrant: evt => {
          const { pageX, pageY } = evt.nativeEvent;
          pointsRef.current = [{ x: pageX, y: pageY }];
          holdFiredRef.current = false;
          clearHoldTimer();
          holdTimerRef.current = setTimeout(() => {
            holdFiredRef.current = true;
            clearTapSequence();
            tapMedium();
            speakFullStatusAndBattery();
          }, LONG_PRESS_MS);
        },
        onPanResponderMove: evt => {
          const { pageX, pageY } = evt.nativeEvent;
          const pts = pointsRef.current;
          const prev = pts[pts.length - 1];
          if (!prev || Math.hypot(pageX - prev.x, pageY - prev.y) >= 4) {
            pts.push({ x: pageX, y: pageY });
          }
          const start = pts[0];
          if (start && Math.hypot(pageX - start.x, pageY - start.y) > 18) {
            clearHoldTimer();
          }
        },
        onPanResponderRelease: () => {
          clearHoldTimer();
          if (holdFiredRef.current) {
            holdFiredRef.current = false;
            return;
          }
          const gesture = classifyStroke(pointsRef.current);
          pointsRef.current = [];
          if (!gesture) return;

          if (gesture === 'tap') {
            tapCountRef.current += 1;
            const count = tapCountRef.current;

            if (count >= SOS_TAP_THRESHOLD) {
              clearTapSequence();
              triggerEmergencySos();
              return;
            }
            if (count >= 5) {
              tapMedium();
              setCaption(`${count} / ${SOS_TAP_THRESHOLD} taps for SOS`);
            } else {
              tapLight();
            }

            if (tapTimerRef.current) clearTimeout(tapTimerRef.current);
            tapTimerRef.current = setTimeout(() => {
              const finalCount = tapCountRef.current;
              tapCountRef.current = 0;
              tapTimerRef.current = null;
              const action = classifyTapCount(finalCount);
              if (action === 'status') {
                speakQuickStatus();
              } else if (action === 'repeat_guide') {
                tapLight();
                if (guideIndexRef.current < 0) {
                  speakWelcome(true);
                } else {
                  speakGuideAt(guideIndexRef.current, true);
                }
              } else if (action === 'toggle_listening') {
                // Stop repeating instructions when the wearer explicitly toggles listening.
                speakSessionRef.current += 1;
                clearRepeatTimer();
                resumeMicAfterGuideRef.current = false;
                setSpeakingGuide(false);
                stopSpeech();
                tapSuccess();
                const turningOn = !latestRef.current.status.running;
                setCaption(turningOn ? 'Microphone active for noise alerts' : 'Microphone paused · Triple-tap to start');
                void latestRef.current.onToggleListening();
              } else if (action === 'sos_hint') {
                tapWarning();
                speakWithYield('Tap 7 or more times quickly to send Emergency S O S.', {
                  displayCaption: 'Tap 7+ times quickly for SOS',
                  repeatGuide: false,
                  unmute: true,
                });
              }
            }, TAP_SETTLE_MS);
            return;
          }

          clearTapSequence();

          if (gesture === 'swipe_down') {
            tapMedium();
            speakGuideAt(0, true);
          } else if (gesture === 'swipe_right') {
            tapLight();
            speakGuideAt(guideIndexRef.current < 0 ? 0 : guideIndexRef.current + 1, true);
          } else if (gesture === 'swipe_left') {
            tapLight();
            speakGuideAt(guideIndexRef.current < 0 ? WEARER_GUIDE_STEPS.length - 1 : guideIndexRef.current - 1, true);
          } else if (gesture === 'swipe_up') {
            tapMedium();
            speakFullStatusAndBattery();
          } else if (gesture === 'shape_L') {
            tapSuccess();
            if (!latestRef.current.paired) {
              speakWithYield('Phone is not paired yet. Switch to UI mode at the top right to pair.', {
                displayCaption: 'Not paired — open UI Mode',
                repeatGuide: false,
                unmute: true,
              });
            } else {
              setCaption(latestRef.current.gpsActive ? 'L shape · stopping location' : 'L shape · sharing location');
              void latestRef.current.onToggleGps();
            }
          } else if (gesture === 'shape_O') {
            tapLight();
            silenceGuide();
          }
        },
        onPanResponderTerminate: () => {
          clearHoldTimer();
          pointsRef.current = [];
        },
      }),
    [],
  );

  const linkHealthy = status.running && status.relay && status.band && status.audio;
  const activeStepLabel = guideIndex < 0 ? 'Welcome Guide' : WEARER_GUIDE_STEPS[guideIndex].label;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: palette.canvas }}>
      {/* Top Bar Only: Role on left, UI Mode + Theme on right */}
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
            accessibilityLabel="Switch role"
            onPress={() => { tapLight(); clearRepeatTimer(); stopSpeech(); onSwitchRole(); }}
            style={{ minHeight: 40, paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', gap: 5 }}
          >
            <Ionicons name="swap-horizontal" size={16} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
            <Text style={{ color: palette.label, fontSize: 13, fontWeight: '600' }}>Role</Text>
          </TouchableOpacity>
        </LiquidGlass>

        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel="Switch to UI Mode"
              onPress={() => { tapLight(); clearRepeatTimer(); stopSpeech(); onSwitchToUiMode(); }}
              style={{ minHeight: 40, paddingHorizontal: 13, flexDirection: 'row', alignItems: 'center', gap: 6 }}
            >
              <Ionicons name="grid-outline" size={15} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 13, fontWeight: '700' }}>UI Mode</Text>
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

      {/* Open Middle-to-Bottom Gesture Canvas (Zero Buttons) */}
      <View
        {...panResponder.panHandlers}
        accessible
        accessibilityLabel="Wearer free screen gesture space"
        accessibilityHint="Tap once for status, double tap to repeat guide, triple tap to start or pause microphone for noise alerts, draw an L shape down then right for location, hold for full battery status, 7 taps for SOS, swipe down for instructions, swipe left or right between guides, draw a circle to mute."
        style={{
          flex: 1,
          justifyContent: 'space-between',
          paddingHorizontal: 26,
          paddingTop: 20,
          paddingBottom: 18,
        }}
      >
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
          <View style={{ alignItems: 'center', gap: 14 }}>
            <View
              style={[
                palette.cardShadow,
                {
                  width: 86,
                  height: 86,
                  borderRadius: 27,
                  backgroundColor: status.running
                    ? (linkHealthy ? palette.green : palette.blue)
                    : speakingGuide
                      ? palette.indigo
                      : palette.fillStrong,
                  alignItems: 'center',
                  justifyContent: 'center',
                },
              ]}
            >
              <Ionicons
                name={status.running ? 'mic' : speakingGuide ? 'volume-high' : 'mic-off'}
                size={42}
                color="#FFFFFF"
                accessibilityElementsHidden
                importantForAccessibility="no"
              />
            </View>

            <Text
              accessibilityRole="header"
              style={{
                color: palette.label,
                fontSize: 34,
                fontWeight: '700',
                letterSpacing: -0.7,
                textAlign: 'center',
              }}
            >
              {status.running ? 'Listening' : speakingGuide ? 'Voice Guide' : 'Wearer'}
            </Text>

            <Text
              style={{
                color: status.running
                  ? (linkHealthy ? palette.green : palette.blue)
                  : speakingGuide
                    ? palette.indigo
                    : palette.secondaryLabel,
                fontSize: 15,
                fontWeight: '600',
                textAlign: 'center',
              }}
            >
              {status.running
                ? (linkHealthy ? 'Band & Relay Live' : 'Mic Active')
                : speakingGuide
                  ? 'Speaking Guide · Mic Off'
                  : 'Mic Off · Triple-tap to Start'}
              {gpsActive ? ' · GPS On' : ''}
            </Text>

            <Text
              accessibilityLiveRegion="polite"
              style={{
                color: palette.secondaryLabel,
                fontSize: 14,
                lineHeight: 20,
                textAlign: 'center',
                marginTop: 14,
                maxWidth: 300,
              }}
            >
              {caption}
            </Text>

            <Text
              style={{
                color: palette.tertiaryLabel,
                fontSize: 12,
                textAlign: 'center',
                marginTop: 2,
              }}
            >
              {activeStepLabel} · Swipe ← / → · {guideMuted ? 'Muted' : 'Repeats every 3s · Draw O to mute'}
            </Text>
          </View>
        </View>

        {/* Bottom Live Mic Telemetry Indicator (non-interactive — never blocks gestures) */}
        <View
          pointerEvents="none"
          style={{
            borderRadius: RADII.card,
            backgroundColor: palette.card,
            paddingHorizontal: 16,
            paddingVertical: 13,
            gap: 9,
          }}
        >
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, flex: 1 }}>
              <View
                style={{
                  width: 9,
                  height: 9,
                  borderRadius: 5,
                  backgroundColor: error
                    ? palette.red
                    : status.running
                      ? (status.calibrated ? palette.green : palette.blue)
                      : speakingGuide
                        ? palette.indigo
                        : palette.tertiaryLabel,
                }}
              />
              <Text
                numberOfLines={1}
                style={{
                  flex: 1,
                  color: error ? palette.red : palette.label,
                  fontSize: 13,
                  fontWeight: '700',
                }}
              >
                {error
                  ? error
                  : status.running
                    ? (status.calibrated ? 'Microphone Listening Live' : 'Calibrating Quiet Level…')
                    : speakingGuide
                      ? 'Microphone Off While Voice Speaks'
                      : 'Microphone Off · Triple-tap to Start'}
              </Text>
            </View>
            {status.running && (
              <Text
                style={{
                  color: palette.secondaryLabel,
                  fontSize: 12,
                  fontWeight: '600',
                  fontVariant: ['tabular-nums'],
                }}
              >
                {status.dbfs.toFixed(0)} dBFS
              </Text>
            )}
          </View>

          {status.running ? (
            <SoundLevelBar palette={palette} dbfs={status.dbfs} baseline={status.baseline} />
          ) : (
            <Text style={{ color: palette.secondaryLabel, fontSize: 12 }}>
              {gpsActive
                ? 'Live location is ON · Triple-tap anywhere to turn mic on for noise alerts.'
                : 'Triple-tap anywhere to turn mic on for loud sound & crowd alerts.'}
            </Text>
          )}
        </View>
      </View>
    </SafeAreaView>
  );
}
