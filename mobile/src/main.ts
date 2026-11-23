import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "./style.css";
import { MockWalker, ROUTE, type Fix } from "./mock";

const TICK_S = 2; // seconds between mock fixes
const STALE_AFTER_MS = 3 * TICK_S * 1000; // a pin older than this is shown as stale

const map = L.map("map");
map.fitBounds(L.latLngBounds(ROUTE), { padding: [30, 30] });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);
L.polyline(ROUTE, { color: "#0b5fff", weight: 3, opacity: 0.5, dashArray: "6 8" }).addTo(map);

const pinIcon = (stale: boolean) =>
  L.divIcon({ className: "", html: `<div class="pin${stale ? " stale" : ""}"></div>`, iconSize: [18, 18] });
const marker = L.marker(ROUTE[0], { icon: pinIcon(false), keyboard: false }).addTo(map);

const statusEl = document.getElementById("status") as HTMLElement;
const toggleEl = document.getElementById("toggle") as HTMLButtonElement;

const walker = new MockWalker();
let last: Fix | null = null;
let running = true;
let wasStale = false;

function onFix(fix: Fix): void {
  last = fix;
  marker.setLatLng([fix.lat, fix.lon]);
  if (!map.getBounds().pad(-0.2).contains([fix.lat, fix.lon])) map.panTo([fix.lat, fix.lon]);
}

function render(): void {
  if (!last) return;
  const age = Date.now() - last.ts;
  const stale = age > STALE_AFTER_MS;
  if (stale !== wasStale) {
    marker.setIcon(pinIcon(stale));
    wasStale = stale;
  }
  const secs = Math.round(age / 1000);
  const batt = last.battery === null ? "unknown" : `${last.battery}%`;
  statusEl.className = stale ? "stale" : "";
  statusEl.textContent = stale
    ? `No update for ${secs}s. Showing last known position. Battery ${batt}.`
    : `Last update ${secs}s ago | Battery ${batt}`;
}

onFix(walker.step(0));
setInterval(() => running && onFix(walker.step(TICK_S)), TICK_S * 1000);
setInterval(render, 1000);
render();

toggleEl.addEventListener("click", () => {
  running = !running;
  toggleEl.textContent = running ? "Stop updates" : "Resume updates";
});

if ("serviceWorker" in navigator && location.protocol !== "file:") {
  navigator.serviceWorker.register("./sw.js").catch(() => {});
}
