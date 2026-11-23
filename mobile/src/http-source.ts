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

  /** Swap the short code from Telegram /appcode for a session token. Returns an error message, or "" on success. */
  async pair(code: string): Promise<string> {
    if (code.replace(/\D/g, "").length < 4) return "Type the 4 digits from Telegram.";
    try {
      const r = await fetch(url("api/pair"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
      });
      if (r.status === 401) return "That code did not work. Send /appcode in Telegram for a new one.";
      if (!r.ok) return "The server could not pair this phone. Try again.";
      this.token = (await r.json()).token as string;
      try {
        localStorage.setItem(TOKEN_KEY, this.token);
      } catch {
        /* not saved: this phone signs in again next time */
      }
      void this.poll();
      return "";
    } catch {
      return "Cannot reach the server.";
    }
  }

  private dropSession(message?: string): void {
    this.token = "";
    try {
      localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* nothing to remove */
    }
    this.h?.onAuthNeeded(message);
  }

  /** The Sign out button: tell the bot to forget this phone, and forget the token here either way. */
  async signOut(): Promise<void> {
    const token = this.token;
    this.dropSession();
    try {
      await fetch(url("api/signout"), { method: "POST", headers: { Authorization: `Bearer ${token}` } });
    } catch {
      /* the bot was unreachable: this phone no longer holds the token, which is what matters here */
    }
  }

  private get(path: string): Promise<Response> {
    return fetch(url(path), { headers: { Authorization: `Bearer ${this.token}` }, cache: "no-store" });
  }

  private async poll(): Promise<void> {
    if (!this.h || this.busy) return;
    this.busy = true;
    try {
      if (!this.token) {
        // Not signed in: ask for a code only if a guardian server is really here.
        if (await detectApi()) this.h.onAuthNeeded();
        else this.h.onConnection(false, "Cannot reach the guardian server.");
        return;
      }
      // The newest 50 events every time, so an SOS acknowledged elsewhere (Telegram, another phone) shows up too.
      const [stateRes, eventsRes] = await Promise.all([this.get("api/state"), this.get("api/events")]);
      if (stateRes.status === 401 || eventsRes.status === 401) {
        this.dropSession("You were signed out. Send /appcode in Telegram for a new code.");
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
        me: state.me ?? null,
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

  // ---- admin page: the server refuses these unless the signed-in guardian is an admin ----
  private async adminCall(path: string, method = "GET", body?: unknown): Promise<any> {
    const r = await fetch(url(path), {
      method,
      headers: { Authorization: `Bearer ${this.token}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
    if (r.status === 401) {
      this.dropSession("You were signed out. Send /appcode in Telegram for a new code.");
      throw new Error("signed out");
    }
    if (!r.ok) {
      const why = await r.json().then((j: { error?: string }) => j.error, () => undefined);
      throw new Error(why ? why.charAt(0).toUpperCase() + why.slice(1) + "." : `The server answered ${r.status}.`);
    }
    return r.json();
  }
  adminOverview = (): Promise<any> => this.adminCall("api/admin/overview");
  adminRevoke = (id: string): Promise<any> => this.adminCall(`api/admin/sessions/${encodeURIComponent(id)}/revoke`, "POST", {});
  adminSetTestData = (on: boolean): Promise<any> => this.adminCall("api/admin/settings", "POST", { accept_mock_events: on });
  adminSetAdmin = (caregiverId: string, on: boolean): Promise<any> =>
    this.adminCall(`api/admin/caregivers/${encodeURIComponent(caregiverId)}/admin`, "POST", { admin: on });
  adminTestMessage = (): Promise<any> => this.adminCall("api/admin/test-message", "POST", {});

  async ack(eventId: string): Promise<void> {
    const r = await fetch(url(`api/events/${encodeURIComponent(eventId)}/ack`), {
      method: "POST",
      headers: { Authorization: `Bearer ${this.token}` },
    }); // who acknowledged comes from the sign-in, so there is no name to send
    if (!r.ok) throw new Error(`acknowledge failed (${r.status})`);
    void this.poll();
  }
}
