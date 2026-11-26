import { Platform, Vibration } from 'react-native';
import * as Haptics from 'expo-haptics';
import * as Notifications from 'expo-notifications';
import { speakLoudly, stopSpeech } from './speech';

const SOS_CHANNEL_ID = 'pathguide-sos';
const ALERT_CHANNEL_ID = 'pathguide-alerts';

export type NotificationPermissionState = 'unknown' | 'granted' | 'denied' | 'unsupported';

let handlerConfigured = false;
let currentMuted = false;
let sosTimer: ReturnType<typeof setInterval> | null = null;

export function setGuardianAlertMuted(muted: boolean): void {
  currentMuted = muted;
}

/**
 * Configures local foreground OS notifications (Expo Go + custom builds on iOS & Android).
 * Does NOT register remote push tokens (APNs/FCM are out of scope; local Wi-Fi only).
 */
export async function configureGuardianNotifications(): Promise<NotificationPermissionState> {
  if (Platform.OS === 'web') return 'unsupported';

  if (!handlerConfigured) {
    handlerConfigured = true;
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: true,
        shouldShowList: true,
        // Android requires shouldPlaySound: true for heads-up drop-down banners.
        shouldPlaySound: Platform.OS === 'android' ? true : !currentMuted,
        shouldSetBadge: false,
      }),
    });
  }

  try {
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync(SOS_CHANNEL_ID, {
        name: 'PathGuide Emergency SOS',
        importance: Notifications.AndroidImportance.MAX,
        vibrationPattern: [0, 450, 180, 450, 180, 450],
        enableVibrate: true,
        sound: 'default',
        lockscreenVisibility: Notifications.AndroidNotificationVisibility.PUBLIC,
        bypassDnd: true,
      });
      await Notifications.setNotificationChannelAsync(ALERT_CHANNEL_ID, {
        name: 'PathGuide Safety Alerts',
        importance: Notifications.AndroidImportance.HIGH,
        vibrationPattern: [0, 250, 150, 250],
        enableVibrate: true,
        sound: 'default',
        lockscreenVisibility: Notifications.AndroidNotificationVisibility.PUBLIC,
      });
    }

    const existing = await Notifications.getPermissionsAsync();
    if (existing.granted || existing.status === 'granted') {
      return 'granted';
    }
    if (existing.canAskAgain === false) {
      return 'denied';
    }
    const requested = await Notifications.requestPermissionsAsync({
      ios: {
        allowAlert: true,
        allowSound: true,
        allowBadge: false,
      },
    });
    return requested.granted || requested.status === 'granted' ? 'granted' : 'denied';
  } catch {
    return 'denied';
  }
}

export async function sendGuardianBanner(
  title: string,
  body: string,
  critical: boolean,
  muted: boolean,
): Promise<void> {
  if (Platform.OS === 'web') return;
  try {
    await Notifications.scheduleNotificationAsync({
      content: {
        title,
        body,
        sound: muted ? false : 'default',
        interruptionLevel: critical ? 'timeSensitive' : 'active',
        priority: critical
          ? Notifications.AndroidNotificationPriority.MAX
          : Notifications.AndroidNotificationPriority.HIGH,
        color: critical ? '#FF3B30' : '#FF9500',
      },
      trigger:
        Platform.OS === 'android'
          ? { channelId: critical ? SOS_CHANNEL_ID : ALERT_CHANNEL_ID }
          : null,
    });
  } catch {
    // Banner delivery is best-effort; in-app card, haptics, and speech still run.
  }
}

function pulseSos(spokenText: string, muted: boolean): void {
  if (Platform.OS === 'web') return;
  void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error).catch(() => {});
  try {
    if (Platform.OS === 'android') {
      Vibration.vibrate([0, 450, 180, 450, 180, 450]);
    } else {
      Vibration.vibrate([0, 400, 200, 400]);
    }
  } catch {
    // Ignore vibration errors on unsupported devices/simulators.
  }
  if (!muted) {
    speakLoudly(spokenText, { rate: 0.96, pitch: 1.05 });
  }
}

/**
 * Starts a repeating SOS alarm (strong haptics/vibration + spoken alert when unmuted)
 * until `stopSosAlarm()` is called upon acknowledgement, silence, or screen unmount.
 */
export function startSosAlarm(spokenText: string, muted: boolean): void {
  stopSosAlarm();
  if (Platform.OS === 'web') return;
  pulseSos(spokenText, muted);
  sosTimer = setInterval(() => {
    pulseSos(spokenText, muted);
  }, 6500);
}

export function stopSosAlarm(): void {
  if (sosTimer !== null) {
    clearInterval(sosTimer);
    sosTimer = null;
  }
  if (Platform.OS === 'web') return;
  try {
    Vibration.cancel();
  } catch {
    // Ignore
  }
  stopSpeech();
}

export function triggerWarningCue(spokenText: string, muted: boolean): void {
  if (Platform.OS === 'web') return;
  void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning).catch(() => {});
  try {
    Vibration.vibrate(250);
  } catch {
    // Ignore
  }
  if (!muted) {
    speakLoudly(spokenText, { rate: 0.98 });
  }
}
