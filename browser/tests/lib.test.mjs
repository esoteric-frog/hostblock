import { test } from "node:test";
import assert from "node:assert/strict";
import { rulesFromBlocked, isBlockedUrl, validateLayout, STARTER, RULE_BASE } from "../extension/lib.js";

const PAGE = "chrome-extension://abc/realign.html";
const ok = (names) => ({ ok: true, names, until: {} });

test("one main_frame redirect rule per name", () => {
  const rules = rulesFromBlocked(ok(["reddit.com", "www.reddit.com"]), PAGE);
  assert.equal(rules.length, 2);
  assert.deepEqual(rules[0].condition, { requestDomains: ["reddit.com"], resourceTypes: ["main_frame"] });
  assert.equal(rules[0].action.redirect.url, PAGE + "?from=reddit.com");
  assert.equal(rules[0].id, RULE_BASE);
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
  assert.deepEqual(rules.map((r) => r.condition.requestDomains[0]), ["good.com"]);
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
