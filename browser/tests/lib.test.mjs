import { test } from "node:test";
import assert from "node:assert/strict";
import { rulesFromBlocked, isBlockedUrl, validateLayout, STARTER, RULE_BASE, MAX_RULES } from "../extension/lib.js";

const PAGE = "chrome-extension://abc/realign.html";
const ok = (names) => ({ ok: true, names, until: {} });

test("one plain rule per site: urlFilter plus extensionPath (Safari-engine browsers drop regex redirects)", () => {
  const rules = rulesFromBlocked(ok(["www.reddit.com", "reddit.com", "beeg.com"]));
  assert.deepEqual(rules, [
    { id: RULE_BASE, priority: 1, action: { type: "redirect", redirect: { extensionPath: "/realign.html?from=beeg.com" } },
      condition: { urlFilter: "||beeg.com^", resourceTypes: ["main_frame"] } },
    { id: RULE_BASE + 1, priority: 1, action: { type: "redirect", redirect: { extensionPath: "/realign.html?from=reddit.com" } },
      condition: { urlFilter: "||reddit.com^", resourceTypes: ["main_frame"] } },
  ]);
});

test("a name under another blocked name gets no rule of its own", () => {
  const rules = rulesFromBlocked(ok(["a.example.com", "example.com", "notexample.com"]));
  assert.deepEqual(rules.map((r) => r.condition.urlFilter), ["||example.com^", "||notexample.com^"]);
});

test("rules stay under the browser's dynamic rule cap", () => {
  const names = Array.from({ length: 6000 }, (_, i) => `n${i}.test`);
  assert.equal(rulesFromBlocked(ok(names)).length, MAX_RULES);
});

test("rules drop a name that is no longer blocked", () => {
  assert.equal(rulesFromBlocked(ok([]), PAGE).length, 0);
});

test("bad answers give null, so the caller keeps the old rules", () => {
  assert.equal(rulesFromBlocked(null, PAGE), null);
  assert.equal(rulesFromBlocked({ ok: false, error: "x" }, PAGE), null);
  assert.equal(rulesFromBlocked({ ok: true, names: "reddit.com" }, PAGE), null);
});

test("names that are not plain hostnames are skipped", () => {
  const rules = rulesFromBlocked(ok(["good.com", "bad/../x", "", 7, "UP.com"]), PAGE);
  assert.deepEqual(rules.map((r) => r.condition.urlFilter), ["||good.com^"]);
});

test("rule matches subdomains (requestDomains semantics)", () => {
  assert.ok(isBlockedUrl("https://m.reddit.com/r/x", ["reddit.com"]));
  assert.ok(!isBlockedUrl("https://notreddit.com/", ["reddit.com"]));
});

test("starter layout is valid", () => {
  assert.equal(validateLayout(STARTER, []).ok, true);
});

test("a blocked site cannot be a tile", () => {
  const r = validateLayout({ version: 1, tiles: [{ id: "a", kind: "site", title: "R", url: "https://www.reddit.com/" }] }, ["reddit.com"]);
  assert.equal(r.ok, false);
  assert.match(r.error, /blocked/);
});

test("import refuses bad files as a whole", () => {
  const bad = [
    null, [], { version: 2, tiles: [] }, { version: 1, tiles: "x" },
    { version: 1, tiles: [{ id: "a", kind: "site", title: "x", url: "javascript:alert(1)" }] },
    { version: 1, tiles: [{ id: "a", kind: "app", title: "x", app: "../../bin/sh" }] },
    { version: 1, tiles: [{ id: "a", kind: "app", title: "x", app: "Notes/x" }] },
    { version: 1, tiles: [{ id: "a", kind: "note", title: "x", text: "y".repeat(501) }] },
    { version: 1, tiles: [{ id: "a", kind: "note", title: "t".repeat(61), text: "" }] },
    { version: 1, tiles: [{ id: "a", kind: "widget", title: "x" }] },
    { version: 1, tiles: Array.from({ length: 61 }, (_, i) => ({ id: "n" + i, kind: "note", title: "x", text: "" })) },
    { version: 1, tiles: [{ id: "a", kind: "note", title: "x", text: "" }, { id: "a", kind: "note", title: "y", text: "" }] },
  ];
  for (const b of bad) assert.equal(validateLayout(b, []).ok, false, JSON.stringify(b)?.slice(0, 80));
});

test("a good layout comes back clean, without extra keys", () => {
  const r = validateLayout({ version: 1, tiles: [{ id: "a", kind: "app", title: "Notes", app: "Notes", evil: 1 }] }, []);
  assert.equal(r.ok, true);
  assert.deepEqual(r.layout.tiles[0], { id: "a", kind: "app", title: "Notes", app: "Notes" });
});

import { refresh } from "../extension/refresh.js";

function fakeApi(answer) {
  const calls = { set: [], saved: [] };
  return {
    calls,
    api: {
      pageUrl: PAGE,
      send: async () => { if (answer instanceof Error) throw answer; return answer; },
      getRules: async () => [{ id: 1000 }, { id: 1001 }],
      setRules: async (u) => calls.set.push(u),
      save: async (o) => calls.saved.push(o),
    },
  };
}

test("updates rules from a good answer", async () => {
  const { api, calls } = fakeApi(ok(["reddit.com"]));
  assert.equal(await refresh(api), "updated");
  assert.deepEqual(calls.set[0].removeRuleIds, [1000, 1001]);
  assert.equal(calls.set[0].addRules.length, 1);
  assert.equal(calls.saved[0].blocked.names[0], "reddit.com");
});

test("keeps last rules when helper fails", async () => {
  for (const answer of [new Error("no host"), { ok: false, error: "down" }]) {
    const { api, calls } = fakeApi(answer);
    assert.equal(await refresh(api), "kept");
    assert.equal(calls.set.length, 0);
  }
});

import { opensAtText } from "../extension/lib.js";

test("opens-at text: same day, other day, permanent", () => {
  const now = new Date(2026, 10, 30, 9, 30);           // Monday 09:30 local
  assert.equal(opensAtText("2026-11-30T17:00", now), "It opens at 17:00.");
  assert.equal(opensAtText("2026-12-01T07:00", now), "It opens Tuesday at 07:00.");
  assert.equal(opensAtText(null, now), "");
  assert.equal(opensAtText("garbage", now), "");
});
