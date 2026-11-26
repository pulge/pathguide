import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "@fontsource/atkinson-hyperlegible/latin-400.css";
import "@fontsource/atkinson-hyperlegible/latin-700.css";
import "./style.css";
import { setupAdmin } from "./admin";
import { CODE_HINT, NETWORK_HINT } from "./hints.ts";
import { renderFeed, type FeedEvent } from "./feed";
import { HttpSource } from "./http-source";
import { MockSource } from "./mock-source";
import type { RoutesData } from "./source";
import { ROUTE } from "./mock";
import type { Snapshot, Source } from "./source";

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;
const sheetEl = $("sheet");
const handleEl = $<HTMLButtonElement>("handle");
const chipEl = $("chip");
const chipTextEl = $("chip-text");
const mockTagEl = $("mock-tag");
const localTagEl = $("local-tag");
const headlineEl = $("headline");
const statusEl = $("status");
const factAgeEl = $("fact-age");
const factBattEl = $("fact-batt");
const sosBlockEl = $("sos-block");
const sosTextEl = $("sos-text");
const sosAckEl = $<HTMLButtonElement>("sos-ack");
const feedEl = $("feed");
const simEl = $("sim");
const simLabelEl = $("sim-label");
const toggleEl = $<HTMLButtonElement>("toggle");
const followEl = $<HTMLButtonElement>("follow");
const connectEl = $<HTMLFormElement>("connect");
const tokenEl = $<HTMLInputElement>("token");
const connectMsgEl = $("connect-msg");
const privacyEl = $("privacy");
const privacyOkEl = $<HTMLButtonElement>("privacy-ok");
const signoutEl = $<HTMLButtonElement>("signout");
const altLinkEl = $<HTMLButtonElement>("alt-link");
const announceEl = $("announce");
const gateEl = $("gate");
const splashEl = $("splash");
const adminOpenEl = $<HTMLButtonElement>("admin-open");

// Bump the number when the notice wording changes, so everyone sees the new text once.
const PRIVACY_KEY = "pathguide.privacyAck.v1";
function privacyAcked(): boolean {
  try {
    return localStorage.getItem(PRIVACY_KEY) === "1";
  } catch {
    return false; // storage blocked: the notice is shown every visit, which is the safe side
  }
}

const LAPTOP_MIN_WIDTH = 820; // matches the CSS breakpoint
const PANEL_RIGHT_EDGE = 16 + 372; // the laptop panel: inset plus width
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---- map ----
const map = L.map("map", { zoomControl: false, minZoom: 4, maxZoom: 19 });
map.fitBounds(L.latLngBounds(ROUTE), { padding: [30, 30] });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);

// ---- familiar routes: where the wearer usually walks, learned from repeated walks (docs/PROTOCOL.md 6.8)
const routeLayer = L.layerGroup().addTo(map);
const placeIcon = L.divIcon({ className: "", html: '<div class="place-pin"></div>', iconSize: [16, 16], iconAnchor: [8, 8] });
function drawRoutes(data: RoutesData | null): void {
  routeLayer.clearLayers();
  if (!data || !data.enabled) return;
  for (const [lat, lon] of data.cells) {
    L.circle([lat, lon], { radius: data.cell_m / 2 + 4, stroke: false, fillColor: "#2f6bff", fillOpacity: 0.22, interactive: false }).addTo(routeLayer);
  }
  for (const p of data.places) {
    const tip = document.createElement("span"); // a text node, so a label typed by a guardian can never be read as markup
    tip.textContent = p.label ?? `Frequent place (${p.days} days)`;
    L.marker([p.lat, p.lon], { icon: placeIcon, keyboard: false }).bindTooltip(tip).addTo(routeLayer);
  }
}
function startRoutes(http: HttpSource): void {
  const refresh = async (): Promise<void> => {
    if (authNeeded) return;
    try {
      drawRoutes(await http.routes());
    } catch {
      /* the next poll tries again */
    }
  };
  document.addEventListener("pathguide:routes", () => void refresh()); // the Admin page changed something
  void refresh();
  setInterval(() => void refresh(), 30_000);
}

type PinState = "live" | "stale" | "sos";
let marker: L.Marker | null = null;
let markerState: PinState | null = null;
const pinIcon = (state: PinState) =>
  L.divIcon({
    className: "",
    html: `<div class="pin ${state}"><span class="ring"></span><span class="dot"></span></div>`,
    iconSize: [44, 44],
    iconAnchor: [22, 22],
  });

// The pin sits in the middle of the free map area: right of the panel on a laptop, 34% from the top
// on a phone, so the sheet never covers it.
function followTo(at: L.LatLng): void {
  const size = map.getSize();
  const wide = window.innerWidth >= LAPTOP_MIN_WIDTH;
  const wantX = wide ? PANEL_RIGHT_EDGE + (size.x - PANEL_RIGHT_EDGE) / 2 : size.x / 2;
  const wantY = wide ? size.y / 2 : size.y * 0.34;
  const zoom = map.getZoom();
  const centre = map.project(at, zoom).subtract(L.point(wantX - size.x / 2, wantY - size.y / 2));
  map.setView(map.unproject(centre, zoom), zoom, { animate: !reducedMotion, duration: 0.9, easeLinearity: 1 });
}

let following = true;
function setFollowing(on: boolean): void {
  following = on;
  followEl.setAttribute("aria-pressed", String(on));
  if (on && marker) followTo(marker.getLatLng());
}
map.on("dragstart", () => setFollowing(false));
followEl.addEventListener("click", () => setFollowing(true));
$("zoom-in").addEventListener("click", () => map.zoomIn());
$("zoom-out").addEventListener("click", () => map.zoomOut());

// ---- state ----
let source: Source;
let snapshot: Snapshot | null = null;
let connected = true;
let connectionMessage = "";
let authNeeded = false;
let events: FeedEvent[] = [];
let altTarget = "";
let note = "";
let noteUntil = 0;

type Kind = "notconnected" | "live" | "nosignal" | "nolive" | "sos";
interface View {
  kind: Kind;
  headline: string;
  status: string;
  age: string;
  battery: string;
  pin: PinState | null;
  sos: FeedEvent | null;
}

const PHONE_STALE_MS = 120_000; // Telegram sends fewer updates while the phone is still; tune on a real phone
const CHIP: Record<Kind, string> = { notconnected: "Not connected", live: "Live", nosignal: "No signal", nolive: "Not live", sos: "SOS" };

function agoText(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

function compute(): View {
  const sos = events.find((e) => e.type === "sos" && !e.ack) ?? null;
  const none = { age: "-", battery: "-", pin: null, sos } as const;

  if (authNeeded) {
    return { kind: "notconnected", headline: "Connect to your wearer", status: "Sign in to see where they are.", ...none };
  }
  if (!snapshot) {
    return connected
      ? { kind: "notconnected", headline: "Waiting for the wearer", status: "Waiting for the first update...", ...none }
      : { kind: "notconnected", headline: "Cannot reach the server", status: connectionMessage || "Cannot reach the server.", ...none };
  }

  const battery = snapshot.battery === null ? "not reported" : `${snapshot.battery}%`;
  const fix = snapshot.fix;
  const askPhone = snapshot.phone?.paired
    ? "The wearer's phone is paired but is not sharing its location yet."
    : "The owner can pair the wearer's phone in Admin.";
  if (!fix) {
    // nobody is live: no pin, no wearer on the map, and the page says why
    return {
      kind: sos ? "sos" : "nolive",
      headline: sos ? "Needs help" : "No one is live",
      status: `Nobody is sharing a live location, so there is no wearer on the map. ${askPhone} ${snapshot.online ? "The band is connected." : "The band is not connected."}`,
      age: "-", battery, pin: null, sos,
    };
  }

  // The location can come from the wearer's phone (Telegram Live Location). It says nothing about the band, so the two are told apart.
  const phone = fix.source === "phone";
  const bandDown = !snapshot.online;
  const ageMs = (snapshot.ageAtReceiptMs ?? 0) + (Date.now() - snapshot.receivedAt);
  const staleMs = phone ? PHONE_STALE_MS : source.staleAfterMs;
  const stale = ageMs > staleMs || !connected || (!phone && bandDown);
  const seenAt = new Date(Date.now() - ageMs).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const why = !connected ? connectionMessage || "Cannot reach the server." : !phone && bandDown ? "The device stopped reporting." : "No recent update.";
  const bandNote = phone && bandDown && connected ? " The band is not reporting." : "";
  const base = { age: agoText(ageMs), battery, sos };
  if (sos) {
    return { kind: "sos", headline: "Needs help", status: stale ? `Last seen at ${seenAt}. ${why}` : `${phone ? "Phone location" : "Position"} updating.${bandNote}`, pin: "sos", ...base };
  }
  if (stale) return { kind: "nosignal", headline: "No signal", status: `Last seen at ${seenAt}. ${why}${bandNote}`, pin: "stale", ...base };
  if (phone && bandDown) return { kind: "nosignal", headline: "Band not connected", status: `Phone location updating.${bandNote}`, pin: "live", ...base };
  return { kind: "live", headline: "Online", status: `${phone ? "Phone location" : "Position"} updating.`, pin: "live", ...base };
}

function setText(el: HTMLElement, text: string): void {
  if (el.textContent !== text) el.textContent = text;
}

let lastAnnounced = "";
function render(): void {
  const v = compute();
  const testData = source.kind === "http" && snapshot?.source === "mock";
  mockTagEl.hidden = source.kind === "http" && !testData;
  setText(mockTagEl, source.kind === "mock" ? "Mock mode" : "Simulated wearer");
  mockTagEl.title = source.kind === "mock" ? "Nothing here is real: the app is running its own simulated walk" : "These positions and alerts come from a simulated wearer, not a real one";
  // the test buttons: always in Mock mode; with the live app, for an admin while the data is simulated
  const canSimulate = source.kind === "mock" || (testData && snapshot?.me?.admin === true);
  simEl.hidden = !canSimulate;
  toggleEl.hidden = source.kind !== "mock";
  setText(simLabelEl, source.kind === "mock" ? "Simulated walk" : "Test the alerts");
  chipEl.className = `chip ${v.kind}`;
  setText(chipTextEl, CHIP[v.kind]);
  setText(headlineEl, v.headline);
  setText(statusEl, note && Date.now() < noteUntil ? `${v.status} ${note}` : v.status);
  statusEl.title = !connected ? NETWORK_HINT : ""; // hover for the possible reasons
  setText(factAgeEl, v.age);
  setText(factBattEl, v.battery);
  // nothing reports a battery yet (Telegram cannot, the band does not): hide the fact instead of showing "not reported"
  factBattEl.parentElement!.hidden = v.battery === "not reported" || v.battery === "-";
  const announce = `${CHIP[v.kind]}. ${v.headline}`;
  if (announce !== lastAnnounced) {
    lastAnnounced = announce;
    announceEl.textContent = announce;
  }

  // the red SOS block stays visible even when the sheet is collapsed
  sosBlockEl.hidden = v.sos === null;
  if (v.sos) {
    const when = new Date(v.sos.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    sosTextEl.textContent =
      v.sos.lat !== null ? `Pressed at ${when}. The last known position is on the map.` : `Pressed at ${when}. No position yet.`;
    sosAckEl.dataset.id = v.sos.id;
  }

  // pin: hidden until there is a position, then one of the three states
  if (marker && v.pin === null) {
    marker.remove();
    marker = null;
    markerState = null;
  } else if (marker && v.pin && v.pin !== markerState) {
    marker.setIcon(pinIcon(v.pin));
    markerState = v.pin;
  }

  // a way into, or out of, the Mock mode demo: a button, like every other action
  if (source.kind === "mock") {
    altTarget = location.pathname;
    setText(altLinkEl, "Exit Mock mode");
  } else if (!connected && !snapshot) {
    altTarget = "?mock=1";
    setText(altLinkEl, "Preview in Mock mode");
  } else {
    altTarget = "";
  }
  altLinkEl.hidden = altTarget === "";
  localTagEl.hidden = snapshot?.me?.local !== true;
  setText(localTagEl, snapshot?.me?.open ? "No sign-in" : "This computer");
  signoutEl.hidden = !(source.kind === "http" && !authNeeded && snapshot !== null && snapshot.me?.local !== true);
  signoutEl.setAttribute("aria-label", snapshot?.me ? `Sign out ${snapshot.me.name}` : "Sign out");
  adminOpenEl.hidden = !(source.kind === "http" && !authNeeded && snapshot?.me?.admin === true);
}

/**
 * The sign-in dialog, centred over the map. Live data only, and only when a guardian server is really
 * there: first the privacy notice (once per phone), then the code box. If the server cannot be
 * reached there is nothing to sign in to, so no dialog covers the "Preview in Mock mode" link.
 */
let gateStep = "";
function syncSignIn(): void {
  const live = source.kind === "http";
  const local = snapshot?.me?.local === true; // the computer that runs the bot needs neither a sign-in nor the notice
  const mustAck = live && !privacyAcked() && !local && (authNeeded || snapshot !== null);
  const mustSignIn = live && authNeeded && privacyAcked();
  const step = mustAck ? "privacy" : mustSignIn ? "signin" : "";
  gateEl.hidden = step === "";
  privacyEl.hidden = step !== "privacy";
  connectEl.hidden = step !== "signin";
  if (step !== gateStep) {
    gateStep = step; // move focus into the dialog once per step, not on every poll
    if (step === "privacy") privacyOkEl.focus({ preventScroll: true });
    if (step === "signin") tokenEl.focus({ preventScroll: true });
  }
}

function hideSplash(): void {
  splashEl.hidden = true;
}

function say(message: string): void {
  note = message;
  noteUntil = Date.now() + 5000;
}

function drawFeed(): void {
  renderFeed(feedEl, events, {
    onSelect: (ev) => {
      if (ev.lat === null || ev.lon === null) return;
      setFollowing(false);
      map.setView([ev.lat, ev.lon], Math.max(map.getZoom(), 18));
    },
  });
}

function onSnapshot(s: Snapshot): void {
  hideSplash();
  const first = snapshot?.fix == null;
  snapshot = s;
  if (!s.fix) return;
  const at = L.latLng(s.fix.lat, s.fix.lon);
  if (!marker) {
    markerState = "live";
    marker = L.marker(at, { icon: pinIcon("live"), keyboard: false, interactive: false }).addTo(map);
  }
  marker.setLatLng(at);
  if (first && source.kind === "http") map.setView(at, 17); // a real wearer may be far from the sample area
  if (following) followTo(at);
  render();
}

// ---- the panel: minimized (header only), summary, or full with alerts ----
type SheetState = "peek" | "half" | "full";
const wide = (): boolean => window.innerWidth >= LAPTOP_MIN_WIDTH;
let sheetState: SheetState = wide() ? "full" : "half";
const collapseEl = $<HTMLButtonElement>("collapse");

function setSheet(next: SheetState): void {
  sheetState = next;
  sheetEl.dataset.state = next;
  handleEl.setAttribute("aria-expanded", String(next === "full"));
  handleEl.setAttribute("aria-label", next === "full" ? "Hide alerts" : next === "half" ? "Show alerts" : "Show status");
  collapseEl.setAttribute("aria-expanded", String(next !== "peek"));
  collapseEl.setAttribute("aria-label", next === "peek" ? "Expand panel" : "Minimize panel");
}
const ORDER: SheetState[] = ["peek", "half", "full"];
const step = (by: number): void => setSheet(ORDER[Math.min(2, Math.max(0, ORDER.indexOf(sheetState) + by))]);

// A tap on the handle goes between summary and alerts. Dragging it moves the sheet with the finger,
// and letting go past 40 px goes one position up or down.
let dragStart = 0;
let dragging = false;
let dragged = false;
handleEl.addEventListener("pointerdown", (e) => {
  dragStart = e.clientY;
  dragging = true;
  dragged = false;
  try {
    handleEl.setPointerCapture(e.pointerId);
  } catch {
    /* a synthetic pointer has nothing to capture; a real touch does */
  }
});
handleEl.addEventListener("pointermove", (e) => {
  if (!dragging) return;
  const dy = e.clientY - dragStart;
  if (Math.abs(dy) > 6) dragged = true;
  if (!dragged) return;
  sheetEl.style.transition = "none";
  sheetEl.style.transform = `translateY(${dy > 0 ? dy : dy / 4}px)`; // down follows the finger, up resists
});
const endDrag = (e: PointerEvent): void => {
  if (!dragging) return;
  dragging = false;
  sheetEl.style.transition = "";
  sheetEl.style.transform = "";
  if (!dragged) return;
  const dy = e.clientY - dragStart;
  if (dy < -40) step(1);
  else if (dy > 40) step(-1);
  // a touch drag fires no click, so do not let the flag swallow the next keyboard or mouse activation
  window.setTimeout(() => (dragged = false), 80);
};
handleEl.addEventListener("pointerup", endDrag);
handleEl.addEventListener("pointercancel", endDrag);
handleEl.addEventListener("click", () => {
  if (dragged) {
    dragged = false; // the click that ends a drag is not a tap
    return;
  }
  setSheet(sheetState === "peek" ? "half" : sheetState === "half" ? "full" : "half"); // one step at a time
});
collapseEl.addEventListener("click", () => setSheet(sheetState === "peek" ? "full" : "peek"));
setSheet(sheetState);

// ---- theme: follow the device, or force light or dark with one button ----
type Theme = "system" | "light" | "dark";
const THEME_KEY = "pathguide.theme";
const THEME_NEXT: Record<Theme, Theme> = { system: "light", light: "dark", dark: "system" };
const themeEl = $<HTMLButtonElement>("theme");
function applyTheme(t: Theme): void {
  if (t === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", t);
  themeEl.dataset.mode = t;
  const label = `Theme: ${t}. Tap for ${THEME_NEXT[t]}.`;
  themeEl.setAttribute("aria-label", label);
  themeEl.title = label;
}
function savedTheme(): Theme {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}
themeEl.addEventListener("click", () => {
  const next = THEME_NEXT[(themeEl.dataset.mode as Theme) ?? "system"];
  applyTheme(next);
  try {
    if (next === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, next);
  } catch {
    /* not saved: the choice lasts until the page closes */
  }
});
applyTheme(savedTheme());

// keep the map attribution above the sheet
new ResizeObserver(() => document.documentElement.style.setProperty("--sheet-h", `${sheetEl.offsetHeight}px`)).observe(sheetEl);

async function main(): Promise<void> {
  const forceMock = new URLSearchParams(location.search).get("mock") === "1";
  // Live data is the default. Simulated data only when asked for with ?mock=1, so a guardian never
  // sees a fake wearer just because the server was unreachable for a moment.
  const httpSource = forceMock ? null : new HttpSource();
  source = httpSource ?? new MockSource();

  const isMock = source.kind === "mock";
  if (isMock) hideSplash();
  window.setTimeout(hideSplash, 8000); // never leave someone on the splash if the server says nothing
  if (httpSource) {
    const admin = setupAdmin(httpSource);
    adminOpenEl.addEventListener("click", () => admin.open());
  }
  if (isMock) {
    L.polyline(ROUTE, { className: "route-case", interactive: false }).addTo(map);
    L.polyline(ROUTE, { className: "route", interactive: false }).addTo(map);
    toggleEl.addEventListener("click", () => {
      const resume = toggleEl.textContent === "Restore signal";
      source.setRunning?.(resume);
      toggleEl.textContent = resume ? "Drop signal" : "Restore signal";
    });
  }
  document.querySelectorAll<HTMLButtonElement>("[data-sim]").forEach((btn) =>
    btn.addEventListener("click", () => {
      void Promise.resolve(source.simulate?.(btn.dataset.sim as "sos" | "hazard" | "battery")).catch((e: Error) => say(e.message));
    }),
  );

  altLinkEl.addEventListener("click", () => {
    if (altTarget) location.href = altTarget;
  });
  sosAckEl.addEventListener("click", () => {
    const id = sosAckEl.dataset.id;
    if (id) source.ack(id).catch(() => say("Could not send the acknowledgement. Try again."));
  });
  tokenEl.addEventListener("input", () => {
    const digits = tokenEl.value.replace(/\D/g, "").slice(0, 4);
    if (tokenEl.value !== digits) tokenEl.value = digits;
  });

  connectEl.addEventListener("submit", async (e) => {
    e.preventDefault();
    connectMsgEl.textContent = "Checking...";
    const problem = (await httpSource?.pair(tokenEl.value)) ?? "";
    connectMsgEl.textContent = problem;
    connectMsgEl.title = /reach/i.test(problem) ? NETWORK_HINT : /code/i.test(problem) ? CODE_HINT : "";
    if (!problem) tokenEl.value = "";
  });
  privacyOkEl.addEventListener("click", () => {
    try {
      localStorage.setItem(PRIVACY_KEY, "1");
    } catch {
      /* not saved: the notice shows again next visit */
    }
    syncSignIn();
  });
  signoutEl.addEventListener("click", () => {
    snapshot = null;
    events = [];
    drawFeed();
    void source.signOut?.();
    render();
  });
  syncSignIn();

  source.start({
    onSnapshot,
    onEvents: (list) => {
      events = list;
      drawFeed();
      render();
    },
    onAuthNeeded: (message) => {
      hideSplash();
      authNeeded = true;
      syncSignIn();
      if (message) {
        connectMsgEl.textContent = message; // the 4 s poll must not wipe an error being read
        connectMsgEl.title = /reach/i.test(message) ? NETWORK_HINT : "";
      }
      render();
    },
    onConnection: (ok, message) => {
      hideSplash();
      connected = ok;
      connectionMessage = message ?? "";
      if (authNeeded && (ok || !snapshot)) authNeeded = false; // signed in, or nobody is there to sign in to
      syncSignIn();
      render();
    },
  });
  if (httpSource) startRoutes(httpSource);
  setInterval(render, 1000);
  render();
}

void main();

if ("serviceWorker" in navigator && location.protocol !== "file:") {
  navigator.serviceWorker.register("./sw.js").catch(() => {});
}
