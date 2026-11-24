// Alert feed in the shape of docs/PROTOCOL.md section 6.3. Mock-only for now: events are
// created here instead of arriving from a backend.
import type { Fix } from "./mock";

export type EventType = "sos" | "sos_ack" | "offline" | "online" | "low_battery" | "hazard" | "route_departure";
export type Severity = "info" | "warning" | "critical";

export interface FeedEvent {
  v: 1;
  id: string;
  ts: number;
  type: EventType;
  severity: Severity;
  lat: number | null;
  lon: number | null;
  battery: number | null;
  detail: Record<string, unknown>;
  ack: { by: string; ts: number } | null;
}

const SEVERITY: Record<EventType, Severity> = {
  sos: "critical",
  sos_ack: "info",
  offline: "warning",
  online: "info",
  low_battery: "warning",
  hazard: "warning",
  route_departure: "warning",
};

// Same hazard kind inside this window is kept out of the feed (PROTOCOL 6.4, default pending Q11).
export const HAZARD_REPEAT_MS = 60_000;

// Kinds guessed by the camera AI (alerts/band_vision.py). They are guesses, and the text says so.
const AI_HAZARD_TEXT: Record<string, string> = {
  vehicle_ahead: "Possible vehicle nearby (camera AI guess)",
  stairs_ahead: "Possible stairs or a drop ahead (camera AI guess)",
  crowd_ahead: "Possible crowd ahead (camera AI guess)",
};

export function describe(ev: FeedEvent): string {
  switch (ev.type) {
    case "sos":
      return "SOS: the wearer is asking for help";
    case "sos_ack":
      return `${String(ev.detail.by ?? "A guardian")} is responding`;
    case "offline":
      return "Device offline: no updates received";
    case "online":
      return "Device is back online";
    case "low_battery":
      return `Battery is low (${String(ev.detail.pct ?? ev.battery ?? "?")}%)`;
    case "route_departure": {
      const m = ev.detail.meters;
      return typeof m === "number" ? `Away from familiar routes (about ${m} m)` : "Away from familiar routes";
    }
    case "hazard": {
      const guess = AI_HAZARD_TEXT[String(ev.detail.hazard ?? "")];
      if (guess) return guess;
      const cm = ev.detail.distance_cm;
      return typeof cm === "number" ? `Obstacle warning: about ${cm} cm ahead` : "Obstacle warning: close ahead";
    }
  }
}

export class Feed {
  events: FeedEvent[] = []; // newest first
  private seq = 0;
  private lastHazard = new Map<string, number>();

  private onChange: () => void;

  // Plain field, not a parameter property: Node's built-in TypeScript stripping runs the tests.
  constructor(onChange: () => void) {
    this.onChange = onChange;
  }

  add(type: EventType, fix: Fix | null, detail: Record<string, unknown> = {}): FeedEvent | null {
    if (type === "hazard") {
      const kind = String(detail.hazard ?? "");
      if (Date.now() - (this.lastHazard.get(kind) ?? 0) < HAZARD_REPEAT_MS) return null;
      this.lastHazard.set(kind, Date.now());
    }
    const ev: FeedEvent = {
      v: 1,
      id: `mock-${String(++this.seq).padStart(4, "0")}`,
      ts: Date.now(),
      type,
      severity: SEVERITY[type],
      lat: fix?.lat ?? null,
      lon: fix?.lon ?? null,
      battery: fix?.battery ?? null,
      detail,
      ack: null,
    };
    this.events.unshift(ev);
    this.onChange();
    return ev;
  }

  /** A guardian taps "I'm responding" on an SOS. Adds a sos_ack event; one ack per SOS. */
  ack(id: string, by: string, fix: Fix | null): void {
    const sos = this.events.find((e) => e.id === id);
    if (!sos || sos.type !== "sos" || sos.ack) return;
    sos.ack = { by, ts: Date.now() };
    this.add("sos_ack", fix, { by, sos_id: id });
  }
}

function clock(ts: number): string {
  return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function renderFeed(
  list: HTMLElement,
  events: FeedEvent[], // newest first
  handlers: { onSelect: (ev: FeedEvent) => void },
): void {
  list.replaceChildren();
  if (events.length === 0) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No alerts yet.";
    list.append(empty);
    return;
  }
  for (const ev of events) {
    const li = document.createElement("li");
    li.className = `ev ${ev.severity}`;

    const text = document.createElement("button");
    text.type = "button";
    text.className = "ev-main";
    text.disabled = ev.lat === null;
    const when = document.createElement("span");
    when.className = "when";
    when.textContent = clock(ev.ts);
    const what = document.createElement("span");
    what.textContent = describe(ev);
    text.append(when, what);
    text.addEventListener("click", () => handlers.onSelect(ev));
    li.append(text);

    if (ev.type === "sos" && ev.ack) {
      const done = document.createElement("span");
      done.className = "acked";
      done.textContent = `Acknowledged by ${ev.ack.by}`;
      li.append(done);
    } // an SOS that is still open is acknowledged from the red block at the top of the panel
    list.append(li);
  }
}
