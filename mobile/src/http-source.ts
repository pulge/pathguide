import type { FeedEvent } from "./feed";
import type { Handlers, Snapshot, Source } from "./source";

const POLL_MS = 4000;
const TOKEN_KEY = "pathguide.guardianToken";

// All paths are relative to the page, so the app works wherever the bot serves it from
// (http://localhost:8787/, a tunnel address, or a sub-path).
const url = (path: string): URL => new URL(path, location.href);

function readToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return ""; // storage can be blocked (private window); the person just signs in again next time
  }
}

/** True when this page is served next to the alert bot's guardian API. */
export async function detectApi(): Promise<boolean> {
  try {
    const r = await fetch(url("api/state"), { cache: "no-store" });
    const json = (r.headers.get("content-type") ?? "").startsWith("application/json");
    return json && (r.status === 401 || r.status === 403 || r.ok);
  } catch {
    return false;
  }
}

/** Polls the alert bot: GET api/state and api/events, POST api/events/<id>/ack. */
export class HttpSource implements Source {
  readonly kind = "http" as const;
  readonly staleAfterMs = 30_000; // PROTOCOL 6.4; tune with real GPS
  private h: Handlers | null = null;
  private token = readToken();
  private busy = false;

  start(h: Handlers): void {
    this.h = h;
    void this.poll();
    setInterval(() => void this.poll(), POLL_MS);
  }

  setToken(token: string): void {
    this.token = token.trim();
    try {
      localStorage.setItem(TOKEN_KEY, this.token);
    } catch {
      /* not saved; fine */
    }
    void this.poll();
  }

  private signOut(message: string): void {
    this.token = "";
    try {
      localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* nothing to remove */
    }
    this.h?.onAuthNeeded(message);
  }

  private get(path: string): Promise<Response> {
    return fetch(url(path), { headers: { Authorization: `Bearer ${this.token}` }, cache: "no-store" });
  }

  private async poll(): Promise<void> {
    if (!this.h || this.busy) return;
    if (!this.token) {
      this.h.onAuthNeeded();
      return;
    }
    this.busy = true;
    try {
      // The newest 50 events every time, so an SOS acknowledged elsewhere (Telegram, another phone) shows up too.
      const [stateRes, eventsRes] = await Promise.all([this.get("api/state"), this.get("api/events")]);
      if (stateRes.status === 401 || eventsRes.status === 401) {
        this.signOut("That token was not accepted.");
        return;
      }
      if (!stateRes.ok || !eventsRes.ok) throw new Error(`server answered ${stateRes.status} and ${eventsRes.status}`);
      const state = await stateRes.json();
      const feed = await eventsRes.json();
      const fix = state.fix ?? null;
      const snapshot: Snapshot = {
        fix,
        online: Boolean(state.online),
        battery: state.battery ?? null,
        source: state.source ?? null,
        ageAtReceiptMs: fix ? Math.max(0, state.server_ts - fix.ts) : null,
        receivedAt: Date.now(),
      };
      this.h.onConnection(true);
      this.h.onSnapshot(snapshot);
      this.h.onEvents([...(feed.events as FeedEvent[])].reverse()); // the server sends oldest first
    } catch {
      this.h.onConnection(false, "Cannot reach the server.");
    } finally {
      this.busy = false;
    }
  }

  async ack(eventId: string): Promise<void> {
    const r = await fetch(url(`api/events/${encodeURIComponent(eventId)}/ack`), {
      method: "POST",
      headers: { Authorization: `Bearer ${this.token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ by: "Guardian" }),
    });
    if (!r.ok) throw new Error(`acknowledge failed (${r.status})`);
    void this.poll();
  }
}
