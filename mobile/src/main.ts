import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "./style.css";
import { renderFeed, type FeedEvent } from "./feed";
import { HttpSource } from "./http-source";
import { MockSource } from "./mock-source";
import { ROUTE } from "./mock";
import type { Snapshot, Source } from "./source";

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;
const statusEl = $("status");
const toggleEl = $<HTMLButtonElement>("toggle");
const feedEl = $("feed");
const modeEl = $("mode");
const simEl = $("sim");
const connectEl = $<HTMLFormElement>("connect");
const tokenEl = $<HTMLInputElement>("token");
const connectMsgEl = $("connect-msg");
const privacyEl = $("privacy");
const privacyOkEl = $<HTMLButtonElement>("privacy-ok");
const signoutEl = $<HTMLButtonElement>("signout");
const altLinkEl = $<HTMLAnchorElement>("alt-link");

// Bump the number when the notice wording changes, so everyone sees the new text once.
const PRIVACY_KEY = "pathguide.privacyAck.v1";
function privacyAcked(): boolean {
  try {
    return localStorage.getItem(PRIVACY_KEY) === "1";
  } catch {
    return false; // storage blocked: the notice is shown every visit, which is the safe side
  }
}

const map = L.map("map");
map.fitBounds(L.latLngBounds(ROUTE), { padding: [30, 30] });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);

const pinIcon = (stale: boolean) =>
  L.divIcon({ className: "", html: `<div class="pin${stale ? " stale" : ""}"></div>`, iconSize: [18, 18] });
let marker: L.Marker | null = null;
let markerStale = false;

let source: Source;
let snapshot: Snapshot | null = null;
let connected = true;
let connectionMessage = "";
let authNeeded = false;
let events: FeedEvent[] = [];
let note = "";
let noteUntil = 0;

/** Show the privacy notice first (live data only), then the code box when a sign-in is needed. */
function syncSignIn(): void {
  const needPrivacy = source.kind === "http" && !privacyAcked();
  privacyEl.hidden = !needPrivacy;
  connectEl.hidden = needPrivacy || !authNeeded;
}

function say(message: string): void {
  note = message;
  noteUntil = Date.now() + 5000;
}

function drawFeed(): void {
  renderFeed(feedEl, events, {
    onAck: (id) => {
      source.ack(id).catch(() => say("Could not send the acknowledgement. Try again."));
    },
    onSelect: (ev) => {
      if (ev.lat !== null && ev.lon !== null) map.setView([ev.lat, ev.lon], Math.max(map.getZoom(), 18));
    },
  });
}

function onSnapshot(s: Snapshot): void {
  const first = snapshot?.fix == null;
  snapshot = s;
  if (!s.fix) return;
  const at: L.LatLngExpression = [s.fix.lat, s.fix.lon];
  if (!marker) marker = L.marker(at, { icon: pinIcon(false), keyboard: false }).addTo(map);
  marker.setLatLng(at);
  if (first && source.kind === "http") map.setView(at, 17); // a real wearer may be far from the sample area
  else if (!map.getBounds().pad(-0.2).contains(at)) map.panTo(at);
}

function render(): void {
  const mode =
    source.kind === "mock" ? "Mock mode" : snapshot?.source === "mock" ? "Test data" : "Live";
  if (modeEl.textContent !== mode) modeEl.textContent = mode;

  let text: string;
  let warn = false;
  if (authNeeded) {
    text = "Sign in to see the wearer.";
  } else if (!snapshot) {
    text = connectionMessage || "Waiting for the first update...";
    warn = !connected;
  } else if (!snapshot.fix) {
    text = snapshot.online ? "Connected. Waiting for a GPS position." : "Waiting for the device to connect.";
  } else {
    const ageMs = (snapshot.ageAtReceiptMs ?? 0) + (Date.now() - snapshot.receivedAt);
    const stale = ageMs > source.staleAfterMs || !snapshot.online || !connected;
    const secs = Math.round(ageMs / 1000);
    const batt = snapshot.battery === null ? "unknown" : `${snapshot.battery}%`;
    if (marker && stale !== markerStale) {
      marker.setIcon(pinIcon(stale));
      markerStale = stale;
    }
    warn = stale;
    if (!connected) text = `${connectionMessage} Showing the last update (${secs}s old). Battery ${batt}.`;
    else if (!snapshot.online) text = `Device offline. Showing last known position (${secs}s old). Battery ${batt}.`;
    else if (stale) text = `No update for ${secs}s. Showing last known position. Battery ${batt}.`;
    else text = `Last update ${secs}s ago | Battery ${batt}`;
  }
  if (note && Date.now() < noteUntil) text += ` ${note}`;
  statusEl.className = warn ? "stale" : "";
  if (statusEl.textContent !== text) statusEl.textContent = text;

  // A way out of whichever mode this is: leave the demo, or try the demo when the server is not there.
  if (source.kind === "mock") {
    altLinkEl.textContent = "Exit demo";
    altLinkEl.href = location.pathname;
    altLinkEl.hidden = false;
  } else if (!connected && !snapshot) {
    altLinkEl.textContent = "Demo with simulated data";
    altLinkEl.href = "?mock=1";
    altLinkEl.hidden = false;
  } else {
    altLinkEl.hidden = true;
  }
  signoutEl.hidden = !(source.kind === "http" && !authNeeded && snapshot !== null);
}

async function main(): Promise<void> {
  const forceMock = new URLSearchParams(location.search).get("mock") === "1";
  // Live data is the default. Simulated data only when asked for with ?mock=1, so a guardian never
  // sees a fake wearer just because the server was unreachable for a moment.
  const httpSource = forceMock ? null : new HttpSource();
  source = httpSource ?? new MockSource();

  const isMock = source.kind === "mock";
  simEl.hidden = !isMock;
  toggleEl.hidden = !isMock;
  if (isMock) {
    L.polyline(ROUTE, { color: "#0b5fff", weight: 3, opacity: 0.5, dashArray: "6 8" }).addTo(map);
    toggleEl.addEventListener("click", () => {
      const resume = toggleEl.textContent === "Resume updates";
      source.setRunning?.(resume);
      toggleEl.textContent = resume ? "Stop updates" : "Resume updates";
    });
    document.querySelectorAll<HTMLButtonElement>("[data-sim]").forEach((btn) =>
      btn.addEventListener("click", () => source.simulate?.(btn.dataset.sim as "sos" | "hazard" | "battery")),
    );
  }

  connectEl.addEventListener("submit", async (e) => {
    e.preventDefault();
    connectMsgEl.textContent = "Checking...";
    const problem = (await httpSource?.pair(tokenEl.value)) ?? "";
    connectMsgEl.textContent = problem;
    if (!problem) tokenEl.value = "";
  });

  privacyOkEl.addEventListener("click", () => {
    try {
      localStorage.setItem(PRIVACY_KEY, "1");
    } catch {
      /* not saved: the notice shows again next visit */
    }
    privacyEl.hidden = true;
    syncSignIn();
  });
  signoutEl.addEventListener("click", () => {
    snapshot = null;
    events = [];
    drawFeed();
    void source.signOut?.();
  });
  syncSignIn();

  source.start({
    onSnapshot,
    onEvents: (list) => {
      events = list;
      drawFeed();
    },
    onAuthNeeded: (message) => {
      authNeeded = true;
      syncSignIn();
      if (message) connectMsgEl.textContent = message; // the 4 s poll must not wipe an error being read
    },
    onConnection: (ok, message) => {
      connected = ok;
      connectionMessage = message ?? "";
      if (authNeeded && (ok || !snapshot)) authNeeded = false; // signed in, or nobody is there to sign in to
      syncSignIn();
    },
  });
  setInterval(render, 1000);
  render();
}

void main();

if ("serviceWorker" in navigator && location.protocol !== "file:") {
  navigator.serviceWorker.register("./sw.js").catch(() => {});
}
