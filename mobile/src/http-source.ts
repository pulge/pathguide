import type { FeedEvent } from "./feed";
import { CODE_HINT, HintedError, NETWORK_HINT, statusHint } from "./hints.ts";
import type { Handlers, RoutesData, Snapshot, Source } from "./source";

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

export { CODE_HINT, NETWORK_HINT };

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

  /** Swap a short PG-XXXX code (from the PC server or Telegram /appcode) for a session token. Returns an error message, or "" on success. */
  async pair(code: string): Promise<string> {
    if (code.replace(/\D/g, "").length < 4) return "Type the 4-digit sign-in code (for example PG-1234).";
    try {
      const r = await fetch(url("api/pair"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
      });
      if (r.status === 401) return "That code did not work. Run python tools/pathguide.py code on the PC (or /appcode in Telegram) for a new one.";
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
      await fetch(url("api/signout"), { method: "POST", headers: token ? { Authorization: `Bearer ${token}` } : {} });
    } catch {
      /* the bot was unreachable: this phone no longer holds the token, which is what matters here */
    }
  }

  /** The sign-in header, or nothing: a request from the computer that runs the bot needs no sign-in. */
  private auth(): Record<string, string> {
    return this.token ? { Authorization: `Bearer ${this.token}` } : {};
  }

  private get(path: string): Promise<Response> {
    return fetch(url(path), { headers: this.auth(), cache: "no-store" });
  }

  private async poll(): Promise<void> {
    if (!this.h || this.busy) return;
    this.busy = true;
    try {
      // The newest 50 events every time, so an SOS acknowledged elsewhere (Telegram, another phone) shows up too.
      const [stateRes, eventsRes] = await Promise.all([this.get("api/state"), this.get("api/events")]);
      if (stateRes.status === 401 || eventsRes.status === 401) {
        // Not allowed in. With a token that means it was ended; without one this phone has not signed in yet.
        if (this.token) this.dropSession("You were signed out. Get a new code on the PC (python tools/pathguide.py code) or Telegram /appcode.");
        else this.h.onAuthNeeded();
        return;
      }
      if (stateRes.status === 403) {
        // Sign-in is off on that server, so it answers only the computer it runs on.
        this.h.onConnection(false, "Sign-in is turned off on this server, so it only answers the computer it runs on.");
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
        phone: state.phone_location ?? null,
        ageAtReceiptMs: fix ? Math.max(0, state.server_ts - fix.ts) : null,
        receivedAt: Date.now(),
        me: state.me ?? null,
      };
      this.h.onConnection(true);
      this.h.onSnapshot(snapshot);
      this.h.onEvents([...(feed.events as FeedEvent[])].reverse()); // the server sends oldest first
    } catch {
      this.h.onConnection(false, this.token ? "Cannot reach the server." : "Cannot reach the guardian server.");
    } finally {
      this.busy = false;
    }
  }

  // ---- admin page: the server refuses these unless the signed-in guardian is an admin ----
  private async adminCall(path: string, method = "GET", body?: unknown): Promise<any> {
    let r: Response;
    try {
      r = await fetch(url(path), {
        method,
        headers: { ...this.auth(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: "no-store",
      });
    } catch {
      // the browser only says "Failed to fetch": say what happened, and why it may have
      throw new HintedError("Cannot reach the bot.", NETWORK_HINT);
    }
    if (r.status === 401) {
      this.dropSession("You were signed out. Get a new code on the PC (python tools/pathguide.py code) or Telegram /appcode.");
      throw new Error("signed out");
    }
    if (!r.ok) {
      const why = await r.json().then((j: { error?: string }) => j.error, () => undefined);
      throw new HintedError(why ? why.charAt(0).toUpperCase() + why.slice(1) + "." : `The server answered ${r.status}.`, statusHint(r.status));
    }
    return r.json();
  }
  adminOverview = (): Promise<any> => this.adminCall("api/admin/overview");
  adminRevoke = (id: string): Promise<any> => this.adminCall(`api/admin/sessions/${encodeURIComponent(id)}/revoke`, "POST", {});
  adminSetTestData = (on: boolean): Promise<any> => this.adminCall("api/admin/settings", "POST", { accept_mock_events: on });
  adminSetOffline = (seconds: number): Promise<any> => this.adminCall("api/admin/settings", "POST", { offline_after_sec: seconds });
  adminNewPairCode = (): Promise<{ code: string; link?: string }> => this.adminCall("api/admin/pair-code", "POST", {});
  adminWearerCode = (): Promise<{ code: string; expires_in: number; link?: string }> => this.adminCall("api/admin/wearer-code", "POST", {});
  adminWearerRevoke = (): Promise<any> => this.adminCall("api/admin/wearer/revoke", "POST", {});
  adminRoutes = (action: "settings" | "sample" | "delete", body: unknown = {}): Promise<any> => this.adminCall(`api/admin/routes/${action}`, "POST", body);
  labelPlace = (id: string, label: string): Promise<any> => this.adminCall(`api/routes/places/${encodeURIComponent(id)}/label`, "POST", { label });
  /** The test buttons: the bot raises a simulated event, so Telegram and the alert feed react for real. */
  simulate(what: "sos" | "hazard" | "battery"): Promise<void> {
    return this.adminCall("api/admin/test-event", "POST", { what }).then(() => {
      void this.poll();
    });
  }
  adminSetOwner = (caregiverId: string): Promise<any> => this.adminCall(`api/admin/caregivers/${encodeURIComponent(caregiverId)}/owner`, "POST", {});
  adminSetAdmin = (caregiverId: string, on: boolean): Promise<any> =>
    this.adminCall(`api/admin/caregivers/${encodeURIComponent(caregiverId)}/admin`, "POST", { admin: on });
  adminTestMessage = (): Promise<any> => this.adminCall("api/admin/test-message", "POST", {});

  /** The wearer's familiar routes and frequent places, or null if the bot has none to show. */
  async routes(): Promise<RoutesData | null> {
    const r = await fetch(url("api/routes"), { headers: this.auth(), cache: "no-store" });
    return r.ok ? ((await r.json()) as RoutesData) : null;
  }

  async ack(eventId: string): Promise<void> {
    const r = await fetch(url(`api/events/${encodeURIComponent(eventId)}/ack`), {
      method: "POST",
      headers: this.auth(),
    }); // who acknowledged comes from the sign-in, so there is no name to send
    if (!r.ok) throw new Error(`acknowledge failed (${r.status})`);
    void this.poll();
  }
}
