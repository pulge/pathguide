import './global.css';
import React, { useEffect, useRef, useState } from 'react';
import { AppState, Linking, PermissionsAndroid, Platform, ScrollView, StatusBar, StyleSheet, Text, TextInput, TouchableOpacity, useColorScheme, View } from 'react-native';
import { SafeAreaProvider, SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import AsyncStorage from '@react-native-async-storage/async-storage';
import Ionicons from '@expo/vector-icons/Ionicons';
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake';
import { GroupedRow, GroupedSection, Hairline, LiquidGlass, SoundLevelBar, useReduceTransparency } from './src/AppleUI';
import { detectedServerAddresses } from './src/auto-host';
import { GuardianScreen } from './src/GuardianScreen';
import { tapLight, tapMedium, tapSuccess, tapWarning } from './src/haptics';
import { engineMode, listener, stopped } from './src/listener';
import { deriveGuardianAddress, linkLabel, relayAddress } from './src/relay';
import { type AppRole, RolePickerScreen } from './src/RolePickerScreen';
import { applePalette, RADII } from './src/theme';
import { fetchWearerStatus, sendWearerBattery, sendWearerLocation, sendWearerSos, setWearerRoutes, stopWearerLocation, type WearerServerStatus } from './src/wearer-api';
import { readPhoneBattery, speakPrompt, startWearerGps } from './src/wearer-gps';
import { startVoicePromptSession } from './src/voice-commands';
import { WearerFreeScreen } from './src/WearerFreeScreen';
import { WearerSetupModal } from './src/WearerSetupModal';

type ThemePref = 'system' | 'light' | 'dark';

const ROLE_KEY = 'pathguide.role';
const WEARER_TOKEN_KEY = 'pathguide.wearerToken';
const WEARER_VOICE_KEY = 'pathguide.wearerVoice';
const WEARER_FREE_SCREEN_KEY = 'pathguide.wearerFreeScreen';
const GUARDIAN_PRIVACY_KEY = 'pathguide.guardianPrivacyAccepted';

function PathGuideShell() {
  const systemScheme = useColorScheme();
  const insets = useSafeAreaInsets();
  const reduceTransparency = useReduceTransparency();
  const [detected] = useState(() => detectedServerAddresses());

  const [role, setRole] = useState<AppRole | null>(null);
  const [themePref, setThemePref] = useState<ThemePref>('system');
  const [address, setAddress] = useState(() => detected.relayUrl ?? '');
  const [editingRelay, setEditingRelay] = useState(() => !detected.relayUrl);
  const [showInfo, setShowInfo] = useState(false);
  const [status, setStatus] = useState(stopped);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);

  // Wearer state (guided setup, confirmed in-app SOS, live phone GPS, free-screen default)
  const [wearerToken, setWearerToken] = useState('');
  const [wearerStatus, setWearerStatus] = useState<WearerServerStatus | null>(null);
  const [voiceGuidance, setVoiceGuidance] = useState(true);
  const [wearerFreeScreen, setWearerFreeScreen] = useState(true);
  const [guardianPrivacyAccepted, setGuardianPrivacyAccepted] = useState(false);
  const [setupOpen, setSetupOpen] = useState(false);
  const [confirmSos, setConfirmSos] = useState(false);
  const [sosSentNote, setSosSentNote] = useState('');
  const [gpsActive, setGpsActive] = useState(false);
  const [gpsBusy, setGpsBusy] = useState(false);
  const gpsStopRef = useRef<(() => void) | null>(null);
  const userStoppedListeningRef = useRef(false);
  const autoListenAttemptedRef = useRef(false);
  const userStoppedGpsRef = useRef(false);
  const autoGpsAttemptedRef = useRef(false);
  const autoRoutesAttemptedRef = useRef(false);

  const supported = listener !== null && Platform.OS !== 'web';
  const isDark = themePref === 'dark' || (themePref === 'system' && systemScheme === 'dark');
  const palette = applePalette(isDark);

  const serverUrl = (() => {
    if (detected.guardianUrl && address.trim() === detected.relayUrl) return detected.guardianUrl;
    if (!address.trim()) return detected.guardianUrl ?? '';
    try {
      return deriveGuardianAddress(address);
    } catch {
      return detected.guardianUrl ?? '';
    }
  })();

  useEffect(() => {
    let mounted = true;
    void Promise.all([
      AsyncStorage.getItem(ROLE_KEY),
      AsyncStorage.getItem('pathguide.relay'),
      AsyncStorage.getItem('pathguide.theme'),
      AsyncStorage.getItem(WEARER_TOKEN_KEY),
      AsyncStorage.getItem(WEARER_VOICE_KEY),
      AsyncStorage.getItem(WEARER_FREE_SCREEN_KEY),
      AsyncStorage.getItem(GUARDIAN_PRIVACY_KEY),
    ]).then(([savedRole, savedAddr, savedTheme, savedToken, savedVoice, savedFree, savedGuardianPrivacy]) => {
      if (!mounted) return;
      if (savedRole === 'wearer' || savedRole === 'guardian') setRole(savedRole);
      if (!detected.relayUrl && savedAddr) {
        setAddress(savedAddr);
        setEditingRelay(false);
      }
      if (savedTheme === 'light' || savedTheme === 'dark' || savedTheme === 'system') setThemePref(savedTheme);
      if (savedToken) setWearerToken(savedToken);
      if (savedVoice === 'false') setVoiceGuidance(false);
      else if (savedVoice === 'true') setVoiceGuidance(true);
      if (savedFree === 'false') setWearerFreeScreen(false);
      else if (savedFree === 'true') setWearerFreeScreen(true);
      if (savedGuardianPrivacy === 'true') setGuardianPrivacyAccepted(true);
    }).catch(() => { if (mounted && !detected.relayUrl) setError('Saved address unavailable. Enter PC IP below.'); })
      .finally(() => { if (mounted) setReady(true); });

    const refresh = () => {
      if (!mounted || !listener || AppState.currentState !== 'active') return;
      try {
        const next = listener.status();
        setStatus(next);
        if (next.running && next.relayUrl) setAddress(next.relayUrl);
      } catch { setError('Cannot read microphone status. Restart listening.'); }
    };
    refresh();
    const interval = setInterval(refresh, engineMode === 'expo-audio' ? 250 : 1000);
    const subscription = AppState.addEventListener('change', refresh);
    return () => {
      mounted = false;
      clearInterval(interval);
      subscription.remove();
      gpsStopRef.current?.();
      gpsStopRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!wearerToken || !serverUrl) return;
    let mounted = true;
    const syncBattery = () => {
      void readPhoneBattery().then(info => {
        if (!mounted || !info) return;
        void sendWearerBattery(serverUrl, wearerToken, info.battery, info.charging)
          .then(st => { if (mounted) setWearerStatus(st); })
          .catch(() => {});
      });
    };
    void fetchWearerStatus(serverUrl, wearerToken).then(st => {
      if (mounted) setWearerStatus(st);
    }).catch(() => {});
    syncBattery();
    const batteryTimer = setInterval(syncBattery, 60_000);
    return () => {
      mounted = false;
      clearInterval(batteryTimer);
    };
  }, [wearerToken, serverUrl]);

  function selectRole(next: AppRole) {
    setRole(next);
    void AsyncStorage.setItem(ROLE_KEY, next).catch(() => {});
    if (next === 'wearer') {
      userStoppedListeningRef.current = false;
      autoListenAttemptedRef.current = false;
      userStoppedGpsRef.current = false;
      autoGpsAttemptedRef.current = false;
      autoRoutesAttemptedRef.current = false;
      if (!wearerFreeScreen) {
        speakPrompt('Wearer mode opened.', voiceGuidance);
      }
    } else {
      speakPrompt('Guardian mode opened.', voiceGuidance);
    }
  }

  function acceptGuardianPrivacy() {
    setGuardianPrivacyAccepted(true);
    void AsyncStorage.setItem(GUARDIAN_PRIVACY_KEY, 'true').catch(() => {});
  }

  function setFreeScreenMode(enabled: boolean) {
    setWearerFreeScreen(enabled);
    void AsyncStorage.setItem(WEARER_FREE_SCREEN_KEY, enabled ? 'true' : 'false').catch(() => {});
  }

  function clearRole() {
    userStoppedListeningRef.current = false;
    autoListenAttemptedRef.current = false;
    userStoppedGpsRef.current = false;
    autoGpsAttemptedRef.current = false;
    const activeListener = listener;
    if (activeListener && status.running) {
      void activeListener.stop().then(() => setStatus(activeListener.status())).catch(() => {});
    }
    setRole(null);
    void AsyncStorage.removeItem(ROLE_KEY).catch(() => {});
  }

  function openTelegramFallback() {
    tapLight();
    void Linking.openURL('tg://').catch(() => {
      setError('Telegram could not be opened. Open Telegram directly if needed.');
    });
  }

  function toggleTheme() {
    tapLight();
    const next: ThemePref = isDark ? 'light' : 'dark';
    setThemePref(next);
    void AsyncStorage.setItem('pathguide.theme', next).catch(() => {});
  }

  function handleVoiceChange(enabled: boolean) {
    tapLight();
    setVoiceGuidance(enabled);
    void AsyncStorage.setItem(WEARER_VOICE_KEY, enabled ? 'true' : 'false').catch(() => {});
  }

  function handlePaired(token: string, nextStatus: WearerServerStatus) {
    tapSuccess();
    userStoppedGpsRef.current = false;
    autoGpsAttemptedRef.current = false;
    setWearerToken(token);
    setWearerStatus(nextStatus);
    void AsyncStorage.setItem(WEARER_TOKEN_KEY, token).catch(() => {});
  }

  function handleUnpaired() {
    tapMedium();
    gpsStopRef.current?.();
    gpsStopRef.current = null;
    setGpsActive(false);
    setWearerToken('');
    setWearerStatus(null);
    setConfirmSos(false);
    void AsyncStorage.removeItem(WEARER_TOKEN_KEY).catch(() => {});
  }

  async function startGps(isAuto = false): Promise<boolean> {
    if (gpsBusy) return false;
    if (!wearerToken || !serverUrl) {
      if (!isAuto) {
        tapLight();
        setSetupOpen(true);
      }
      return false;
    }
    if (!isAuto) tapMedium();
    setError('');
    setGpsBusy(true);
    try {
      gpsStopRef.current?.();
      const stop = await startWearerGps(
        fix => {
          void readPhoneBattery().then(info =>
            sendWearerLocation(
              serverUrl,
              wearerToken,
              fix.lat,
              fix.lon,
              fix.accuracyM,
              info?.battery ?? null,
              info?.charging ?? null,
            ),
          )
            .then(st => setWearerStatus(st))
            .catch(() => {});
        },
        msg => setError(msg),
      );
      gpsStopRef.current = stop;
      userStoppedGpsRef.current = false;
      setGpsActive(true);
      tapSuccess();
      if (!isAuto) speakPrompt('Live location sharing started.', voiceGuidance);
      return true;
    } catch (e) {
      if (!isAuto) setError(e instanceof Error ? e.message : 'Could not start live GPS.');
      return false;
    } finally {
      setGpsBusy(false);
    }
  }

  async function stopGps() {
    if (gpsBusy) return;
    tapMedium();
    userStoppedGpsRef.current = true;
    setGpsBusy(true);
    try {
      gpsStopRef.current?.();
      gpsStopRef.current = null;
      setGpsActive(false);
      speakPrompt('Location sharing stopped.', voiceGuidance);
      if (wearerToken && serverUrl) {
        const st = await stopWearerLocation(serverUrl, wearerToken);
        setWearerStatus(st);
      }
    } catch {
      // Stopped locally even if server is unreachable.
    } finally {
      setGpsBusy(false);
    }
  }

  // Remove duplicate earlier auto-GPS useEffect (now driven by sessionEpoch below).

  function pressEmergencySos() {
    setError('');
    setSosSentNote('');
    if (!wearerToken) {
      tapLight();
      setSetupOpen(true);
      return;
    }
    tapWarning();
    setConfirmSos(true);
  }

  useEffect(() => {
    if (!confirmSos || role !== 'wearer') return;
    return startVoicePromptSession(
      'Send an SOS alert now? Say 1 for yes, send SOS, or say 2 to cancel.',
      {
        enabled: voiceGuidance,
        listenForChoice: !status.running,
        onPhase: () => {},
        onChoice: choice => {
          if (choice === '1') {
            void confirmSendSos();
          } else if (choice === '2') {
            tapLight();
            setConfirmSos(false);
            speakPrompt('SOS cancelled.', voiceGuidance);
          }
        },
      },
    );
  }, [confirmSos, role, voiceGuidance]);

  async function confirmSendSos() {
    if (busy || !wearerToken || !serverUrl) return;
    setBusy(true);
    setError('');
    try {
      const st = await sendWearerSos(serverUrl, wearerToken);
      setWearerStatus(st);
      setConfirmSos(false);
      setSosSentNote('SOS sent to Guardian map (and Telegram if connected).');
      tapSuccess();
      speakPrompt('SOS alert sent to your caregivers.', voiceGuidance);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not send SOS to the PC server.');
    } finally {
      setBusy(false);
    }
  }

  async function startListening(isAuto = false) {
    if (!listener || busy || status.running) return;
    if (!isAuto) tapMedium();
    setError('');
    setBusy(true);
    try {
      const url = relayAddress(address);
      if (Platform.OS === 'android' && engineMode === 'android-service') {
        const mic = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO, {
          title: 'Listen for loud sounds',
          message: 'PathGuide measures sound levels on your phone. No audio is saved or uploaded.',
          buttonPositive: 'Continue',
          buttonNegative: 'Cancel',
        });
        if (mic !== PermissionsAndroid.RESULTS.GRANTED) {
          throw new Error('Microphone permission is needed to listen.');
        }
        if (Number(Platform.Version) >= 33) {
          await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS);
        }
      }
      userStoppedListeningRef.current = false;
      await AsyncStorage.setItem('pathguide.relay', url);
      await listener.start(url);
      setAddress(url);
      setEditingRelay(false);
      setStatus(listener.status());
      tapSuccess();
      if (!isAuto) speakPrompt('Listening mode active.', voiceGuidance);
    } catch (e) {
      if (!address.trim()) setEditingRelay(true);
      setError(e instanceof Error ? e.message : 'Could not start listening.');
    } finally {
      setBusy(false);
    }
  }

  async function stopListening() {
    if (!listener || busy || !status.running) return;
    tapMedium();
    setError('');
    setBusy(true);
    try {
      userStoppedListeningRef.current = true;
      await listener.stop();
      setStatus(listener.status());
      speakPrompt('Listening paused.', voiceGuidance);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not stop listening.');
    } finally {
      setBusy(false);
    }
  }

  async function toggleListening() {
    if (status.running) {
      await stopListening();
    } else {
      await startListening(false);
    }
  }

  // Strictly reset Live Location back to default-ON (and keep mic OFF until double-tap)
  // whenever returning from background for a new Wearer session.
  const [sessionEpoch, setSessionEpoch] = useState(0);
  const lastAppStateRef = useRef(AppState.currentState);
  useEffect(() => {
    const sub = AppState.addEventListener('change', nextState => {
      const prev = lastAppStateRef.current;
      lastAppStateRef.current = nextState;
      if (prev === 'background' && nextState === 'active') {
        userStoppedGpsRef.current = false;
        autoGpsAttemptedRef.current = false;
        autoRoutesAttemptedRef.current = false;
        setSessionEpoch(n => n + 1);
      }
    });
    return () => sub.remove();
  }, []);

  // Default paired Wearer session to live shared GPS location + familiar route learning ON on every new session.
  useEffect(() => {
    if (!ready || role !== 'wearer' || Platform.OS === 'web') return;
    if (!wearerToken || !serverUrl || gpsActive || gpsBusy || setupOpen) return;
    if (userStoppedGpsRef.current || autoGpsAttemptedRef.current) return;
    autoGpsAttemptedRef.current = true;
    void startGps(true);
  }, [ready, role, wearerToken, serverUrl, gpsActive, gpsBusy, setupOpen, sessionEpoch]);

  useEffect(() => {
    if (!ready || role !== 'wearer' || Platform.OS === 'web') return;
    if (!wearerToken || !serverUrl || setupOpen) return;
    if (!wearerStatus?.routes_enabled || wearerStatus.routes_consent) return;
    if (autoRoutesAttemptedRef.current) return;
    autoRoutesAttemptedRef.current = true;
    void setWearerRoutes(serverUrl, wearerToken, { consent: true })
      .then(st => setWearerStatus(st))
      .catch(() => {});
  }, [ready, role, wearerToken, serverUrl, setupOpen, wearerStatus, sessionEpoch]);

  async function pauseMicForSpeech(): Promise<boolean> {
    const activeListener = listener;
    if (!activeListener || !activeListener.status().running) return false;
    try {
      await activeListener.stop();
      setStatus(activeListener.status());
      return true;
    } catch {
      return false;
    }
  }

  async function resumeMicAfterSpeech(): Promise<void> {
    if (userStoppedListeningRef.current) return;
    await startListening(true);
  }

  // Keep screen awake in Expo Go while Wearer listening mode is active so the OS does not suspend the mic.
  useEffect(() => {
    if (Platform.OS === 'web') return;
    const keepOn = role === 'wearer' && status.running;
    if (keepOn) {
      void activateKeepAwakeAsync('pathguide-wearer-listening').catch(() => {});
    } else {
      void deactivateKeepAwake('pathguide-wearer-listening').catch(() => {});
    }
    return () => {
      void deactivateKeepAwake('pathguide-wearer-listening').catch(() => {});
    };
  }, [role, status.running]);

  if (!ready) {
    return (
      <View style={{ flex: 1, backgroundColor: palette.canvas, alignItems: 'center', justifyContent: 'center' }}>
        <StatusBar barStyle={isDark ? 'light-content' : 'dark-content'} />
      </View>
    );
  }

  // Initial Role Picker
  if (role === null) {
    return (
      <>
        <StatusBar barStyle={isDark ? 'light-content' : 'dark-content'} />
        <RolePickerScreen
          isDark={isDark}
          reduceTransparency={reduceTransparency}
          voiceGuidance={voiceGuidance}
          guardianPrivacyAccepted={guardianPrivacyAccepted}
          onAcceptGuardianPrivacy={acceptGuardianPrivacy}
          onToggleVoice={() => handleVoiceChange(!voiceGuidance)}
          onToggleTheme={toggleTheme}
          onSelectRole={selectRole}
        />
      </>
    );
  }

  // Dedicated Full-Bleed Native Guardian Role
  if (role === 'guardian') {
    return (
      <>
        <StatusBar barStyle={isDark ? 'light-content' : 'dark-content'} />
        <GuardianScreen
          autoGuardianUrl={serverUrl || detected.guardianUrl}
          isDark={isDark}
          reduceTransparency={reduceTransparency}
          onToggleTheme={toggleTheme}
          onSwitchRole={clearRole}
        />
      </>
    );
  }

  // Dedicated Free-Screen Gesture Wearer Mode (default for Wearer; zero buttons below top bar)
  if (wearerFreeScreen) {
    return (
      <>
        <StatusBar barStyle={isDark ? 'light-content' : 'dark-content'} />
        <WearerFreeScreen
          isDark={isDark}
          reduceTransparency={reduceTransparency}
          status={status}
          error={error}
          gpsActive={gpsActive}
          paired={Boolean(wearerToken)}
          voiceGuidance={voiceGuidance}
          onToggleTheme={toggleTheme}
          onSwitchRole={clearRole}
          onSwitchToUiMode={() => setFreeScreenMode(false)}
          onToggleListening={toggleListening}
          onPauseMicForSpeech={pauseMicForSpeech}
          onResumeMicAfterSpeech={resumeMicAfterSpeech}
          onToggleGps={async () => {
            if (gpsActive) await stopGps();
            else await startGps(false);
          }}
          onTriggerSos={confirmSendSos}
        />
      </>
    );
  }

  // Dedicated Full-Screen Apple HIG Wearer UI Mode
  const modeLabel = engineMode === 'android-service'
    ? 'Android Service'
    : engineMode === 'expo-audio'
      ? 'Expo Go'
      : 'Preview';

  const linkHealthy = status.running && status.relay && status.band && status.audio && status.healthAgeMs >= 0 && status.healthAgeMs <= 6000;
  const linkWarn = status.running && !linkHealthy;
  const displayRelay = address.trim().replace(/^http:\/\//, '') || 'Not set';
  const isAutoDetected = Boolean(detected.relayUrl && address.trim() === detected.relayUrl);

  return (
    <SafeAreaView edges={['top', 'left', 'right']} style={{ flex: 1, backgroundColor: palette.canvas }}>
      <StatusBar barStyle={isDark ? 'light-content' : 'dark-content'} />

      <ScrollView
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ paddingHorizontal: 18, paddingTop: 10, paddingBottom: Math.max(insets.bottom, 24) + 16 }}
      >
        <View style={{ width: '100%', maxWidth: 540, alignSelf: 'center', gap: 18 }}>
          {/* Large Title + Companion Liquid Glass Controls */}
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingHorizontal: 4, paddingTop: 4 }}>
            <View style={{ flex: 1 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <Text
                  accessibilityRole="header"
                  style={{ color: palette.label, fontSize: 30, fontWeight: '700', letterSpacing: -0.6 }}
                >
                  Wearer
                </Text>
                <View
                  style={{
                    paddingHorizontal: 10,
                    paddingVertical: 4,
                    borderRadius: RADII.pill,
                    backgroundColor: status.running
                      ? (linkHealthy ? palette.greenSoft : palette.orangeSoft)
                      : palette.fill,
                  }}
                >
                  <Text
                    style={{
                      color: status.running
                        ? (linkHealthy ? palette.green : palette.orange)
                        : palette.secondaryLabel,
                      fontSize: 12,
                      fontWeight: '700',
                    }}
                  >
                    {status.running ? (linkHealthy ? 'Live' : 'No Signal') : 'Mic Off'}
                  </Text>
                </View>
              </View>
            </View>

            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
              <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
                <TouchableOpacity
                  activeOpacity={0.7}
                  accessibilityRole="button"
                  accessibilityLabel="Switch role"
                  onPress={() => { tapLight(); clearRole(); }}
                  style={{ minHeight: 40, paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', gap: 5 }}
                >
                  <Ionicons name="swap-horizontal" size={16} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.label, fontSize: 13, fontWeight: '600' }}>Role</Text>
                </TouchableOpacity>
              </LiquidGlass>

              <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
                <TouchableOpacity
                  activeOpacity={0.7}
                  accessibilityRole="button"
                  accessibilityLabel={`Switch to ${isDark ? 'light' : 'dark'} appearance`}
                  onPress={toggleTheme}
                  style={{ width: 40, height: 40, alignItems: 'center', justifyContent: 'center' }}
                >
                  <Ionicons name={isDark ? 'sunny' : 'moon'} size={17} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
                </TouchableOpacity>
              </LiquidGlass>
            </View>
          </View>

          {/* Hero Status Card */}
          <View
            style={[
              palette.cardShadow,
              {
                backgroundColor: palette.card,
                borderRadius: RADII.card,
                borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                borderColor: palette.separator,
                padding: 18,
                gap: 14,
              },
            ]}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14 }}>
              <View
                style={{
                  width: 52,
                  height: 52,
                  borderRadius: 16,
                  backgroundColor: status.running
                    ? (linkHealthy ? palette.greenSoft : palette.orangeSoft)
                    : palette.fill,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <Ionicons
                  name={status.running ? (linkHealthy ? 'mic' : 'radio') : 'mic-off-outline'}
                  size={26}
                  color={status.running ? (linkHealthy ? palette.green : palette.orange) : palette.secondaryLabel}
                  accessibilityElementsHidden
                  importantForAccessibility="no"
                />
              </View>
              <View style={{ flex: 1 }}>
                <Text accessibilityLiveRegion="polite" style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.4 }}>
                  {status.message}
                </Text>
                <Text
                  accessibilityLiveRegion="polite"
                  style={{
                    color: linkHealthy ? palette.green : linkWarn ? palette.orange : palette.secondaryLabel,
                    fontSize: 14,
                    fontWeight: '600',
                    marginTop: 2,
                  }}
                >
                  {linkLabel(status)}
                </Text>
              </View>
              {gpsActive && (
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 10, paddingVertical: 5, borderRadius: RADII.pill, backgroundColor: palette.greenSoft }}>
                  <Ionicons name="location" size={13} color={palette.green} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.green, fontSize: 12, fontWeight: '700' }}>GPS</Text>
                </View>
              )}
            </View>

            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, paddingVertical: 10, borderRadius: RADII.input, backgroundColor: palette.fill }}>
              <Ionicons name={status.running ? 'pulse-outline' : 'mic-off-outline'} size={16} color={palette.secondaryLabel} accessibilityElementsHidden importantForAccessibility="no" />
              <Text accessibilityLiveRegion="polite" style={{ flex: 1, color: palette.label, fontSize: 14 }}>
                {status.running
                  ? (status.lastEvent || 'Quiet · no noise events yet')
                  : 'Microphone off · tap Start Listening'}
              </Text>
            </View>

            {status.running && <SoundLevelBar palette={palette} dbfs={status.dbfs} baseline={status.baseline} />}
          </View>

          {/* Primary Controls: Tactile Capsule Listen Button + Prominent Emergency SOS */}
          <View style={{ gap: 12 }}>
            <TouchableOpacity
              activeOpacity={0.8}
              accessibilityRole="button"
              disabled={!supported || busy}
              accessibilityState={{ disabled: !supported || busy }}
              onPress={() => void toggleListening()}
              style={{
                minHeight: 62,
                borderRadius: RADII.pill,
                backgroundColor: status.running ? palette.blueSoft : palette.blue,
                borderWidth: status.running ? 1.5 : 0,
                borderColor: status.running ? palette.blue : 'transparent',
                flexDirection: 'row',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 10,
                paddingHorizontal: 22,
                opacity: !supported || busy ? 0.45 : 1,
              }}
            >
              <Ionicons
                name={status.running ? 'stop-circle' : 'mic'}
                size={24}
                color={status.running ? palette.blue : palette.onBlue}
                accessibilityElementsHidden
                importantForAccessibility="no"
              />
              <Text style={{ color: status.running ? palette.blue : palette.onBlue, fontSize: 18, fontWeight: '700', letterSpacing: -0.3 }}>
                {busy ? 'Please wait…' : status.running ? 'Stop Listening' : 'Start Listening'}
              </Text>
            </TouchableOpacity>

            <Text style={{ color: palette.secondaryLabel, fontSize: 12.5, textAlign: 'center' }}>
              {engineMode === 'expo-audio'
                ? 'Expo Go foreground mode · keep screen on while listening'
                : engineMode === 'android-service'
                  ? 'Monitors loud sounds and alerts your band over local Wi-Fi'
                  : 'Preview only · open in Expo Go or the Android build'}
            </Text>

            {!confirmSos ? (
              <TouchableOpacity
                activeOpacity={0.8}
                accessibilityRole="button"
                accessibilityLabel="Emergency SOS"
                accessibilityHint={wearerToken ? 'Asks to confirm before alerting caregivers' : 'Opens wearer setup to enable in-app SOS'}
                onPress={pressEmergencySos}
                style={[
                  palette.cardShadow,
                  {
                    minHeight: 74,
                    borderRadius: RADII.card,
                    backgroundColor: palette.redSoft,
                    borderWidth: 1.5,
                    borderColor: palette.red,
                    paddingHorizontal: 18,
                    paddingVertical: 14,
                    flexDirection: 'row',
                    alignItems: 'center',
                    gap: 14,
                  },
                ]}
              >
                <View style={{ width: 44, height: 44, borderRadius: 14, backgroundColor: palette.red, alignItems: 'center', justifyContent: 'center' }}>
                  <Ionicons name="alert-circle" size={26} color="#FFFFFF" accessibilityElementsHidden importantForAccessibility="no" />
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={{ color: palette.red, fontSize: 18, fontWeight: '700', letterSpacing: -0.3 }}>
                    Emergency SOS
                  </Text>
                  <Text style={{ color: palette.red, fontSize: 13, fontWeight: '600', opacity: 0.88, marginTop: 1 }}>
                    {wearerToken ? 'Tap to alert caregiver · asks to confirm' : 'Tap to pair wearer phone for in-app SOS'}
                  </Text>
                </View>
                <Ionicons name="chevron-forward" size={20} color={palette.red} accessibilityElementsHidden importantForAccessibility="no" />
              </TouchableOpacity>
            ) : (
              <View
                style={[
                  palette.cardShadow,
                  {
                    borderRadius: RADII.card,
                    backgroundColor: palette.card,
                    borderWidth: 2,
                    borderColor: palette.red,
                    padding: 18,
                    gap: 12,
                  },
                ]}
              >
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
                  <Ionicons name="warning" size={24} color={palette.red} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text accessibilityRole="alert" style={{ flex: 1, color: palette.label, fontSize: 18, fontWeight: '700' }}>
                    Send SOS alert now?
                  </Text>
                </View>
                <TouchableOpacity
                  activeOpacity={0.8}
                  accessibilityRole="button"
                  disabled={busy}
                  onPress={() => void confirmSendSos()}
                  style={{
                    minHeight: 58,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.red,
                    flexDirection: 'row',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 8,
                    opacity: busy ? 0.5 : 1,
                  }}
                >
                  <Ionicons name="alert-circle" size={22} color="#FFFFFF" accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: '#FFFFFF', fontSize: 17, fontWeight: '700' }}>
                    {busy ? 'Sending SOS…' : 'YES — Send SOS Now'}
                  </Text>
                </TouchableOpacity>
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  accessibilityLabel="Cancel SOS. Choice 2."
                  disabled={busy}
                  onPress={() => { tapLight(); setConfirmSos(false); speakPrompt('SOS cancelled.', voiceGuidance); }}
                  style={{ minHeight: 48, borderRadius: RADII.pill, backgroundColor: palette.fill, alignItems: 'center', justifyContent: 'center' }}
                >
                  <Text style={{ color: palette.label, fontSize: 15, fontWeight: '600' }}>Cancel</Text>
                </TouchableOpacity>
              </View>
            )}

            {!!sosSentNote && (
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 14, paddingVertical: 12, borderRadius: RADII.control, backgroundColor: palette.greenSoft }}>
                <Ionicons name="checkmark-circle" size={20} color={palette.green} accessibilityElementsHidden importantForAccessibility="no" />
                <Text accessibilityLiveRegion="polite" style={{ flex: 1, color: palette.green, fontSize: 14, fontWeight: '600' }}>
                  {sosSentNote}
                </Text>
              </View>
            )}

            {!!error && (
              <View style={{ borderRadius: RADII.control, backgroundColor: palette.redSoft, padding: 14, gap: 8 }}>
                <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
                  <Ionicons name="alert-circle" size={20} color={palette.red} style={{ marginTop: 1 }} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text accessibilityRole="alert" style={{ flex: 1, color: palette.red, fontSize: 14, fontWeight: '600', lineHeight: 20 }}>
                    {error}
                  </Text>
                </View>
                {Platform.OS !== 'web' && (
                  <TouchableOpacity
                    activeOpacity={0.7}
                    accessibilityRole="button"
                    onPress={() => { tapLight(); void Linking.openSettings().catch(() => setError('Open Settings → PathGuide / Expo Go → Permissions.')); }}
                    style={{ flexDirection: 'row', alignItems: 'center', gap: 6, paddingVertical: 4 }}
                  >
                    <Ionicons name="settings-outline" size={16} color={palette.red} accessibilityElementsHidden importantForAccessibility="no" />
                    <Text style={{ color: palette.red, fontSize: 14, fontWeight: '700', textDecorationLine: 'underline' }}>
                      Open App Settings
                    </Text>
                  </TouchableOpacity>
                )}
              </View>
            )}
          </View>

          {/* Inset Grouped Section: Wearer Controls */}
          <GroupedSection palette={palette} title="Wearer Controls">
            <GroupedRow
              palette={palette}
              icon="hand-left-outline"
              iconBg={palette.blue}
              title="Free Screen Mode"
              subtitle="Button-free eyes-free gesture space"
              onPress={() => { tapLight(); setFreeScreenMode(true); }}
              trailing={
                <View style={{ paddingHorizontal: 14, paddingVertical: 7, borderRadius: RADII.pill, backgroundColor: palette.blueSoft }}>
                  <Text style={{ color: palette.blue, fontSize: 13, fontWeight: '700' }}>Open</Text>
                </View>
              }
            />
            <Hairline palette={palette} />
            <GroupedRow
              palette={palette}
              icon={gpsActive ? 'location' : 'location-outline'}
              iconBg={gpsActive ? palette.green : palette.blue}
              title="Live Phone GPS"
              subtitle={gpsActive ? 'Streaming location to Guardian map' : 'Off · tap to share location'}
              disabled={gpsBusy || Platform.OS === 'web'}
              onPress={() => void (gpsActive ? stopGps() : startGps())}
              trailing={
                <View style={{ paddingHorizontal: 14, paddingVertical: 7, borderRadius: RADII.pill, backgroundColor: gpsActive ? palette.greenSoft : palette.blueSoft }}>
                  <Text style={{ color: gpsActive ? palette.green : palette.blue, fontSize: 13, fontWeight: '700' }}>
                    {gpsBusy ? 'Wait…' : gpsActive ? 'Stop' : 'Share'}
                  </Text>
                </View>
              }
            />
            <Hairline palette={palette} />
            <GroupedRow
              palette={palette}
              icon={wearerToken ? 'checkmark-circle' : 'accessibility'}
              iconBg={wearerToken ? palette.green : palette.indigo}
              title="Wearer Setup & Safety"
              subtitle={wearerToken ? `Paired${wearerStatus?.name ? ` as ${wearerStatus.name}` : ''} · voice & routes` : 'Guided 6-digit pairing & voice setup'}
              chevron
              onPress={() => { tapLight(); setSetupOpen(true); }}
            />
          </GroupedSection>

          {/* Inset Grouped Section: Local Connection */}
          <GroupedSection palette={palette} title="Local Connection">
            <View>
              <GroupedRow
                palette={palette}
                icon="wifi"
                iconBg={address.trim() ? palette.blue : palette.orange}
                title={`PC · ${displayRelay}`}
                subtitle={isAutoDetected ? 'Auto-detected on this Wi-Fi' : address.trim() ? 'Manual PC address' : 'Enter your PC’s local IPv4'}
                onPress={!status.running ? () => { tapLight(); setEditingRelay(v => !v); } : undefined}
                trailing={
                  !status.running ? (
                    <View style={{ paddingHorizontal: 12, paddingVertical: 6, borderRadius: RADII.pill, backgroundColor: palette.fill }}>
                      <Text style={{ color: palette.label, fontSize: 13, fontWeight: '600' }}>
                        {editingRelay ? 'Done' : 'Edit'}
                      </Text>
                    </View>
                  ) : undefined
                }
              />
              {editingRelay && !status.running && (
                <View style={{ paddingHorizontal: 16, paddingBottom: 14, gap: 10 }}>
                  <TextInput
                    accessibilityLabel="PC relay address"
                    value={address}
                    onChangeText={setAddress}
                    editable={!busy}
                    autoCapitalize="none"
                    autoCorrect={false}
                    keyboardType="url"
                    placeholder="192.168.43.10:8790"
                    placeholderTextColor={palette.tertiaryLabel}
                    style={{
                      minHeight: 46,
                      borderRadius: RADII.input,
                      backgroundColor: palette.fill,
                      color: palette.label,
                      paddingHorizontal: 14,
                      fontSize: 16,
                    }}
                  />
                  <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                    <Text style={{ flex: 1, color: palette.secondaryLabel, fontSize: 12 }}>
                      Same Wi-Fi as PC and band (private IPv4).
                    </Text>
                    {!!detected.relayUrl && address.trim() !== detected.relayUrl && (
                      <TouchableOpacity
                        activeOpacity={0.75}
                        accessibilityRole="button"
                        onPress={() => { tapLight(); setAddress(detected.relayUrl!); setError(''); }}
                        style={{ flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 11, paddingVertical: 6, borderRadius: RADII.pill, backgroundColor: palette.blueSoft }}
                      >
                        <Ionicons name="locate" size={14} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
                        <Text style={{ color: palette.blue, fontSize: 12, fontWeight: '700' }}>Auto-Detect</Text>
                      </TouchableOpacity>
                    )}
                  </View>
                </View>
              )}
            </View>
            <Hairline palette={palette} />
            <View>
              <GroupedRow
                palette={palette}
                icon="shield-checkmark"
                iconBg="#8E8E93"
                title="How It Works & Limits"
                subtitle={showInfo ? 'Tap to hide safety details' : 'Calibration, local Wi-Fi & Telegram'}
                accessibilityState={{ expanded: showInfo }}
                onPress={() => { tapLight(); setShowInfo(v => !v); }}
                trailing={
                  <Ionicons
                    name={showInfo ? 'chevron-up' : 'chevron-down'}
                    size={18}
                    color={palette.tertiaryLabel}
                    accessibilityElementsHidden
                    importantForAccessibility="no"
                  />
                }
              />
              {showInfo && (
                <View style={{ paddingHorizontal: 16, paddingBottom: 16, gap: 8 }}>
                  <Text style={{ color: palette.secondaryLabel, fontSize: 13, lineHeight: 19 }}>
                    • Start in a quiet place (3 s baseline). No microphone audio is saved or uploaded.
                  </Text>
                  <Text style={{ color: palette.secondaryLabel, fontSize: 13, lineHeight: 19 }}>
                    • In-app GPS and SOS work over local Wi-Fi (foreground in Expo Go). Connect Telegram for off-Wi-Fi caregiver alerts or locked-screen GPS.
                  </Text>
                  <Text style={{ color: palette.secondaryLabel, fontSize: 13, lineHeight: 19 }}>
                    • Traffic or music can trigger sustained noise. Real-band obstacle-priority and locked-screen tests are required before walking trials.
                  </Text>
                  {Platform.OS !== 'web' && (
                    <TouchableOpacity
                      activeOpacity={0.75}
                      accessibilityRole="button"
                      onPress={openTelegramFallback}
                      style={{
                        marginTop: 4,
                        minHeight: 42,
                        borderRadius: RADII.pill,
                        backgroundColor: palette.blueSoft,
                        flexDirection: 'row',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: 6,
                      }}
                    >
                      <Ionicons name="paper-plane" size={15} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
                      <Text style={{ color: palette.blue, fontSize: 13, fontWeight: '700' }}>Open Telegram (Optional)</Text>
                    </TouchableOpacity>
                  )}
                </View>
              )}
            </View>
          </GroupedSection>
        </View>
      </ScrollView>

      <WearerSetupModal
        visible={setupOpen}
        isDark={isDark}
        serverUrl={serverUrl}
        wearerToken={wearerToken}
        wearerStatus={wearerStatus}
        voiceGuidance={voiceGuidance}
        gpsActive={gpsActive}
        onVoiceChange={handleVoiceChange}
        onPaired={handlePaired}
        onStatusChange={setWearerStatus}
        onUnpaired={handleUnpaired}
        onStartGps={startGps}
        onClose={() => setSetupOpen(false)}
      />
    </SafeAreaView>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <PathGuideShell />
    </SafeAreaProvider>
  );
}
