const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const Core = require("../src/shared/core.js");
const content = fs.readFileSync(require.resolve("../src/content/content.js"), "utf8");

const user = (muting) => ({ id_str: "123", screen_name: "alpha", muting });
const relationship = (muting, source = "viewer", target = "alpha") => ({
  relationship: { source: { screen_name: source, muting }, target: { id_str: "123", screen_name: target } }
});

async function run(plans, { action = "mute", userId = "", changeViewerAt = 0, expectedViewer = "viewer", queueItemId, bindError } = {}) {
  let listener;
  let viewer = "viewer";
  const requests = [];
  const messages = [];
  const context = {
    XMuteCore: Core,
    XMuteStorage: { getState: () => new Promise(() => {}) },
    ResizeObserver: class { observe() {} },
    location: { pathname: "/alpha" },
    document: { cookie: "ct0=test-csrf", documentElement: { lang: "en" },
      querySelector: () => ({ getAttribute: () => `/${viewer}` }) },
    chrome: {
      storage: { onChanged: { addListener() {} } },
      runtime: { onMessage: { addListener(fn) { listener = fn; } },
        sendMessage: async (message) => {
          messages.push(message);
          if (message.type === "BIND_QUEUE_VIEWER" && bindError) return { ok: false, error: bindError };
          return { ok: true };
        } }
    },
    URLSearchParams, AbortSignal,
    setTimeout: (fn) => { fn(); },
    fetch: async (url, init) => {
      requests.push({ url, ...init });
      if (requests.length === changeViewerAt) viewer = "another_viewer";
      const plan = plans.shift();
      assert.ok(plan, `unexpected request: ${url}`);
      if (plan.error) throw new TypeError(plan.error);
      return { ok: (plan.status || 200) < 400, status: plan.status || 200,
        json: async () => { if (plan.invalidJson) throw new SyntaxError(); return plan.payload; } };
    }
  };
  vm.runInNewContext(content, context);
  const result = await new Promise((resolve) => listener({
    type: action === "mute" ? "PROCESS_PROFILE_MUTE" : "PROCESS_PROFILE_UNMUTE",
    handle: "alpha", userId, viewer: expectedViewer, queueItemId
  }, {}, resolve));
  return { result, requests, messages };
}

test("stale mutation snapshot is confirmed by the relationship before recording a mute", async () => {
  const { result, requests, messages } = await run([{ payload: user(false) }, { payload: relationship(true) }]);
  assert.equal(result.ok, true);
  assert.equal(result.userId, "123");
  assert.equal(requests.length, 2);
  const url = new URL(requests[1].url);
  assert.equal(url.pathname, "/i/api/1.1/friendships/show.json");
  assert.equal(url.searchParams.get("source_screen_name"), "viewer");
  assert.equal(url.searchParams.get("target_id"), "123");
  assert.equal(requests[1].cache, "no-store");
  assert.equal(requests[1].credentials, "include");
  assert.equal(requests[1].headers["x-csrf-token"], "test-csrf");
  assert.equal(messages[0].type, "RECORD_MUTE");
});

test("unmute uses the same verification and preserves the stable user ID", async () => {
  const { result, requests, messages } = await run([{ payload: user(true) }, { payload: relationship(false) }], { action: "unmute", userId: "123" });
  assert.equal(result.ok, true);
  assert.equal(new URL(requests[1].url).searchParams.get("target_id"), "123");
  assert.equal(messages[0].type, "RECORD_UNMUTE");
});

test("a clear response for the requested user completes without extra requests", async () => {
  const { result, requests } = await run([{ payload: user(true) }]);
  assert.equal(result.ok, true);
  assert.equal(requests.length, 1);
});

test("verification waits for a delayed relationship update without repeating the mutation", async () => {
  const { result, requests } = await run([{ payload: user(false) }, { payload: relationship(false) }, { payload: relationship(true) }]);
  assert.equal(result.ok, true);
  assert.equal(requests.filter((request) => request.method === "POST").length, 1);
  assert.equal(requests.length, 3);
});

for (const payload of [{}, null, { id_str: "999", screen_name: "other", muting: true }, { ...user(true), muting: undefined }]) {
  test(`ambiguous mutation response requires verification: ${JSON.stringify(payload)}`, async () => {
    const { result, requests } = await run([{ payload }, { payload: relationship(true) }]);
    assert.equal(result.ok, true);
    assert.equal(requests.length, 2);
  });
}

test("a malformed successful mutation response is verified", async () => {
  const { result } = await run([{ invalidJson: true }, { payload: relationship(true) }]);
  assert.equal(result.ok, true);
});

for (const state of [false, null, "true"]) {
  test(`unconfirmed relationship creates no local mute record: ${state}`, async () => {
    const { result, requests, messages } = await run([{ payload: user(false) }, ...Array.from({ length: 3 }, () => ({ payload: relationship(state) }))]);
    assert.equal(result.ok, false);
    assert.match(result.error, state === false ? /still reports.*unmuted/ : /incomplete data/);
    assert.equal(requests.length, 4);
    assert.equal(messages.length, 0);
  });
}

test("a reassigned handle cannot redirect the mute record or Undo to another ID", async () => {
  const other = relationship(true);
  other.relationship.target.id_str = "456";
  const { result, requests, messages } = await run([{ payload: user(false) }, ...Array(3).fill({ payload: other })]);
  assert.equal(result.ok, false);
  assert.equal(messages.length, 0);
  assert.ok(requests.slice(1).every((r) => new URL(r.url).searchParams.get("target_id") === "123"));
});

test("an unrelated mutation snapshot leaves verification scoped to the requested handle", async () => {
  const snapshot = { id_str: "999", screen_name: "another", muting: true };
  const { result, requests } = await run([{ payload: snapshot }, { payload: relationship(true) }]);
  assert.equal(result.userId, "123");
  assert.equal(new URL(requests[1].url).searchParams.get("target_screen_name"), "alpha");
});

for (const payload of [relationship(true, "someone_else"), relationship(true, "viewer", "someone_else")]) {
  test(`relationship must match both accounts: ${JSON.stringify(payload)}`, async () => {
    const { result, messages } = await run([{ payload: {} }, ...Array.from({ length: 3 }, () => ({ payload }))]);
    assert.equal(result.ok, false);
    assert.equal(messages.length, 0);
  });
}

test("a queued mute records the live viewer before the first write", async () => {
  const options = { expectedViewer: "", queueItemId: "item-1" };
  const { result, messages } = await run([{ payload: user(true) }], options);
  assert.equal(result.ok, true);
  assert.deepEqual(messages.map((entry) => entry.type), ["BIND_QUEUE_VIEWER", "RECORD_MUTE"]);
  assert.equal(messages[0].viewer, "viewer");
  assert.equal(messages[0].queueItemId, "item-1");
  const blocked = await run([], { ...options, bindError: "Queue stopped" });
  assert.equal(blocked.result.error, "Queue stopped");
  assert.equal(blocked.requests.length, 0);
});

test("a queued retry requires the viewer who initiated the mute", async () => {
  const { result, requests, messages } = await run([], { expectedViewer: "original", queueItemId: "item-1" });
  assert.match(result.error, /Sign in to X as @original/);
  assert.equal(requests.length, 0);
  assert.equal(messages.length, 0);
});

for (const plan of [{ status: 401, payload: { errors: [{ message: "Session expired" }] } }, { status: 429, payload: { errors: [{ message: "Rate limit" }] } }, { error: "Network failed" }, { invalidJson: true }]) {
  test(`verification failure reports uncertainty and preserves records: ${JSON.stringify(plan)}`, async () => {
    const { result, requests, messages } = await run([{ payload: user(false) }, plan]);
    assert.equal(result.ok, false);
    assert.match(result.error, /may have applied.*verification/i);
    assert.equal(requests.length, 2);
    assert.equal(messages.length, 0);
  });
}

for (const changeViewerAt of [1, 2]) {
  test(`account switch during request ${changeViewerAt} prevents recording`, async () => {
    const { result, messages } = await run([{ payload: user(false) }, { payload: relationship(true) }], { changeViewerAt });
    assert.equal(result.ok, false);
    assert.match(result.error, /Sign in to X as @viewer/);
    assert.equal(messages.length, 0);
  });
}

test("mutation API errors retain their specific detail and skip verification", async () => {
  const { result, requests } = await run([{ payload: { errors: [{ message: "Action restricted" }] } }]);
  assert.equal(result.ok, false);
  assert.equal(result.error, "Action restricted");
  assert.equal(requests.length, 1);
});
