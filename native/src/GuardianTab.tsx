import React, { useEffect, useRef, useState } from 'react';
import { Platform, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { WebView } from 'react-native-webview';
import AsyncStorage from '@react-native-async-storage/async-storage';
import Ionicons from '@expo/vector-icons/Ionicons';
import { LiquidGlass } from './AppleUI';
import { tapLight } from './haptics';
import { deriveGuardianAddress, guardianAddress } from './relay';
import { applePalette, RADII } from './theme';
import { themeSyncScript } from './webview-theme';

interface GuardianTabProps {
  relayInput: string;
  autoGuardianUrl?: string | null;
  isDark: boolean;
  reduceTransparency?: boolean;
}

const STORAGE_KEY = 'pathguide.guardianUrl';

export function GuardianTab({ relayInput, autoGuardianUrl, isDark, reduceTransparency = false }: GuardianTabProps) {
  const webRef = useRef<WebView<{}> | null>(null);
  const [draft, setDraft] = useState(() => autoGuardianUrl ?? '');
  const [activeUrl, setActiveUrl] = useState(() => autoGuardianUrl ?? '');
  const [editing, setEditing] = useState(false);
  const [urlError, setUrlError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(false);
  const palette = applePalette(isDark);

  useEffect(() => {
    if (autoGuardianUrl) return;
    let mounted = true;
    void AsyncStorage.getItem(STORAGE_KEY).then(saved => {
      if (!mounted) return;
      if (saved) {
        setDraft(saved);
        setActiveUrl(saved);
        return;
      }
      if (relayInput.trim()) {
        try {
          const derived = deriveGuardianAddress(relayInput);
          setDraft(derived);
          setActiveUrl(derived);
        } catch {
          setEditing(true);
        }
      } else {
        setEditing(true);
      }
    }).catch(() => { if (mounted) setEditing(true); });
    return () => { mounted = false; };
  }, [autoGuardianUrl]);

  useEffect(() => {
    if (activeUrl || !relayInput.trim()) return;
    try {
      const derived = deriveGuardianAddress(relayInput);
      setDraft(derived);
      setActiveUrl(derived);
      setEditing(false);
      setUrlError('');
    } catch {
      // Wait for user to enter a valid PC IPv4 address.
    }
  }, [relayInput, activeUrl]);

  useEffect(() => {
    if (Platform.OS === 'web' || !activeUrl) return;
    webRef.current?.injectJavaScript(themeSyncScript(isDark ? 'dark' : 'light'));
  }, [isDark, activeUrl]);

  function applyUrl() {
    tapLight();
    setUrlError('');
    setLoadError('');
    try {
      const normalized = guardianAddress(draft);
      setDraft(normalized);
      setActiveUrl(normalized);
      setEditing(false);
      void AsyncStorage.setItem(STORAGE_KEY, normalized).catch(() => {});
    } catch (e) {
      setUrlError(e instanceof Error ? e.message : 'Enter a valid local PC IPv4 address.');
    }
  }

  function syncFromRelay() {
    tapLight();
    setUrlError('');
    setLoadError('');
    try {
      const derived = deriveGuardianAddress(relayInput);
      setDraft(derived);
      setActiveUrl(derived);
      setEditing(false);
      void AsyncStorage.setItem(STORAGE_KEY, derived).catch(() => {});
    } catch {
      setUrlError('Enter a valid PC relay address on the Wearer tab first, or type the PC IP below.');
    }
  }

  return (
    <View style={{ flex: 1, backgroundColor: palette.canvas }}>
      {/* Apple HIG Liquid Glass Floating Control Strip */}
      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          paddingHorizontal: 16,
          paddingTop: 8,
          paddingBottom: 10,
        }}
      >
        <View style={{ flex: 1 }}>
          <Text style={{ color: palette.label, fontSize: 28, fontWeight: '700', letterSpacing: -0.5 }} numberOfLines={1}>
            Guardian
          </Text>
          <Text style={{ color: palette.secondaryLabel, fontSize: 12.5, fontVariant: ['tabular-nums'] }} numberOfLines={1}>
            {activeUrl ? (loading ? 'Loading…' : activeUrl.replace(/^http:\/\//, '')) : 'Set PC IP (port 8787)'}
          </Text>
        </View>

        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          {!!activeUrl && Platform.OS !== 'web' && (
            <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
              <TouchableOpacity
                activeOpacity={0.7}
                accessibilityRole="button"
                accessibilityLabel="Reload Guardian web view"
                onPress={() => { tapLight(); setLoadError(''); webRef.current?.reload(); }}
                style={{
                  width: 42,
                  height: 42,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <Ionicons name="refresh" size={19} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
              </TouchableOpacity>
            </LiquidGlass>
          )}
          <LiquidGlass palette={palette} reduceTransparency={reduceTransparency} borderRadius={RADII.pill}>
            <TouchableOpacity
              activeOpacity={0.7}
              accessibilityRole="button"
              accessibilityLabel={editing ? 'Close address editor' : 'Edit Guardian server address'}
              onPress={() => { tapLight(); setEditing(v => !v); }}
              style={{
                minHeight: 42,
                paddingHorizontal: 14,
                flexDirection: 'row',
                alignItems: 'center',
                gap: 6,
              }}
            >
              <Ionicons
                name={editing ? 'close' : 'globe-outline'}
                size={17}
                color={editing ? palette.blue : palette.label}
                accessibilityElementsHidden
                importantForAccessibility="no"
              />
              <Text style={{ color: editing ? palette.blue : palette.label, fontSize: 13.5, fontWeight: '600' }}>
                {editing ? 'Done' : 'Server'}
              </Text>
            </TouchableOpacity>
          </LiquidGlass>
        </View>
      </View>

      {/* Inset Grouped Address Editor Card */}
      {editing && (
        <View style={{ paddingHorizontal: 16, paddingBottom: 12 }}>
          <View
            style={[
              palette.cardShadow,
              {
                backgroundColor: palette.card,
                borderRadius: RADII.card,
                borderWidth: isDark ? StyleSheet.hairlineWidth : 0,
                borderColor: palette.separator,
                padding: 16,
                gap: 12,
              },
            ]}
          >
            <Text style={{ color: palette.label, fontSize: 15, fontWeight: '700' }}>PC Guardian Server</Text>
            <TextInput
              accessibilityLabel="PC Guardian web app address"
              value={draft}
              onChangeText={setDraft}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              placeholder="192.168.43.10:8787"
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
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
              <TouchableOpacity
                activeOpacity={0.8}
                accessibilityRole="button"
                onPress={applyUrl}
                style={{
                  minHeight: 44,
                  borderRadius: RADII.pill,
                  backgroundColor: palette.blue,
                  paddingHorizontal: 18,
                  flexDirection: 'row',
                  alignItems: 'center',
                  gap: 6,
                }}
              >
                <Ionicons name="open-outline" size={16} color={palette.onBlue} accessibilityElementsHidden importantForAccessibility="no" />
                <Text style={{ color: palette.onBlue, fontSize: 14, fontWeight: '700' }}>Connect</Text>
              </TouchableOpacity>
              {!!relayInput.trim() && (
                <TouchableOpacity
                  activeOpacity={0.75}
                  accessibilityRole="button"
                  onPress={syncFromRelay}
                  style={{
                    minHeight: 44,
                    borderRadius: RADII.pill,
                    backgroundColor: palette.fill,
                    paddingHorizontal: 14,
                    flexDirection: 'row',
                    alignItems: 'center',
                    gap: 6,
                  }}
                >
                  <Ionicons name="sync" size={15} color={palette.label} accessibilityElementsHidden importantForAccessibility="no" />
                  <Text style={{ color: palette.label, fontSize: 14, fontWeight: '600' }}>Use PC Relay IP</Text>
                </TouchableOpacity>
              )}
            </View>
            {!!urlError && (
              <Text accessibilityRole="alert" style={{ color: palette.red, fontSize: 13, fontWeight: '600' }}>
                {urlError}
              </Text>
            )}
            <Text style={{ color: palette.secondaryLabel, fontSize: 12.5 }}>
              Local Wi-Fi only (port 8787). Sign in with the PG-XXXX code from the PC window.
            </Text>
          </View>
        </View>
      )}

      {/* Embedded Guardian WebView (framed cleanly with top concentric corner radius) */}
      {Platform.OS === 'web' ? (
        <ScrollView contentContainerStyle={{ padding: 18 }}>
          <View
            style={[
              palette.cardShadow,
              {
                backgroundColor: palette.card,
                borderRadius: RADII.card,
                padding: 20,
                gap: 10,
              },
            ]}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
              <Ionicons name="desktop-outline" size={22} color={palette.orange} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 17, fontWeight: '700' }}>Browser Preview</Text>
            </View>
            <Text style={{ color: palette.secondaryLabel, fontSize: 14, lineHeight: 20 }}>
              On this PC, open http://127.0.0.1:8787/ directly. On iPhone or Android, this tab embeds the live Guardian map, alerts and Admin panel automatically.
            </Text>
          </View>
        </ScrollView>
      ) : !activeUrl ? (
        <ScrollView contentContainerStyle={{ padding: 18 }}>
          <View
            style={[
              palette.cardShadow,
              {
                backgroundColor: palette.card,
                borderRadius: RADII.card,
                padding: 20,
                gap: 10,
              },
            ]}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
              <Ionicons name="wifi" size={22} color={palette.blue} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.label, fontSize: 17, fontWeight: '700' }}>Connect to Guardian Server</Text>
            </View>
            <Text style={{ color: palette.secondaryLabel, fontSize: 14, lineHeight: 20 }}>
              Tap Server above and enter your PC’s local IPv4 address (port 8787) to open the live map, SOS alerts, familiar routes and Admin controls.
            </Text>
          </View>
        </ScrollView>
      ) : loadError ? (
        <ScrollView contentContainerStyle={{ padding: 18 }}>
          <View
            style={[
              palette.cardShadow,
              {
                backgroundColor: palette.card,
                borderRadius: RADII.card,
                borderWidth: 1.5,
                borderColor: palette.red,
                padding: 20,
                gap: 12,
              },
            ]}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
              <Ionicons name="cloud-offline" size={24} color={palette.red} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ flex: 1, color: palette.red, fontSize: 17, fontWeight: '700' }}>
                Cannot reach {activeUrl.replace(/^http:\/\//, '')}
              </Text>
            </View>
            <Text style={{ color: palette.secondaryLabel, fontSize: 13.5, lineHeight: 19 }}>{loadError}</Text>
            <Text style={{ color: palette.label, fontSize: 13.5, lineHeight: 19 }}>
              Check that your phone and PC share the same Wi-Fi, `python tools/pathguide.py start --native` is running, and Windows Firewall allows port 8787 on Private networks.
            </Text>
            <TouchableOpacity
              activeOpacity={0.8}
              accessibilityRole="button"
              onPress={() => { tapLight(); setLoadError(''); webRef.current?.reload(); }}
              style={{
                minHeight: 48,
                borderRadius: RADII.pill,
                backgroundColor: palette.blue,
                flexDirection: 'row',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 8,
              }}
            >
              <Ionicons name="refresh" size={18} color={palette.onBlue} accessibilityElementsHidden importantForAccessibility="no" />
              <Text style={{ color: palette.onBlue, fontSize: 15, fontWeight: '700' }}>Try Again</Text>
            </TouchableOpacity>
          </View>
        </ScrollView>
      ) : (
        <View
          style={{
            flex: 1,
            marginHorizontal: 10,
            borderRadius: RADII.card,
            overflow: 'hidden',
            borderWidth: StyleSheet.hairlineWidth,
            borderColor: palette.separator,
            backgroundColor: palette.card,
          }}
        >
          <WebView<{}>
            ref={webRef}
            source={{ uri: activeUrl }}
            originWhitelist={['http://*']}
            javaScriptEnabled
            domStorageEnabled
            injectedJavaScriptBeforeContentLoaded={themeSyncScript(isDark ? 'dark' : 'light')}
            onLoadStart={() => { setLoading(true); setLoadError(''); }}
            onLoadEnd={() => {
              setLoading(false);
              webRef.current?.injectJavaScript(themeSyncScript(isDark ? 'dark' : 'light'));
            }}
            onError={ev => {
              setLoading(false);
              setLoadError(ev.nativeEvent.description || 'Connection failed.');
            }}
            style={{ flex: 1, backgroundColor: palette.canvas }}
          />
        </View>
      )}
    </View>
  );
}
