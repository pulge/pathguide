import { test } from "node:test";
import assert from "node:assert/strict";
import { HintedError, NETWORK_HINT, hintFor, statusHint } from "../src/hints.ts";

test("every kind of answer from the bot comes with a reason and where to look", () => {
  for (const status of [400, 403, 404, 405, 500, 502, 503, 504, 418]) {
    const hint = statusHint(status);
    assert.ok(hint.length > 40, String(status));
    assert.match(hint, /bot|owner|admin/i, String(status));
  }
  assert.match(statusHint(404), /T4/);
  assert.match(statusHint(502), /T9/);
  assert.match(statusHint(403), /admin/i);
});

test("a hinted error carries its hint, and a plain error has none", () => {
  assert.equal(hintFor(new HintedError("Cannot reach the bot.", "why")), "why");
  assert.equal(hintFor(new TypeError("Failed to fetch")), "");
  assert.equal(hintFor("not an error"), "");
});

test("a network failure on an Admin call says what happened instead of 'Failed to fetch'", async () => {
  Object.assign(globalThis, { location: { href: "http://127.0.0.1:8787/" } });
  const real = globalThis.fetch;
  try {
    const { HttpSource } = await import("../src/http-source.ts");
    globalThis.fetch = (() => Promise.reject(new TypeError("Failed to fetch"))) as typeof fetch;
    await assert.rejects(new HttpSource().adminSetOffline(120), (e: unknown) => {
      assert.ok(e instanceof HintedError);
      assert.equal((e as Error).message, "Cannot reach the bot.");
      assert.equal(hintFor(e), NETWORK_HINT);
      assert.match(NETWORK_HINT, /not running/);
      assert.match(NETWORK_HINT, /tunnel/);
      assert.match(NETWORK_HINT, /pathguide\.py check/);
      return true;
    });
    globalThis.fetch = (() => Promise.resolve(new Response(JSON.stringify({ ok: false, error: "admins only" }), { status: 403 }))) as typeof fetch;
    await assert.rejects(new HttpSource().adminSetOffline(120), (e: unknown) => {
      assert.equal((e as Error).message, "Admins only.");
      assert.equal(hintFor(e), statusHint(403));
      return true;
    });
  } finally {
    globalThis.fetch = real;
  }
});
