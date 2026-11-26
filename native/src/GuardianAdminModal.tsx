import React, { useEffect, useState } from 'react';
import { Modal, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import { GroupedRow, GroupedSection, Hairline } from './AppleUI';
import {
  type AdminOverview,
  adminNewPairCode,
  adminRevokePhone,
  adminRevokeWearer,
  adminRoutesAction,
  adminSetSettings,
  adminTestEvent,
  adminWearerCode,
  fetchAdminOverview,
  type GuardianPlace,
  labelFrequentPlace,
} from './guardian-api';
import { tapLight, tapMedium, tapSuccess, tapWarning } from './haptics';
import { applePalette, RADII } from './theme';

type AdminTab = 'setup' | 'caregivers' | 'device';

interface GuardianAdminModalProps {
  visible: boolean;
  isDark: boolean;
  serverUrl: string;
  token: string;
  places: GuardianPlace[];
  onRefreshParent: () => void;
  onClose: () => void;
}

export function GuardianAdminModal({
  visible,
  isDark,
  serverUrl,
  token,
  places,
  onRefreshParent,
  onClose,
}: GuardianAdminModalProps) {
  const palette = applePalette(isDark);
  const [tab, setTab] = useState<AdminTab>('setup');
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [wearerCode, setWearerCode] = useState('');
  const [pairCode, setPairCode] = useState('');
  const [offlineDraft, setOfflineDraft] = useState('90');
  const [confirmDeleteRoutes, setConfirmDeleteRoutes] = useState(false);
  const [placeDrafts, setPlaceDrafts] = useState<Record<string, string>>({});

  async function reload() {
    if (!serverUrl) return;
    setError('');
    try {
      const data = await fetchAdminOverview(serverUrl, token);
      setOverview(data);
      setOfflineDraft(String(data.settings.offline_after_sec));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load Admin overview.');
    }
  }

  useEffect(() => {
    if (!visible) return;
    setNotice('');
    setError('');
    setWearerCode('');
    setPairCode('');
    setConfirmDeleteRoutes(false);
    const drafts: Record<string, string> = {};
    for (const p of places) drafts[p.id] = p.label ?? '';
    setPlaceDrafts(drafts);
    void reload();
  }, [visible, serverUrl, token]);

  async function runAction(fn: () => Promise<void>, okMessage: string) {
    if (busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await fn();
      tapSuccess();
      setNotice(okMessage);
      await reload();
      onRefreshParent();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: palette.canvas }}>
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
            paddingBottom: 12,
          }}
        >
          <Text style={{ color: palette.label, fontSize: 22, fontWeight: '700', letterSpacing: -0.4 }}>Admin</Text>
          <TouchableOpacity
            activeOpacity={0.7}
            accessibilityRole="button"
            accessibilityLabel="Close Admin"
            onPress={() => { tapLight(); onClose(); }}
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

        {/* iOS Segmented Control */}
        <View style={{ paddingHorizontal: 18, paddingBottom: 12 }}>
          <View
            style={{
              flexDirection: 'row',
              padding: 3,
              borderRadius: 12,
              backgroundColor: palette.fill,
            }}
          >
            {(['setup', 'caregivers', 'device'] as const).map(key => {
              const active = tab === key;
              const label = key === 'setup' ? 'Setup' : key === 'caregivers' ? 'Caregivers' : 'Device';
              return (
                <TouchableOpacity
                  key={key}
                  activeOpacity={0.75}
                  accessibilityRole="tab"
                  accessibilityState={{ selected: active }}
                  onPress={() => { tapLight(); setTab(key); }}
                  style={{
                    flex: 1,
                    minHeight: 36,
                    borderRadius: 9,
                    backgroundColor: active ? palette.card : 'transparent',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Text style={{ color: palette.label, fontSize: 13.5, fontWeight: active ? '700' : '600' }}>
                    {label}
                  </Text>
                </TouchableOpacity>
              );
            })}
          </View>
        </View>

        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 18, paddingBottom: 40 }}>
          <View style={{ width: '100%', maxWidth: 540, alignSelf: 'center', gap: 18 }}>
            {!!notice && (
              <View style={{ borderRadius: RADII.control, backgroundColor: palette.greenSoft, padding: 13, flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <Ionicons name="checkmark-circle" size={18} color={palette.green} accessibilityElementsHidden importantForAccessibility="no" />
                <Text style={{ flex: 1, color: palette.green, fontSize: 13.5, fontWeight: '600' }}>{notice}</Text>
              </View>
            )}
            {!!error && (
              <View style={{ borderRadius: RADII.control, backgroundColor: palette.redSoft, padding: 13, flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <Ionicons name="alert-circle" size={18} color={palette.red} accessibilityElementsHidden importantForAccessibility="no" />
                <Text style={{ flex: 1, color: palette.red, fontSize: 13.5, fontWeight: '600' }}>{error}</Text>
              </View>
            )}

            {!overview ? (
              <View style={{ padding: 24, alignItems: 'center' }}>
                <Text style={{ color: palette.secondaryLabel, fontSize: 14 }}>Loading Admin settings…</Text>
              </View>
            ) : tab === 'setup' ? (
              <>
                <GroupedSection palette={palette} title="System Checklist">
                  {overview.checks.map((c, idx) => (
                    <React.Fragment key={c.id}>
                      {idx > 0 && <Hairline palette={palette} />}
                      <GroupedRow
                        palette={palette}
                        icon={c.state === 'ok' ? 'checkmark' : c.state === 'warn' ? 'warning' : 'ellipse-outline'}
                        iconBg={c.state === 'ok' ? palette.green : c.state === 'warn' ? palette.orange : '#8E8E93'}
                        title={c.label}
                        subtitle={c.detail}
                      />
                    </React.Fragment>
                  ))}
                </GroupedSection>
                <GroupedSection
                  palette={palette}
                  title="Phone Alert Scope"
                  footer="Sound, vibration and OS notification banners work while Guardian is open on Wi-Fi. For locked-screen or off-Wi-Fi caregiver push alerts, connect optional Telegram (python tools/pathguide.py setup --telegram)."
                >
                  <GroupedRow
                    palette={palette}
                    icon="notifications"
                    iconBg={palette.blue}
                    title="Foreground SOS & Safety Alerts"
                    subtitle="Local banner, vibration and spoken alarm while app is open"
                  />
                </GroupedSection>
              </>
            ) : tab === 'caregivers' ? (
              <>
                <GroupedSection palette={palette} title="Wearer’s Phone">
                  <GroupedRow
                    palette={palette}
                    icon="accessibility"
                    iconBg={overview.wearer.paired ? palette.green : palette.indigo}
                    title={overview.wearer.paired ? `Paired (${overview.wearer.name ?? 'Wearer'})` : 'Not paired yet'}
                    subtitle={overview.wearer.sharing ? 'Sharing live GPS now' : 'Use a 6-digit code in Wearer Setup'}
                  />
                  {overview.me.owner && (
                    <>
                      <Hairline palette={palette} />
                      <View style={{ padding: 14, gap: 10 }}>
                        {!!wearerCode && (
                          <View style={{ borderRadius: RADII.input, backgroundColor: palette.blueSoft, padding: 14, alignItems: 'center', gap: 4 }}>
                            <Text style={{ color: palette.blue, fontSize: 12, fontWeight: '700' }}>6-DIGIT WEARER CODE (10 MIN)</Text>
                            <Text style={{ color: palette.label, fontSize: 30, fontWeight: '700', letterSpacing: 6, fontVariant: ['tabular-nums'] }}>
                              {wearerCode}
                            </Text>
                          </View>
                        )}
                        <View style={{ flexDirection: 'row', gap: 8 }}>
                          <TouchableOpacity
                            activeOpacity={0.8}
                            disabled={busy}
                            onPress={() => void runAction(async () => {
                              const res = await adminWearerCode(serverUrl, token);
                              setWearerCode(res.code);
                            }, 'Created a 6-digit wearer code.')}
                            style={{
                              flex: 1,
                              minHeight: 46,
                              borderRadius: RADII.pill,
                              backgroundColor: palette.blue,
                              alignItems: 'center',
                              justifyContent: 'center',
                              opacity: busy ? 0.5 : 1,
                            }}
                          >
                            <Text style={{ color: palette.onBlue, fontSize: 14, fontWeight: '700' }}>Make Wearer Code</Text>
                          </TouchableOpacity>
                          {overview.wearer.paired && (
                            <TouchableOpacity
                              activeOpacity={0.75}
                              disabled={busy}
                              onPress={() => void runAction(async () => {
                                await adminRevokeWearer(serverUrl, token);
                                setWearerCode('');
                              }, 'Wearer phone removed.')}
                              style={{
                                minHeight: 46,
                                paddingHorizontal: 16,
                                borderRadius: RADII.pill,
                                backgroundColor: palette.redSoft,
                                alignItems: 'center',
                                justifyContent: 'center',
                                opacity: busy ? 0.5 : 1,
                              }}
                            >
                              <Text style={{ color: palette.red, fontSize: 14, fontWeight: '700' }}>Remove</Text>
                            </TouchableOpacity>
                          )}
                        </View>
                      </View>
                    </>
                  )}
                </GroupedSection>

                <GroupedSection palette={palette} title="Signed-In Guardian Phones">
                  {overview.phones.length === 0 ? (
                    <View style={{ padding: 16 }}>
                      <Text style={{ color: palette.secondaryLabel, fontSize: 14 }}>No signed-in phones yet.</Text>
                    </View>
                  ) : (
                    overview.phones.map((p, idx) => (
                      <React.Fragment key={p.id}>
                        {idx > 0 && <Hairline palette={palette} />}
                        <GroupedRow
                          palette={palette}
                          icon="phone-portrait"
                          iconBg={p.current ? palette.blue : '#8E8E93'}
                          title={p.current ? `${p.name} (This phone)` : p.name}
                          subtitle={`${p.role}${p.last_seen_ago != null ? ` · active ${p.last_seen_ago}s ago` : ''}`}
                          trailing={
                            !p.current ? (
                              <TouchableOpacity
                                activeOpacity={0.75}
                                disabled={busy}
                                onPress={() => void runAction(() => adminRevokePhone(serverUrl, token, p.id).then(() => {}), `Signed out ${p.name}.`)}
                                style={{ paddingHorizontal: 12, paddingVertical: 6, borderRadius: RADII.pill, backgroundColor: palette.redSoft }}
                              >
                                <Text style={{ color: palette.red, fontSize: 12.5, fontWeight: '700' }}>Sign out</Text>
                              </TouchableOpacity>
                            ) : undefined
                          }
                        />
                      </React.Fragment>
                    ))
                  )}
                </GroupedSection>

                {overview.me.owner && (
                  <GroupedSection palette={palette} title="Telegram Caregiver Pair Code">
                    <View style={{ padding: 14, gap: 10 }}>
                      {!!pairCode && (
                        <View style={{ borderRadius: RADII.input, backgroundColor: palette.fill, padding: 12, alignItems: 'center' }}>
                          <Text style={{ color: palette.label, fontSize: 26, fontWeight: '700', letterSpacing: 5, fontVariant: ['tabular-nums'] }}>
                            {pairCode}
                          </Text>
                        </View>
                      )}
                      <TouchableOpacity
                        activeOpacity={0.8}
                        disabled={busy}
                        onPress={() => void runAction(async () => {
                          const res = await adminNewPairCode(serverUrl, token);
                          setPairCode(res.code);
                        }, 'Generated a new pair code.')}
                        style={{
                          minHeight: 46,
                          borderRadius: RADII.pill,
                          backgroundColor: palette.fill,
                          alignItems: 'center',
                          justifyContent: 'center',
                        }}
                      >
                        <Text style={{ color: palette.label, fontSize: 14, fontWeight: '700' }}>Generate New Pair Code</Text>
                      </TouchableOpacity>
                    </View>
                  </GroupedSection>
                )}
              </>
            ) : (
              <>
                <GroupedSection palette={palette} title="Simulated Wearer & Test Alerts">
                  <GroupedRow
                    palette={palette}
                    icon="flask"
                    iconBg={overview.settings.accept_mock_events ? palette.orange : '#8E8E93'}
                    title="Accept Simulated Wearer"
                    subtitle={overview.settings.accept_mock_events ? 'On · demo buttons enabled' : 'Off · real device events only'}
                    onPress={() => void runAction(
                      () => adminSetSettings(serverUrl, token, { accept_mock_events: !overview.settings.accept_mock_events }).then(() => {}),
                      `Simulated wearer ${overview.settings.accept_mock_events ? 'turned off' : 'turned on'}.`,
                    )}
                    trailing={
                      <View
                        style={{
                          paddingHorizontal: 12,
                          paddingVertical: 5,
                          borderRadius: RADII.pill,
                          backgroundColor: overview.settings.accept_mock_events ? palette.orangeSoft : palette.fill,
                        }}
                      >
                        <Text style={{ color: overview.settings.accept_mock_events ? palette.orange : palette.secondaryLabel, fontSize: 13, fontWeight: '700' }}>
                          {overview.settings.accept_mock_events ? 'On' : 'Off'}
                        </Text>
                      </View>
                    }
                  />
                  {overview.settings.accept_mock_events && (
                    <>
                      <Hairline palette={palette} />
                      <View style={{ flexDirection: 'row', gap: 8, padding: 14 }}>
                        {(['sos', 'hazard', 'battery'] as const).map(what => (
                          <TouchableOpacity
                            key={what}
                            activeOpacity={0.75}
                            disabled={busy}
                            onPress={() => {
                              tapMedium();
                              void runAction(() => adminTestEvent(serverUrl, token, what).then(() => {}), `Triggered test ${what}.`);
                            }}
                            style={{
                              flex: 1,
                              minHeight: 44,
                              borderRadius: RADII.pill,
                              backgroundColor: what === 'sos' ? palette.redSoft : palette.fill,
                              alignItems: 'center',
                              justifyContent: 'center',
                            }}
                          >
                            <Text style={{ color: what === 'sos' ? palette.red : palette.label, fontSize: 13, fontWeight: '700' }}>
                              {what === 'sos' ? 'Test SOS' : what === 'hazard' ? 'Obstacle' : 'Battery'}
                            </Text>
                          </TouchableOpacity>
                        ))}
                      </View>
                    </>
                  )}
                </GroupedSection>

                <GroupedSection palette={palette} title="Offline Warning Timeout">
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, padding: 14 }}>
                    <TextInput
                      accessibilityLabel="Offline timeout in seconds"
                      value={offlineDraft}
                      onChangeText={t => setOfflineDraft(t.replace(/\D/g, '').slice(0, 4))}
                      keyboardType="number-pad"
                      style={{
                        width: 96,
                        minHeight: 44,
                        borderRadius: RADII.input,
                        backgroundColor: palette.fill,
                        color: palette.label,
                        textAlign: 'center',
                        fontSize: 16,
                        fontWeight: '700',
                        fontVariant: ['tabular-nums'],
                      }}
                    />
                    <Text style={{ flex: 1, color: palette.secondaryLabel, fontSize: 13 }}>seconds (30–3600)</Text>
                    <TouchableOpacity
                      activeOpacity={0.8}
                      disabled={busy}
                      onPress={() => {
                        const sec = Number(offlineDraft);
                        if (!Number.isInteger(sec) || sec < 30 || sec > 3600) {
                          setError('Enter a whole number from 30 to 3600 seconds.');
                          return;
                        }
                        void runAction(() => adminSetSettings(serverUrl, token, { offline_after_sec: sec }).then(() => {}), `Offline timeout set to ${sec}s.`);
                      }}
                      style={{
                        minHeight: 44,
                        paddingHorizontal: 18,
                        borderRadius: RADII.pill,
                        backgroundColor: palette.blue,
                        alignItems: 'center',
                        justifyContent: 'center',
                      }}
                    >
                      <Text style={{ color: palette.onBlue, fontSize: 14, fontWeight: '700' }}>Save</Text>
                    </TouchableOpacity>
                  </View>
                </GroupedSection>

                <GroupedSection palette={palette} title="Familiar Routes">
                  <GroupedRow
                    palette={palette}
                    icon="trail-sign"
                    iconBg={overview.routes.enabled ? palette.blue : '#8E8E93'}
                    title="Route Learning"
                    subtitle={`${overview.routes.walks} walk(s) · ${overview.routes.places} place(s) · consent ${overview.routes.consent ? 'yes' : 'pending'}`}
                    onPress={overview.me.owner ? () => void runAction(
                      () => adminRoutesAction(serverUrl, token, 'settings', { enabled: !overview.routes.enabled }).then(() => {}),
                      `Route learning ${overview.routes.enabled ? 'turned off' : 'turned on'}.`,
                    ) : undefined}
                    trailing={
                      <View style={{ paddingHorizontal: 12, paddingVertical: 5, borderRadius: RADII.pill, backgroundColor: overview.routes.enabled ? palette.blueSoft : palette.fill }}>
                        <Text style={{ color: overview.routes.enabled ? palette.blue : palette.secondaryLabel, fontSize: 13, fontWeight: '700' }}>
                          {overview.routes.enabled ? 'On' : 'Off'}
                        </Text>
                      </View>
                    }
                  />
                  {overview.me.owner && (
                    <>
                      <Hairline palette={palette} />
                      <View style={{ flexDirection: 'row', gap: 8, padding: 14 }}>
                        <TouchableOpacity
                          activeOpacity={0.75}
                          disabled={busy || !overview.routes.enabled}
                          onPress={() => void runAction(() => adminRoutesAction(serverUrl, token, 'sample').then(() => {}), 'Loaded sample walks on the map.')}
                          style={{
                            flex: 1,
                            minHeight: 44,
                            borderRadius: RADII.pill,
                            backgroundColor: palette.blueSoft,
                            alignItems: 'center',
                            justifyContent: 'center',
                            opacity: busy || !overview.routes.enabled ? 0.45 : 1,
                          }}
                        >
                          <Text style={{ color: palette.blue, fontSize: 13.5, fontWeight: '700' }}>Load Sample Walks</Text>
                        </TouchableOpacity>
                        <TouchableOpacity
                          activeOpacity={0.75}
                          disabled={busy}
                          onPress={() => {
                            if (!confirmDeleteRoutes) {
                              tapWarning();
                              setConfirmDeleteRoutes(true);
                              return;
                            }
                            setConfirmDeleteRoutes(false);
                            void runAction(() => adminRoutesAction(serverUrl, token, 'delete').then(() => {}), 'Deleted all route data.');
                          }}
                          style={{
                            minHeight: 44,
                            paddingHorizontal: 14,
                            borderRadius: RADII.pill,
                            backgroundColor: confirmDeleteRoutes ? palette.red : palette.redSoft,
                            alignItems: 'center',
                            justifyContent: 'center',
                          }}
                        >
                          <Text style={{ color: confirmDeleteRoutes ? '#FFFFFF' : palette.red, fontSize: 13.5, fontWeight: '700' }}>
                            {confirmDeleteRoutes ? 'Confirm Delete' : 'Delete Routes'}
                          </Text>
                        </TouchableOpacity>
                      </View>
                    </>
                  )}
                  {places.length > 0 && (
                    <>
                      <Hairline palette={palette} />
                      <View style={{ padding: 14, gap: 10 }}>
                        <Text style={{ color: palette.secondaryLabel, fontSize: 12.5, fontWeight: '600' }}>Frequent Places</Text>
                        {places.map(pl => (
                          <View key={pl.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                            <TextInput
                              value={placeDrafts[pl.id] ?? ''}
                              onChangeText={t => setPlaceDrafts(prev => ({ ...prev, [pl.id]: t }))}
                              placeholder={`Place (${pl.days} days)`}
                              placeholderTextColor={palette.tertiaryLabel}
                              style={{
                                flex: 1,
                                minHeight: 42,
                                borderRadius: RADII.input,
                                backgroundColor: palette.fill,
                                color: palette.label,
                                paddingHorizontal: 12,
                                fontSize: 14,
                              }}
                            />
                            <TouchableOpacity
                              activeOpacity={0.8}
                              disabled={busy}
                              onPress={() => void runAction(() => labelFrequentPlace(serverUrl, token, pl.id, placeDrafts[pl.id] ?? ''), 'Saved place name.')}
                              style={{ minHeight: 42, paddingHorizontal: 14, borderRadius: RADII.pill, backgroundColor: palette.blue, alignItems: 'center', justifyContent: 'center' }}
                            >
                              <Text style={{ color: palette.onBlue, fontSize: 13, fontWeight: '700' }}>Save</Text>
                            </TouchableOpacity>
                          </View>
                        ))}
                      </View>
                    </>
                  )}
                </GroupedSection>
              </>
            )}
          </View>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}
