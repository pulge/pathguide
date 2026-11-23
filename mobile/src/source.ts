// Where the app gets its data. Two implementations: mock-source.ts (simulated wearer)
// and http-source.ts (the alert bot's guardian API, docs/PROTOCOL.md section 6).
import type { FeedEvent } from "./feed";
import type { Fix } from "./mock";

export interface Snapshot {
  fix: Fix | null;
  /** False once the backend says the device stopped reporting (the bot's 90 s rule). */
  online: boolean;
  battery: number | null;
  source: "gps" | "mock" | null;
  /** The wearer's phone, which supplies the location: paired, sharing, and how long since the last update. Live data only. */
  phone?: { paired: boolean; sharing: boolean; last_location_ago: number | null } | null;
  /**
   * How old the fix was when this snapshot was received, measured on the sender's clock so a
   * phone with a wrong clock still shows the right age. Age now = this + (Date.now() - receivedAt).
   */
  ageAtReceiptMs: number | null;
  receivedAt: number;
  /** Who is signed in and whether they are an admin (live data only). */
  me: { name: string; admin: boolean; owner: boolean; local?: boolean; open?: boolean } | null;
}

/** What the map is told about the wearer's usual routes (docs/PROTOCOL.md 6.8): grid-cell centres and frequent places, never a trail. */
export interface RoutesData {
  enabled: boolean;
  cells: [number, number][];
  places: { id: string; lat: number; lon: number; days: number; label: string | null }[];
  cell_m: number;
}

export interface Handlers {
  onSnapshot(s: Snapshot): void;
  /** The whole current feed, newest first. */
  onEvents(events: FeedEvent[]): void;
  onAuthNeeded(message?: string): void;
  onConnection(ok: boolean, message?: string): void;
}

export interface Source {
  readonly kind: "mock" | "http";
  /** A fix older than this is drawn as stale. */
  readonly staleAfterMs: number;
  start(h: Handlers): void;
  ack(eventId: string): Promise<void>;
  /** Live data only: end this phone's sign-in. */
  signOut?(): Promise<void>;
  /** Mock only: the buttons that fake events. */
  simulate?(what: "sos" | "hazard" | "battery"): void | Promise<void>;
  /** Mock only: stop or resume the simulated updates. */
  setRunning?(on: boolean): void;
}
