// Pure logic shared by the service worker, the page and the tests.
export const RULE_BASE = 1000;
const HOST_RE = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/;
const APP_RE = /^[A-Za-z0-9 ._-]{1,60}$/;
const MAX_TILES = 60, MAX_TITLE = 60, MAX_NOTE = 500;

// ponytail: names past MAX_RULES get no redirect (still blocked by /etc/hosts,
// they show the plain error); Chrome allows 5000 dynamic rules.
export const MAX_RULES = 4500;

/** hostblock's `blocked` answer -> DNR rules, or null when the answer is bad.
 * One plain rule per site (urlFilter "||name^" covers its subdomains), with an
 * extensionPath redirect: Safari-engine browsers that run Chrome extensions
 * drop rules that mix a site list, a regex and a regexSubstitution. */
export function rulesFromBlocked(resp) {
  if (!resp || resp.ok !== true || !Array.isArray(resp.names)) return null;
  const names = [...new Set(resp.names.filter((n) => typeof n === "string" && HOST_RE.test(n)))].sort();
  const roots = names.filter((n) => !names.some((p) => n.endsWith("." + p)));
  return roots.slice(0, MAX_RULES).map((name, i) => ({
    id: RULE_BASE + i,
    priority: 1,
    action: { type: "redirect", redirect: { extensionPath: `/realign.html?from=${name}` } },
    condition: { urlFilter: `||${name}^`, resourceTypes: ["main_frame"] },
  }));
}

/** Same matching as the rules' urlFilter "||name^": the name itself or any subdomain. */
export function isBlockedUrl(url, names) {
  let host;
  try { host = new URL(url).hostname.toLowerCase(); } catch { return false; }
  return names.some((n) => host === n || host.endsWith("." + n));
}

function cleanTile(t, names, seen) {
  if (!t || typeof t !== "object") return "a tile is not an object";
  const { id, kind, title } = t;
  if (typeof id !== "string" || !id || id.length > 40 || seen.has(id)) return "a tile has a missing or repeated id";
  seen.add(id);
  if (typeof title !== "string" || title.length > MAX_TITLE) return `a title is longer than ${MAX_TITLE} characters`;
  if (kind === "site") {
    let u;
    try { u = new URL(t.url); } catch { return `"${title}" has no valid web address`; }
    if (u.protocol !== "https:" && u.protocol !== "http:") return `"${title}" is not a web address`;
    if (isBlockedUrl(u.href, names)) return `"${title}" is a blocked site`;
    return { id, kind, title, url: u.href };
  }
  if (kind === "app") {
    if (typeof t.app !== "string" || !APP_RE.test(t.app) || t.app.startsWith(".")) return `"${title}" has an app name that is not allowed`;
    return { id, kind, title, app: t.app };
  }
  if (kind === "note") {
    if (typeof t.text !== "string" || t.text.length > MAX_NOTE) return `a note is longer than ${MAX_NOTE} characters`;
    return { id, kind, title, text: t.text };
  }
  return "a tile has an unknown kind";
}

/** Checks a whole layout. One bad tile refuses the whole file. */
export function validateLayout(obj, names) {
  if (!obj || typeof obj !== "object" || Array.isArray(obj) || obj.version !== 1 || !Array.isArray(obj.tiles)) {
    return { ok: false, error: "This is not a hostblock layout file." };
  }
  if (obj.tiles.length > MAX_TILES) return { ok: false, error: `A layout holds at most ${MAX_TILES} tiles.` };
  const seen = new Set(), tiles = [];
  for (const t of obj.tiles) {
    const c = cleanTile(t, names, seen);
    if (typeof c === "string") return { ok: false, error: c.charAt(0).toUpperCase() + c.slice(1) + "." };
    tiles.push(c);
  }
  return { ok: true, layout: { version: 1, tiles } };
}

export const HOST = "io.github.esoteric_frog.hostblock";

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** hostblock's local `YYYY-MM-DDTHH:MM` -> "It opens at 17:00." ("" when permanent or bad). */
export function opensAtText(iso, now = new Date()) {
  const m = typeof iso === "string" && /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(iso);
  if (!m) return "";
  const when = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  const time = `${m[4]}:${m[5]}`;
  return when.toDateString() === now.toDateString()
    ? `It opens at ${time}.`
    : `It opens ${WEEKDAYS[when.getDay()]} at ${time}.`;
}

export function newTileId() {
  return Math.random().toString(36).slice(2, 10);
}

export const STARTER = {
  version: 1,
  tiles: [
    { id: "s1", kind: "note", title: "", text: "You blocked this to get your time back. What would you rather do right now?" },
    { id: "s2", kind: "site", title: "Wikipedia", url: "https://en.wikipedia.org/" },
    { id: "s3", kind: "app", title: "Notes", app: "Notes" },
  ],
};
