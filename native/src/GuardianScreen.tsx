import React, { useEffect, useRef, useState } from 'react';
import { Platform, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import AsyncStorage from '@react-native-async-storage/async-storage';
import MapView, { Circle, Marker, UrlTile } from 'react-native-maps';
import Ionicons from '@expo/vector-icons/Ionicons';
import { LiquidGlass } from './AppleUI';
import {
  ackGuardianSos,
  adminTestEvent,
  AuthRequiredError,
  eventSummary,
  fetchGuardianBundle,
  formatAge,
  type GuardianEvent,
  guardianPair,
  type GuardianRoutes,
  guardianSignOut,
  type GuardianState,
} from './guardian-api';
import { GuardianAdminModal } from './GuardianAdminModal';
import { detectNewGuardianAlerts, formatAlertNotification } from './guardian-alert-logic';
import {
  configureGuardianNotifications,
  type NotificationPermissionState,
  sendGuardianBanner,
  setGuardianAlertMuted,
  startSosAlarm,
  stopSosAlarm,
  triggerWarningCue,
} from './guardian-alerts';
import {
  getLanMonitorStatus,
  lanBackgroundServiceSupported,
  setGuardianKeepAwake,
  startLanBackgroundMonitor,
  stopLanBackgroundMonitor,
} from './guardian-lan-monitor';
import { tapLight, tapMedium, tapSuccess, tapWarning } from './haptics';
import { guardianAddress } from './relay';
import { applePalette, RADII } from './theme';

const GUARDIAN_URL_KEY = 'pathguide.guardianUrl';
const GUARDIAN_TOKEN_KEY = 'pathguide.guardianToken';
const GUARDIAN_MUTED_KEY = 'pathguide.guardianAlertsMuted';
const GUARDIAN_AWAKE_KEY = 'pathguide.guardianKeepAwake';
const DEFAULT_REGION = { latitude: 14.5995, longitude: 120.9842, latitudeDelta: 0.015, longitudeDelta: 0.015 };

interface GuardianScreenProps {
  autoGuardianUrl: string | null;
  isDark: boolean;
  reduceTransparency: boolean;
  onToggleTheme: () => void;
  onSwitchRole: () => void;
}

export function GuardianScreen({
  autoGuardianUrl,
  isDark,
  reduceTransparency,
  onToggleTheme,
  onSwitchRole,
}: GuardianScreenProps) {
  const palette = applePalette(isDark);
  const insets = useSafeAreaInsets();
  const mapRef = useRef<MapView | null>(null);

  const [serverUrl, setServerUrl] = useState(() => autoGuardianUrl ?? '');
  const [urlDraft, setUrlDraft] = useState(() => autoGuardianUrl ?? '');
  const [editingServer, setEditingServer] = useState(false);
  const [token, setToken] = useState('');
  const [ready, setReady] = useState(false);

  const [needsAuth, setNeedsAuth] = useState(false);
  const [codeDigits, setCodeDigits] = useState('');
  const [authError, setAuthError] = useState('');
  const [authBusy, setAuthBusy] = useState(false);

  const [state, setState] = useState<GuardianState | null>(null);
  const [events, setEvents] = useState<GuardianEvent[]>([]);
  const [routes, setRoutes] = useState<GuardianRoutes>({ enabled: false, cells: [], places: [], cell_m: 28 });
  const [connError, setConnError] = useState('');
  const [receivedAt, setReceivedAt] = useState<number>(Date.now());
  const [nowTick, setNowTick] = useState<number>(Date.now());

  const [follow, setFollow] = useState(true);
  const [sheetExpanded, setSheetExpanded] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [ackBusy, setAckBusy] = useState(false);

  const [alertsMuted, setAlertsMuted] = useState(false);
  const [keepAwake, setKeepAwake] = useState(false);
  const [lanBgActive, setLanBgActive] = useState(() => getLanMonitorStatus().running);
  const [demoBusy, setDemoBusy] = useState(false);
  const [sosSilencedForId, setSosSilencedForId] = useState<string | null>(null);
  const [notifPerm, setNotifPerm] = useState<NotificationPermissionState>('unknown');
  const alertsMutedRef = useRef(false);
  const alertTrackerRef = useRef<{ initialized: boolean; seenIds: Set<string> }>({
    initialized: false,
    seenIds: new Set<string>(),
  });

  useEffect(() => {
    alertsMutedRef.current = alertsMuted;
    setGuardianAlertMuted(alertsMuted);
  }, [alertsMuted]);

  useEffect(() => {
    let mounted = true;
    void Promise.all([
      AsyncStorage.getItem(GUARDIAN_URL_KEY),
      AsyncStorage.getItem(GUARDIAN_TOKEN_KEY),
      AsyncStorage.getItem(GUARDIAN_MUTED_KEY),
      AsyncStorage.getItem(GUARDIAN_AWAKE_KEY),
    ]).then(([savedUrl, savedToken, savedMuted, savedAwake]) => {
      if (!mounted) return;
      if (!autoGuardianUrl && savedUrl) {
        setServerUrl(savedUrl);
        setUrlDraft(savedUrl);
      }
      if (savedToken) setToken(savedToken);
      if (savedMuted === '1') {
        setAlertsMuted(true);
        alertsMutedRef.current = true;
        setGuardianAlertMuted(true);
      }
      if (savedAwake === '1') setKeepAwake(true);
    }).finally(() => { if (mounted) setReady(true); });
    return () => { mounted = false; };
  }, [autoGuardianUrl]);

  useEffect(() => {
    const active = keepAwake && ready && Boolean(serverUrl) && !needsAuth;
    void setGuardianKeepAwake(active);
    return () => { void setGuardianKeepAwake(false); };
  }, [keepAwake, ready, serverUrl, needsAuth]);

  function toggleKeepAwake() {
    tapLight();
    setKeepAwake(prev => {
      const next = !prev;
      void AsyncStorage.setItem(GUARDIAN_AWAKE_KEY, next ? '1' : '0').catch(() => {});
      return next;
    });
  }

  async function toggleLanBackgroundMonitor() {
    if (!lanBackgroundServiceSupported || !serverUrl) return;
    tapMedium();
    if (lanBgActive) {
      await stopLanBackgroundMonitor();
      setLanBgActive(false);
    } else {
      try {
        await startLanBackgroundMonitor(serverUrl, token);
        setLanBgActive(true);
        tapSuccess();
      } catch (e) {
        setConnError(e instanceof Error ? e.message : 'Could not start LAN background monitor.');
      }
    }
  }

  async function triggerQuickDemo(what: 'sos' | 'hazard' | 'battery') {
    if (demoBusy || !serverUrl) return;
    tapMedium();
    setDemoBusy(true);
    try {
      await adminTestEvent(serverUrl, token, what);
      await pollOnce(serverUrl, token);
    } catch (e) {
      setConnError(e instanceof Error ? e.message : 'Could not trigger test event.');
    } finally {
      setDemoBusy(false);
    }
  }

  useEffect(() => {
    if (!ready || !serverUrl || needsAuth) return;
    let active = true;
    void configureGuardianNotifications().then(status => {
      if (active) setNotifPerm(status);
    });
    return () => { active = false; };
  }, [ready, serverUrl, needsAuth]);

  function toggleAlertsMuted() {
    tapLight();
    setAlertsMuted(prev => {
      const next = !prev;
      alertsMutedRef.current = next;
      setGuardianAlertMuted(next);
      void AsyncStorage.setItem(GUARDIAN_MUTED_KEY, next ? '1' : '0').catch(() => {});
      return next;
    });
  }

  async function pollOnce(activeUrl = serverUrl, activeToken = token) {
    if (!activeUrl) return;
    try {
      const bundle = await fetchGuardianBundle(activeUrl, activeToken);
      setState(bundle.state);
      setEvents(bundle.events);
      setRoutes(bundle.routes);
      setReceivedAt(Date.now());
      setNeedsAuth(false);
      setConnError('');

      const tracker = alertTrackerRef.current;
      const diff = detectNewGuardianAlerts(tracker.seenIds, bundle.events, tracker.initialized);
      alertTrackerRef.current = { initialized: true, seenIds: diff.nextIds };

      const muted = alertsMutedRef.current;
      if (diff.newSos) {
        const msg = formatAlertNotification(diff.newSos);
        void sendGuardianBanner(msg.title, msg.body, true, muted);
      }
      for (const warning of diff.newWarnings) {
        const msg = formatAlertNotification(warning);
        void sendGuardianBanner(msg.title, msg.body, false, muted);
        triggerWarningCue(msg.spoken, muted);
      }
    } catch (e) {
      if (e instanceof AuthRequiredError) {
        stopSosAlarm();
        alertTrackerRef.current = { initialized: false, seenIds: new Set<string>() };
        setNeedsAuth(true);
        setConnError('');
        if (activeToken) {
          setToken('');
          void AsyncStorage.removeItem(GUARDIAN_TOKEN_KEY).catch(() => {});
          setAuthError('Session expired. Enter a fresh PG-XXXX code.');
        }
      } else {
        setConnError(e instanceof Error ? e.message : 'Cannot reach PathGuide server.');
      }
    }
  }

  useEffect(() => {
    if (!ready || !serverUrl) return;
    void pollOnce(serverUrl, token);
    const pollId = setInterval(() => void pollOnce(serverUrl, token), 4000);
    const tickId = setInterval(() => setNowTick(Date.now()), 1000);
    return () => {
      clearInterval(pollId);
      clearInterval(tickId);
    };
  }, [ready, serverUrl, token]);

  useEffect(() => {
    if (!follow || !state?.fix || !mapRef.current) return;
    mapRef.current.animateToRegion(
      {
        latitude: state.fix.lat,
        longitude: state.fix.lon,
        latitudeDelta: 0.006,
        longitudeDelta: 0.006,
      },
      600,
    );
  }, [follow, state?.fix?.lat, state?.fix?.lon]);

  async function submitCode() {
    if (authBusy || !serverUrl) return;
    tapMedium();
    setAuthError('');
    setAuthBusy(true);
    try {
      const res = await guardianPair(serverUrl, codeDigits);
      setToken(res.token);
      setCodeDigits('');
      setNeedsAuth(false);
      await AsyncStorage.setItem(GUARDIAN_TOKEN_KEY, res.token);
      tapSuccess();
      void pollOnce(serverUrl, res.token);
    } catch (e) {
      setAuthError(e instanceof Error ? e.message : 'Code did not work.');
    } finally {
      setAuthBusy(false);
    }
  }

  function applyServerUrl() {
    tapLight();
    setAuthError('');
    setConnError('');
    try {
      const normalized = guardianAddress(urlDraft);
      setServerUrl(normalized);
      setUrlDraft(normalized);
      setEditingServer(false);
      void AsyncStorage.setItem(GUARDIAN_URL_KEY, normalized).catch(() => {});
    } catch (e) {
      setAuthError(e instanceof Error ? e.message : 'Enter a valid local PC IPv4 address.');
    }
  }

  async function handleSignOut() {
    tapMedium();
    stopSosAlarm();
    void stopLanBackgroundMonitor();
    setLanBgActive(false);
    alertTrackerRef.current = { initialized: false, seenIds: new Set<string>() };
    setSosSilencedForId(null);
    await guardianSignOut(serverUrl, token);
    setToken('');
    setState(null);
    setEvents([]);
    setNeedsAuth(true);
    void AsyncStorage.removeItem(GUARDIAN_TOKEN_KEY).catch(() => {});
  }

  async function handleAck(eventId: string) {
    if (ackBusy || !serverUrl) return;
    tapWarning();
    stopSosAlarm();
    setSosSilencedForId(eventId);
    setAckBusy(true);
    try {
      await ackGuardianSos(serverUrl, token, eventId);
      tapSuccess();
      await pollOnce(serverUrl, token);
    } catch (e) {
      setConnError(e instanceof Error ? e.message : 'Could not acknowledge SOS.');
    } finally {
      setAckBusy(false);
    }
  }

  function panTo(lat: number, lon: number) {
    tapLight();
    setFollow(false);
    mapRef.current?.animateToRegion({ latitude: lat, longitude: lon, latitudeDelta: 0.005, longitudeDelta: 0.005 }, 500);
  }

  const openSos = events.find(e => e.type === 'sos' && !e.ack) ?? null;
  const openSosId = openSos?.id ?? null;

  useEffect(() => {
    if (!openSosId || needsAuth || sosSilencedForId === openSosId) {
      stopSosAlarm();
      return;
    }
    const msg = formatAlertNotification(openSos!);
    startSosAlarm(msg.spoken, alertsMuted);
    return () => {
      stopSosAlarm();
    };
  }, [openSosId, alertsMuted, needsAuth, sosSilencedForId]);
  const fix = state?.fix ?? null;
  const fixAgeMs = fix && state ? Math.max(0, state.server_ts - fix.ts) + Math.max(0, nowTick - receivedAt) : null;
  const phoneSharing = Boolean(state?.phone_location?.sharing);
  const phoneBattery = state?.phone_location?.battery ?? null;
  const phoneCharging = Boolean(state?.phone_location?.charging);
  const reconnecting = Boolean(connError && state);
  const stale = fixAgeMs !== null && fixAgeMs > 120_000;
  const isMock = state?.source === 'mock' || fix?.source === 'mock';
  const factCount = 2 + (state?.battery != null ? 1 : 0) + (phoneBattery != null ? 1 : 0);

  const statusMeta = (() => {
    if (openSos) return { label: 'SOS', headline: 'Needs help', sub: 'SOS alert active — respond below.', color: palette.red, soft: palette.redSoft };
    if (connError && !state) return { label: 'Offline', headline: 'Cannot reach server', sub: connError, color: palette.orange, soft: palette.orangeSoft };
    if (!fix) return { label: 'Not Live', headline: 'No one is live', sub: 'Waiting for wearer phone GPS or simulated wearer.', color: palette.secondaryLabel, soft: palette.fill };
    if (stale || (!phoneSharing && !state?.online)) {
      return { label: 'No Signal', headline: 'Signal stale', sub: `Last update ${formatAge(fixAgeMs)}.`, color: palette.orange, soft: palette.orangeSoft };
    }
    return {
      label: 'Live',
      headline: isMock ? 'Simulated Walk' : 'Walking',
      sub: state?.online ? 'Band & location live.' : 'Phone location live · band not connected.',
      color: palette.green,
      soft: palette.greenSoft,
    };
  })();

  // ---- SIGN-IN / SERVER SETUP SCREEN ----
  if (!serverUrl || needsAuth) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: palette.canvas }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 18, paddingTop: 10 }}>
          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              onPress={() => { tapLight(); onSwitchRole(); }}
              style={{ minHeight: 40, paddingHorizontal: 13, flexDirection: 'row', alignItems: 'center', gap: 6 }}
            >
              <Ionicons name="swap-horizontal" size={16} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 13, fontWeight: '600' }}>Switch Role</Text>
            </TouchableOpacity>
          </LiquidGlass>

          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              onPress={() => { tapLight(); onToggleTheme(); }}
              style={{ minHeight: 40, paddingHorizontal: 13, flexDirection: 'row', alignItems: 'center', gap: 6 }}
            >
              <Ionicons name={isDark ? 'sunny' : 'moon'} size={16} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 13, fontWeight: '600' }}>{isDark ? 'Light' : 'Dark'}</Text>
            </TouchableOpacity>
          </LiquidGlass>
        </View>

        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ flexGrow: 1, justifyContent: 'center', padding: 20 }}>
          <View
            style={[
              palette.cardShadow,
              {
                width: '100%',
                maxWidth: 440,
                alignSelf: 'center',
                backgroundColor: palette.card,
                borderRadius: RADII.card,
                borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                borderColor: palette.separator,
                padding: 24,
                gap: 16,
              },
            ]}
          >
            <View style={{ width: 54, height: 54, borderRadius: 16, backgroundColor: palette.blue, alignItems: 'center', justifyContent: 'center' }}>
              <Ionicons name="shield-checkmark" size={28} color="#FFFFFF" accessibilityElementsHidden importantForAccessibility="no" />
            </View>
            <View style={{ gap: 4 }}>
              <Text accessibilityRole="header" style={{ color: palette.label, fontSize: 26, fontWeight: '700', letterSpacing: -0.5 }}>
                Guardian Sign In
              </Text>
              <Text style={{ color: palette.secondaryLabel, fontSize: 14, lineHeight: 20 }}>
                Enter the 4 digits after PG- shown in your PC window (or run `python tools/pathguide.py code`).
              </Text>
            </View>

            {(!serverUrl || editingServer) ? (
              <View style={{ gap: 10 }}>
                <Text style={{ color: palette.label, fontSize: 14, fontWeight: '600' }}>PC Server Address</Text>
                <TextInput
                  accessibilityLabel="PC Server Address"
                  value={urlDraft}
                  onChangeText={setUrlDraft}
                  autoCapitalize="none"
                  autoCorrect={false}
                  keyboardType="url"
                  placeholder="192.168.43.10:8787"
                  placeholderTextColor={palette.tertiaryLabel}
                  style={{
                    minHeight: 48,
                    borderRadius: RADII.input,
                    backgroundColor: palette.fill,
                    color: palette.label,
                    paddingHorizontal: 14,
                    fontSize: 16,
                  }}
                />
                <TouchableOpacity
                  activeOpacity={0.8}
                  onPress={applyServerUrl}
                  style={{ minHeight: 50, borderRadius: RADII.pill, backgroundColor: palette.blue, alignItems: 'center', justifyContent: 'center' }}
                >
                  <Text style={{ color: palette.onBlue, fontSize: 16, fontWeight: '700' }}>Save Server Address</Text>
                </TouchableOpacity>
              </View>
            ) : (
              <>
                {/* Split PG- | 1234 Numeric Input */}
                <View style={{ gap: 6 }}>
                  <Text style={{ color: palette.label, fontSize: 14, fontWeight: '600' }}>Sign-in code</Text>
                  <View
                    style={{
                      flexDirection: 'row',
                      alignItems: 'center',
                      minHeight: 56,
                      borderRadius: RADII.control,
                      backgroundColor: palette.fill,
                      overflow: 'hidden',
                    }}
                  >
                    <View
                      style={{
                        paddingHorizontal: 16,
                        alignSelf: 'stretch',
                        justifyContent: 'center',
                        borderRightWidth: StyleSheet.hairlineWidth,
                        borderRightColor: palette.separator,
                      }}
                    >
                      <Text style={{ color: palette.secondaryLabel, fontSize: 18, fontWeight: '700' }}>PG-</Text>
                    </View>
                    <TextInput
                      accessibilityLabel="4-digit sign-in code"
                      value={codeDigits}
                      onChangeText={t => setCodeDigits(t.replace(/\D/g, '').slice(0, 4))}
                      keyboardType="number-pad"
                      maxLength={8}
                      placeholder="1234"
                      placeholderTextColor={palette.tertiaryLabel}
                      returnKeyType="done"
                      onSubmitEditing={() => void submitCode()}
                      style={{
                        flex: 1,
                        paddingHorizontal: 16,
                        color: palette.label,
                        fontSize: 24,
                        fontWeight: '700',
                        letterSpacing: 6,
                        fontVariant: ['tabular-nums'],
                      }}
                    />
                  </View>
                </View>

                <TouchableOpacity
                  activeOpacity={0.8}
                  disabled={authBusy}
                  onPress={() => void submitCode()}
                  style={{
                    minHeight: 56,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.blue,
                    alignItems: 'center',
                    justifyContent: 'center',
                    opacity: authBusy ? 0.5 : 1,
                  }}
                >
                  <Text style={{ color: palette.onBlue, fontSize: 17, fontWeight: '700' }}>
                    {authBusy ? 'Connecting…' : 'Connect'}
                  </Text>
                </TouchableOpacity>

                <TouchableOpacity
                  activeOpacity={0.7}
                  onPress={() => { tapLight(); setEditingServer(true); }}
                  style={{ alignSelf: 'center', paddingVertical: 6 }}
                >
                  <Text style={{ color: palette.blue, fontSize: 13.5, fontWeight: '600' }}>
                    Server: {serverUrl.replace(/^http:\/\//, '')} · Edit
                  </Text>
                </TouchableOpacity>
              </>
            )}

            {!!authError && (
              <Text accessibilityRole="alert" style={{ color: palette.red, fontSize: 13.5, fontWeight: '600' }}>
                {authError}
              </Text>
            )}
          </View>
        </ScrollView>
      </SafeAreaView>
    );
  }

  // ---- FULL-BLEED NATIVE MAP-FIRST GUARDIAN SCREEN ----
  return (
    <View style={{ flex: 1, backgroundColor: palette.canvas }}>
      {/* Edge-to-Edge Native Map (Apple Maps on iOS, OpenStreetMap tiles on Android) */}
      {Platform.OS === 'web' ? (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 }}>
          <Text style={{ color: palette.secondaryLabel, textAlign: 'center' }}>
            Native map renders on iPhone (Apple Maps) and Android. On this PC, open http://127.0.0.1:8787/.
          </Text>
        </View>
      ) : (
        <MapView
          ref={mapRef}
          style={StyleSheet.absoluteFill}
          initialRegion={
            fix
              ? { latitude: fix.lat, longitude: fix.lon, latitudeDelta: 0.008, longitudeDelta: 0.008 }
              : DEFAULT_REGION
          }
          userInterfaceStyle={isDark ? 'dark' : 'light'}
          showsCompass={false}
          onPanDrag={() => setFollow(false)}
        >
          {Platform.OS === 'android' && (
            <UrlTile urlTemplate="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maximumZ={19} flipY={false} />
          )}

          {/* Familiar route corridor cells */}
          {routes.enabled && routes.cells.slice(0, 120).map(([lat, lon], idx) => (
            <Circle
              key={`c-${idx}`}
              center={{ latitude: lat, longitude: lon }}
              radius={Math.max(18, (routes.cell_m || 28) * 0.75)}
              fillColor={isDark ? 'rgba(10,132,255,0.22)' : 'rgba(0,122,255,0.16)'}
              strokeColor="transparent"
            />
          ))}

          {/* Frequent places */}
          {routes.places.map(pl => (
            <Marker
              key={pl.id}
              coordinate={{ latitude: pl.lat, longitude: pl.lon }}
              title={pl.label || `Frequent place (${pl.days} days)`}
              pinColor={palette.orange}
            />
          ))}

          {/* Wearer Pin */}
          {fix && (
            <Marker coordinate={{ latitude: fix.lat, longitude: fix.lon }} anchor={{ x: 0.5, y: 0.5 }}>
              <View style={{ width: 42, height: 42, alignItems: 'center', justifyContent: 'center' }}>
                <View
                  style={{
                    position: 'absolute',
                    width: 40,
                    height: 40,
                    borderRadius: 20,
                    backgroundColor: openSos ? palette.redSoft : stale ? palette.orangeSoft : palette.blueSoft,
                  }}
                />
                <View
                  style={{
                    width: 18,
                    height: 18,
                    borderRadius: 9,
                    backgroundColor: openSos ? palette.red : stale ? '#FFFFFF' : palette.blue,
                    borderWidth: 3,
                    borderColor: stale ? palette.orange : '#FFFFFF',
                  }}
                />
              </View>
            </Marker>
          )}
        </MapView>
      )}

      {/* Floating Top Liquid Glass Controls (Zero double headers) */}
      <View
        pointerEvents="box-none"
        style={{
          position: 'absolute',
          top: Math.max(insets.top, 12) + 6,
          left: 14,
          right: 14,
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
        }}
      >
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, flexShrink: 1 }}>
          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 7, paddingHorizontal: 14, minHeight: 42 }}>
              <View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: statusMeta.color }} />
              <Text style={{ color: palette.label, fontSize: 14, fontWeight: '700' }}>{statusMeta.label}</Text>
              {isMock && (
                <Text style={{ color: palette.secondaryLabel, fontSize: 12, fontWeight: '600' }}>· Simulated</Text>
              )}
            </View>
          </LiquidGlass>

          {reconnecting && (
            <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
              <View
                accessibilityRole="alert"
                style={{ flexDirection: 'row', alignItems: 'center', gap: 5, paddingHorizontal: 11, minHeight: 38 }}
              >
                <Ionicons name="sync" size={14} color={palette.orange} accessibilityElementsHidden importantForAccessibility="no" />
                <Text style={{ color: palette.orange, fontSize: 12.5, fontWeight: '700' }}>Reconnecting…</Text>
              </View>
            </LiquidGlass>
          )}
        </View>

        {state?.me?.admin && (
          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel="Open Admin"
              onPress={() => { tapLight(); setAdminOpen(true); }}
              style={{ minHeight: 42, paddingHorizontal: 14, flexDirection: 'row', alignItems: 'center', gap: 6 }}
            >
              <Ionicons name="options" size={18} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 14, fontWeight: '700' }}>Admin</Text>
            </TouchableOpacity>
          </LiquidGlass>
        )}
      </View>

      {/* Apple Maps-style Vertical Floating Map Controls (right edge) */}
      <View
        pointerEvents="box-none"
        style={{
          position: 'absolute',
          top: Math.max(insets.top, 12) + 62,
          right: 14,
        }}
      >
        <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={22}>
          <View style={{ alignItems: 'center' }}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel="Center map on wearer"
              onPress={() => {
                tapLight();
                setFollow(true);
                if (fix && mapRef.current) {
                  mapRef.current.animateToRegion({ latitude: fix.lat, longitude: fix.lon, latitudeDelta: 0.006, longitudeDelta: 0.006 }, 500);
                }
              }}
              style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}
            >
              <Ionicons name={follow ? 'locate' : 'locate-outline'} size={20} color={follow ? palette.blue : palette.label} accessibilityElementsHidden importantForAccessibility="no" />
            </TouchableOpacity>
            <View style={{ width: 26, height: StyleSheet.hairlineWidth, backgroundColor: palette.separator }} />
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel={alertsMuted ? 'Unmute alert sound' : 'Mute alert sound'}
              onPress={toggleAlertsMuted}
              style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}
            >
              <Ionicons
                name={alertsMuted ? 'notifications-off' : 'notifications'}
                size={19}
                color={alertsMuted ? palette.orange : palette.blue}
                accessibilityElementsHidden
                importantForAccessibility="no"
              />
            </TouchableOpacity>
            <View style={{ width: 26, height: StyleSheet.hairlineWidth, backgroundColor: palette.separator }} />
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel={`Switch to ${isDark ? 'light' : 'dark'} appearance`}
              onPress={() => { tapLight(); onToggleTheme(); }}
              style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}
            >
              <Ionicons name={isDark ? 'sunny' : 'moon'} size={19} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
            </TouchableOpacity>
          </View>
        </LiquidGlass>
      </View>

      {/* Apple HIG Bottom Sheet (Content Layer — clean elevated surface over map) */}
      <View
        style={[
          palette.glassShadow,
          {
            position: 'absolute',
            left: 10,
            right: 10,
            bottom: Math.max(insets.bottom, 10),
            maxHeight: sheetExpanded ? '72%' : openSos ? 350 : 290,
            backgroundColor: palette.card,
            borderRadius: 28,
            borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
            borderColor: palette.separator,
            overflow: 'hidden',
          },
        ]}
      >
        <TouchableOpacity
          activeOpacity={0.7}
          accessibilityRole="button"
          accessibilityLabel={sheetExpanded ? 'Collapse status sheet' : 'Expand alerts and actions'}
          onPress={() => { tapLight(); setSheetExpanded(v => !v); }}
          style={{ alignItems: 'center', paddingTop: 10, paddingBottom: 6 }}
        >
          <View style={{ width: 38, height: 5, borderRadius: 3, backgroundColor: palette.fillStrong }} />
        </TouchableOpacity>

        <ScrollView
          showsVerticalScrollIndicator={false}
          contentContainerStyle={{ paddingHorizontal: 18, paddingBottom: 18, gap: 12 }}
        >
          {/* Active SOS Block (always visible even when collapsed) */}
          {openSos && (
            <View
              style={{
                borderRadius: 18,
                backgroundColor: palette.redSoft,
                borderWidth: 1.5,
                borderColor: palette.red,
                padding: 14,
                gap: 10,
              }}
            >
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <Ionicons name="alert-circle" size={22} color={palette.red} accessibilityElementsHidden importantForAccessibility="no" />
                <Text accessibilityRole="alert" style={{ flex: 1, color: palette.red, fontSize: 17, fontWeight: '700' }}>
                  SOS — Wearer Needs Help
                </Text>
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  accessibilityLabel={sosSilencedForId === openSos.id ? 'Alarm silenced' : 'Silence SOS alarm'}
                  onPress={() => {
                    tapLight();
                    if (sosSilencedForId === openSos.id) {
                      setSosSilencedForId(null);
                    } else {
                      stopSosAlarm();
                      setSosSilencedForId(openSos.id);
                    }
                  }}
                  style={{
                    minHeight: 32,
                    paddingHorizontal: 10,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.card,
                    flexDirection: 'row',
                    alignItems: 'center',
                    gap: 4,
                  }}
                >
                  <Ionicons
                    name={sosSilencedForId === openSos.id ? 'volume-mute' : 'volume-high'}
                    size={14}
                    color={palette.red}
                    accessibilityElementsHidden
                    importantForAccessibility="no"
                  />
                  <Text style={{ color: palette.red, fontSize: 12, fontWeight: '700' }}>
                    {sosSilencedForId === openSos.id ? 'Silenced' : 'Silence'}
                  </Text>
                </TouchableOpacity>
              </View>
              <TouchableOpacity
                activeOpacity={0.8}
                disabled={ackBusy}
                onPress={() => void handleAck(openSos.id)}
                style={{
                  minHeight: 50,
                  borderRadius: RADII.pill,
                  backgroundColor: palette.red,
                  alignItems: 'center',
                  justifyContent: 'center',
                  opacity: ackBusy ? 0.5 : 1,
                }}
              >
                <Text style={{ color: '#FFFFFF', fontSize: 16, fontWeight: '700' }}>
                  {ackBusy ? 'Sending…' : 'I’m Responding'}
                </Text>
              </TouchableOpacity>
            </View>
          )}

          {/* Headline + Status */}
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
            <View style={{ flex: 1 }}>
              <Text style={{ color: palette.label, fontSize: 24, fontWeight: '700', letterSpacing: -0.5 }}>
                {statusMeta.headline}
              </Text>
              <Text style={{ color: palette.secondaryLabel, fontSize: 13.5, marginTop: 2 }}>{statusMeta.sub}</Text>
            </View>
            <TouchableOpacity
              activeOpacity={0.7}
              onPress={() => { tapLight(); setSheetExpanded(v => !v); }}
              style={{ width: 34, height: 34, borderRadius: 17, backgroundColor: palette.fill, alignItems: 'center', justifyContent: 'center' }}
            >
              <Ionicons name={sheetExpanded ? 'chevron-down' : 'chevron-up'} size={18} color={palette.secondaryLabel} accessibilityElementsHidden importantForAccessibility="no" />
            </TouchableOpacity>
          </View>

          {/* Inline Reconnect Notice (keeps last-known map pin intact during brief Wi-Fi drops) */}
          {reconnecting && (
            <View
              style={{
                borderRadius: RADII.input,
                backgroundColor: palette.orangeSoft,
                paddingHorizontal: 12,
                paddingVertical: 9,
                flexDirection: 'row',
                alignItems: 'center',
                gap: 8,
              }}
            >
              <Ionicons name="wifi-outline" size={16} color={palette.orange} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ flex: 1, color: palette.orange, fontSize: 12.5, fontWeight: '600' }}>
                Wi-Fi link interrupted — showing last known pin while reconnecting…
              </Text>
            </View>
          )}

          {/* Compact Facts Grid (single-line icons + labels; 2x2 wrap when both batteries report) */}
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <View style={{ flexGrow: 1, flexBasis: factCount >= 4 ? '46%' : '28%', borderRadius: RADII.input, backgroundColor: palette.fill, paddingHorizontal: 11, paddingVertical: 10 }}>
              <Text style={{ color: palette.secondaryLabel, fontSize: 11.5, fontWeight: '600' }} numberOfLines={1}>Updated</Text>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 4 }}>
                <Ionicons name="time-outline" size={15} color={palette.secondaryLabel} accessibilityElementsHidden importantForAccessibility="no" />
                <Text
                  numberOfLines={1}
                  adjustsFontSizeToFit
                  minimumFontScale={0.82}
                  style={{ flex: 1, color: palette.label, fontSize: 15, fontWeight: '700', fontVariant: ['tabular-nums'] }}
                >
                  {formatAge(fixAgeMs)}
                </Text>
              </View>
            </View>

            <View style={{ flexGrow: 1, flexBasis: factCount >= 4 ? '46%' : '28%', borderRadius: RADII.input, backgroundColor: palette.fill, paddingHorizontal: 11, paddingVertical: 10 }}>
              <Text style={{ color: palette.secondaryLabel, fontSize: 11.5, fontWeight: '600' }} numberOfLines={1}>Band link</Text>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 4 }}>
                <Ionicons
                  name={state?.online ? 'checkmark-circle' : 'cloud-offline-outline'}
                  size={15}
                  color={state?.online ? palette.green : palette.secondaryLabel}
                  accessibilityElementsHidden
                  importantForAccessibility="no"
                />
                <Text
                  numberOfLines={1}
                  adjustsFontSizeToFit
                  minimumFontScale={0.82}
                  style={{ flex: 1, color: state?.online ? palette.green : palette.secondaryLabel, fontSize: 15, fontWeight: '700' }}
                >
                  {state?.online ? 'Online' : 'Offline'}
                </Text>
              </View>
            </View>

            {state?.battery != null && (
              <View
                accessible
                accessibilityLabel={`Bodyband battery ${state.battery} percent`}
                style={{ flexGrow: 1, flexBasis: factCount >= 4 ? '46%' : '28%', borderRadius: RADII.input, backgroundColor: palette.fill, paddingHorizontal: 11, paddingVertical: 10 }}
              >
                <Text style={{ color: palette.secondaryLabel, fontSize: 11.5, fontWeight: '600' }} numberOfLines={1}>Bodyband</Text>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 4 }}>
                  <Ionicons
                    name={state.battery <= 20 ? 'battery-dead' : state.battery <= 60 ? 'battery-half' : 'battery-full'}
                    size={16}
                    color={state.battery <= 20 ? palette.red : palette.green}
                    accessibilityElementsHidden
                    importantForAccessibility="no"
                  />
                  <Text
                    numberOfLines={1}
                    adjustsFontSizeToFit
                    minimumFontScale={0.82}
                    style={{ flex: 1, color: state.battery <= 20 ? palette.red : palette.label, fontSize: 15, fontWeight: '700', fontVariant: ['tabular-nums'] }}
                  >
                    {state.battery}%
                  </Text>
                </View>
              </View>
            )}

            {phoneBattery != null && (
              <View
                accessible
                accessibilityLabel={`Wearer phone battery ${phoneBattery} percent${phoneCharging ? ', charging' : ''}`}
                style={{ flexGrow: 1, flexBasis: factCount >= 4 ? '46%' : '28%', borderRadius: RADII.input, backgroundColor: palette.fill, paddingHorizontal: 11, paddingVertical: 10 }}
              >
                <Text style={{ color: palette.secondaryLabel, fontSize: 11.5, fontWeight: '600' }} numberOfLines={1}>Wearer phone</Text>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 4 }}>
                  <Ionicons
                    name={phoneCharging ? 'battery-charging' : 'phone-portrait-outline'}
                    size={15}
                    color={phoneBattery <= 20 ? palette.red : phoneCharging ? palette.green : palette.blue}
                    accessibilityElementsHidden
                    importantForAccessibility="no"
                  />
                  <Text
                    numberOfLines={1}
                    adjustsFontSizeToFit
                    minimumFontScale={0.82}
                    style={{ flex: 1, color: phoneBattery <= 20 ? palette.red : palette.label, fontSize: 15, fontWeight: '700', fontVariant: ['tabular-nums'] }}
                  >
                    {phoneBattery}%
                  </Text>
                </View>
              </View>
            )}
          </View>

          {/* Expanded Alert Feed + Quick Demo Triggers + LAN Monitor + Account Actions */}
          {sheetExpanded && (
            <>
              {isMock && state?.me?.admin && (
                <View style={{ gap: 8, paddingTop: 2 }}>
                  <Text style={{ color: palette.secondaryLabel, fontSize: 12.5, fontWeight: '600' }}>Quick Demo Triggers</Text>
                  <View style={{ flexDirection: 'row', gap: 8 }}>
                    {(['sos', 'hazard', 'battery'] as const).map(what => (
                      <TouchableOpacity
                        key={what}
                        activeOpacity={0.75}
                        disabled={demoBusy}
                        onPress={() => void triggerQuickDemo(what)}
                        style={{
                          flex: 1,
                          minHeight: 40,
                          borderRadius: RADII.pill,
                          backgroundColor: what === 'sos' ? palette.redSoft : palette.fill,
                          alignItems: 'center',
                          justifyContent: 'center',
                          opacity: demoBusy ? 0.5 : 1,
                        }}
                      >
                        <Text style={{ color: what === 'sos' ? palette.red : palette.label, fontSize: 13, fontWeight: '700' }}>
                          {what === 'sos' ? 'Test SOS' : what === 'hazard' ? 'Obstacle' : 'Low Batt'}
                        </Text>
                      </TouchableOpacity>
                    ))}
                  </View>
                </View>
              )}

              <View style={{ gap: 8, paddingTop: 4 }}>
                <Text style={{ color: palette.secondaryLabel, fontSize: 12.5, fontWeight: '600' }}>Recent Alerts</Text>
                {events.length === 0 ? (
                  <Text style={{ color: palette.secondaryLabel, fontSize: 13.5 }}>No alerts yet.</Text>
                ) : (
                  events.slice(0, 10).map(ev => {
                    const info = eventSummary(ev);
                    const dotColor = info.severity === 'critical' ? palette.red : info.severity === 'warning' ? palette.orange : palette.green;
                    return (
                      <TouchableOpacity
                        key={ev.id}
                        activeOpacity={0.7}
                        disabled={ev.lat == null || ev.lon == null}
                        onPress={() => { if (ev.lat != null && ev.lon != null) panTo(ev.lat, ev.lon); }}
                        style={{
                          flexDirection: 'row',
                          alignItems: 'center',
                          gap: 10,
                          paddingVertical: 8,
                          borderTopWidth: StyleSheet.hairlineWidth,
                          borderTopColor: palette.separator,
                        }}
                      >
                        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: dotColor }} />
                        <Text style={{ flex: 1, color: palette.label, fontSize: 14, fontWeight: '500' }}>{info.title}</Text>
                        <Text style={{ color: palette.secondaryLabel, fontSize: 12, fontVariant: ['tabular-nums'] }}>
                          {formatAge(nowTick - ev.ts)}
                        </Text>
                      </TouchableOpacity>
                    );
                  })
                )}
              </View>

              {/* LAN Continuous Monitoring Controls (Zero cloud / Zero Telegram) */}
              <View style={{ borderRadius: RADII.input, backgroundColor: palette.fill, paddingHorizontal: 12, paddingVertical: 10, gap: 8 }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: palette.label, fontSize: 13, fontWeight: '700' }}>
                      {lanBackgroundServiceSupported ? 'LAN Lock-Screen Alerts' : 'Keep Screen Awake (LAN)'}
                    </Text>
                    <Text style={{ color: palette.secondaryLabel, fontSize: 11.5, marginTop: 1 }}>
                      {lanBackgroundServiceSupported
                        ? (lanBgActive ? 'Android LAN service active even while locked.' : 'Poll PC over Wi-Fi while screen is locked.')
                        : (keepAwake ? 'Screen stays awake so LAN alerts keep ringing.' : 'Keep phone awake on Wi-Fi so iOS does not pause alerts.')}
                    </Text>
                  </View>
                  <TouchableOpacity
                    activeOpacity={0.75}
                    accessibilityRole="button"
                    onPress={lanBackgroundServiceSupported ? () => void toggleLanBackgroundMonitor() : toggleKeepAwake}
                    style={{
                      minHeight: 34,
                      paddingHorizontal: 13,
                      borderRadius: RADII.pill,
                      backgroundColor: (lanBackgroundServiceSupported ? lanBgActive : keepAwake) ? palette.blue : palette.card,
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}
                  >
                    <Text
                      style={{
                        color: (lanBackgroundServiceSupported ? lanBgActive : keepAwake) ? palette.onBlue : palette.label,
                        fontSize: 12.5,
                        fontWeight: '700',
                      }}
                    >
                      {(lanBackgroundServiceSupported ? lanBgActive : keepAwake) ? 'On' : 'Off'}
                    </Text>
                  </TouchableOpacity>
                </View>

                <Text style={{ color: palette.secondaryLabel, fontSize: 11.5, lineHeight: 16 }}>
                  {notifPerm === 'denied'
                    ? 'OS notification banners are off in Settings — vibration and spoken alerts still work while open.'
                    : 'Local Wi-Fi (LAN) alerts need no cloud or Telegram. For off-Wi-Fi or locked iPhone push alerts, connect optional Telegram.'}
                </Text>
              </View>

              <View style={{ flexDirection: 'row', gap: 8, paddingTop: 2 }}>
                <TouchableOpacity
                  activeOpacity={0.75}
                  onPress={() => { tapLight(); onSwitchRole(); }}
                  style={{
                    flex: 1,
                    minHeight: 44,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.fill,
                    flexDirection: 'row',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 6,
                  }}
                >
                  <Ionicons name="swap-horizontal" size={16} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.label, fontSize: 13.5, fontWeight: '600' }}>Switch Role</Text>
                </TouchableOpacity>
                {!state?.me?.open && !state?.me?.local && (
                  <TouchableOpacity
                    activeOpacity={0.75}
                    onPress={() => void handleSignOut()}
                    style={{
                      minHeight: 44,
                      paddingHorizontal: 16,
                      borderRadius: RADII.pill,
                      backgroundColor: palette.redSoft,
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}
                  >
                    <Text style={{ color: palette.red, fontSize: 13.5, fontWeight: '700' }}>Sign Out</Text>
                  </TouchableOpacity>
                )}
              </View>
            </>
          )}
        </ScrollView>
      </View>

      <GuardianAdminModal
        visible={adminOpen}
        isDark={isDark}
        serverUrl={serverUrl}
        token={token}
        places={routes.places}
        onRefreshParent={() => void pollOnce(serverUrl, token)}
        onClose={() => setAdminOpen(false)}
      />
    </View>
  );
}
