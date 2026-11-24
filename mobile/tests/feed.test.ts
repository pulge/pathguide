import { test } from "node:test";
import assert from "node:assert/strict";
import { Feed, describe } from "../src/feed.ts";

const fix = { v: 1 as const, ts: 1, lat: 14.5976, lon: 121.0344, accuracy_m: null, battery: 80, source: "mock" as const };

test("a repeated hazard of the same kind inside the window is kept out of the feed", () => {
  const feed = new Feed(() => {});
  assert.ok(feed.add("hazard", fix, { hazard: "obstacle_close", distance_cm: 90 }));
  assert.equal(feed.add("hazard", fix, { hazard: "obstacle_close", distance_cm: 80 }), null);
  assert.equal(feed.events.length, 1);
});

test("hazards guessed by the camera AI are worded as guesses, and the LiDAR obstacle keeps its distance", () => {
  const feed = new Feed(() => {});
  const vehicle = feed.add("hazard", fix, { hazard: "vehicle_ahead" });
  const stairs = feed.add("hazard", fix, { hazard: "stairs_ahead" });
  const crowd = feed.add("hazard", fix, { hazard: "crowd_ahead" });
  const near = feed.add("hazard", fix, { hazard: "obstacle_close", distance_cm: 90 });
  assert.ok(vehicle && stairs && crowd && near);
  assert.equal(describe(vehicle), "Possible vehicle nearby (camera AI guess)");
  assert.equal(describe(stairs), "Possible stairs or a drop ahead (camera AI guess)");
  assert.equal(describe(crowd), "Possible crowd ahead (camera AI guess)");
  assert.equal(describe(near), "Obstacle warning: about 90 cm ahead");
});

test("SOS, offline and online are never suppressed", () => {
  const feed = new Feed(() => {});
  feed.add("sos", fix);
  feed.add("sos", fix);
  feed.add("offline", fix);
  feed.add("online", fix);
  assert.equal(feed.events.length, 4);
});

test("acknowledging an SOS records who, adds a sos_ack event, and works only once", () => {
  const feed = new Feed(() => {});
  const sos = feed.add("sos", fix)!;
  assert.equal(sos.severity, "critical");
  feed.ack(sos.id, "Ana", fix);
  assert.equal(sos.ack?.by, "Ana");
  assert.equal(feed.events[0].type, "sos_ack");
  feed.ack(sos.id, "Ben", fix);
  assert.equal(sos.ack?.by, "Ana");
  assert.equal(feed.events.filter((e) => e.type === "sos_ack").length, 1);
});

test("only an SOS can be acknowledged", () => {
  const feed = new Feed(() => {});
  const ev = feed.add("offline", fix)!;
  feed.ack(ev.id, "Ana", fix);
  assert.equal(ev.ack, null);
});

test("events are newest first, ids are unique, and text never invents a position", () => {
  const feed = new Feed(() => {});
  const a = feed.add("low_battery", null, { pct: 15 })!;
  const b = feed.add("online", null)!;
  assert.deepEqual(feed.events.map((e) => e.id), [b.id, a.id]);
  assert.notEqual(a.id, b.id);
  assert.equal(a.lat, null);
  assert.equal(describe(a), "Battery is low (15%)");
});
