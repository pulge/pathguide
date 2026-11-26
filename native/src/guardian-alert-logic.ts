import { eventSummary, type GuardianEvent } from './guardian-api.ts';

const WARNING_TYPES = new Set(['offline', 'route_departure', 'hazard', 'low_battery']);

export interface GuardianAlertDiff {
  nextIds: Set<string>;
  activeSos: GuardianEvent | null;
  newSos: GuardianEvent | null;
  newWarnings: GuardianEvent[];
}

export interface FormattedGuardianAlert {
  title: string;
  body: string;
  spoken: string;
  critical: boolean;
}

/**
 * Pure event-diff helper for Guardian foreground notifications and alarms.
 *
 * - On the initial poll (`initialized === false`), existing historical non-SOS
 *   events are recorded as seen without firing notifications, while an already
 *   open (unacknowledged) SOS still triggers immediately.
 * - On subsequent polls, each brand-new unacknowledged SOS or warning event is
 *   returned at most once.
 */
export function detectNewGuardianAlerts(
  prevIds: ReadonlySet<string>,
  events: readonly GuardianEvent[],
  initialized: boolean,
): GuardianAlertDiff {
  const nextIds = new Set<string>(prevIds);
  for (const ev of events) {
    if (ev.id) nextIds.add(ev.id);
  }

  const activeSos = events.find(ev => ev.type === 'sos' && !ev.ack) ?? null;

  if (!initialized) {
    return {
      nextIds,
      activeSos,
      newSos: activeSos,
      newWarnings: [],
    };
  }

  const newSos = activeSos && !prevIds.has(activeSos.id) ? activeSos : null;

  // `events` is newest-first; surface newly arrived warnings oldest-first.
  const newWarnings = events
    .filter(ev => WARNING_TYPES.has(ev.type) && ev.id && !prevIds.has(ev.id))
    .reverse();

  return {
    nextIds,
    activeSos,
    newSos,
    newWarnings,
  };
}

export function formatAlertNotification(ev: GuardianEvent): FormattedGuardianAlert {
  const info = eventSummary(ev);
  switch (ev.type) {
    case 'sos':
      return {
        title: 'Emergency SOS — Wearer Needs Help',
        body: 'Tap I’m Responding in PathGuide to acknowledge.',
        spoken: 'Emergency S O S. Wearer needs help.',
        critical: true,
      };
    case 'offline':
      return {
        title: 'PathGuide Alert',
        body: 'Band went offline.',
        spoken: 'Alert. Band went offline.',
        critical: false,
      };
    case 'route_departure':
      return {
        title: 'PathGuide Alert',
        body: info.title,
        spoken: 'Alert. Wearer is away from familiar routes.',
        critical: false,
      };
    case 'low_battery':
      return {
        title: 'PathGuide Alert',
        body: info.title,
        spoken: 'Alert. Bodyband battery is low.',
        critical: false,
      };
    case 'hazard':
      return {
        title: 'PathGuide Alert',
        body: info.title,
        spoken: `Alert. ${info.title.replace(/\s*\(camera AI guess\)/i, '')}.`,
        critical: false,
      };
    default:
      return {
        title: 'PathGuide Alert',
        body: info.title,
        spoken: `Alert. ${info.title}.`,
        critical: false,
      };
  }
}
