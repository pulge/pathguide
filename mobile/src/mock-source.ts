import { Feed } from "./feed";
import { MockWalker, type Fix } from "./mock";
import type { Handlers, Source } from "./source";

const TICK_S = 2; // seconds between mock fixes
const OFFLINE_AFTER_MS = 12_000; // the real rule is 90 s (PROTOCOL 6.4); short here so a demo shows it
const LOW_BATTERY_PCT = 20;
const GUARDIAN_NAME = "Guardian";

/** A simulated wearer walking the street loop, with the alert feed generated locally. */
export class MockSource implements Source {
  readonly kind = "mock" as const;
  readonly staleAfterMs = 3 * TICK_S * 1000;

  private h: Handlers | null = null;
  private walker = new MockWalker();
  private feed: Feed;
  private last: Fix | null = null;
  private running = true;
  private offlineAlerted = false;
  private lowBatteryAlerted = false;

  constructor() {
    this.feed = new Feed(() => this.h?.onEvents([...this.feed.events]));
  }

  start(h: Handlers): void {
    this.h = h;
    h.onConnection(true);
    h.onEvents([]);
    this.tick(0);
    setInterval(() => this.running && this.tick(TICK_S), TICK_S * 1000);
    setInterval(() => this.watch(), 1000);
  }

  private tick(seconds: number): void {
    const fix = this.walker.step(seconds);
    this.last = fix;
    if (this.offlineAlerted) {
      this.offlineAlerted = false;
      this.feed.add("online", fix);
    }
    if (fix.battery !== null) {
      if (fix.battery <= LOW_BATTERY_PCT && !this.lowBatteryAlerted) {
        this.lowBatteryAlerted = true;
        this.feed.add("low_battery", fix, { pct: fix.battery });
      } else if (fix.battery >= LOW_BATTERY_PCT + 5) {
        this.lowBatteryAlerted = false;
      }
    }
    this.h?.onSnapshot({
      fix,
      online: true,
      battery: fix.battery,
      source: "mock",
      ageAtReceiptMs: 0,
      receivedAt: Date.now(),
      me: null,
    });
  }

  private watch(): void {
    if (!this.last) return;
    const age = Date.now() - this.last.ts;
    if (age > OFFLINE_AFTER_MS && !this.offlineAlerted) {
      this.offlineAlerted = true;
      this.feed.add("offline", this.last, { silent_s: Math.round(age / 1000) });
    }
  }

  ack(eventId: string): Promise<void> {
    this.feed.ack(eventId, GUARDIAN_NAME, this.last);
    return Promise.resolve();
  }

  simulate(what: "sos" | "hazard" | "battery"): void {
    if (what === "sos") this.feed.add("sos", this.last);
    else if (what === "hazard") this.feed.add("hazard", this.last, { hazard: "obstacle_close", distance_cm: 90 });
    else this.walker.setBattery(15); // the next fix reports it and raises the low-battery event
  }

  setRunning(on: boolean): void {
    this.running = on;
  }
}
