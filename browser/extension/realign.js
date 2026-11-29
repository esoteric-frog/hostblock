import { HOST, STARTER, isBlockedUrl, newTileId, opensAtText, validateLayout } from "./lib.js";
import { applyGlass } from "./glass.js";

// Refuse to run inside a frame: any website can embed a web-accessible page,
// and a hidden frame could trick clicks on Remove or an app tile.
if (window.top !== window) {
  document.documentElement.replaceChildren();
  throw new Error("realign.html refuses to run in a frame");
}

const $ = (id) => document.getElementById(id);
const MAX_IMPORT = 200 * 1024;
let layout = STARTER;
let names = [];
let editing = false;
let icons = {};      // app name -> data URL, cached in storage
let unglass = [];    // undo functions for the tiles' liquid glass

function say(text) { $("message").textContent = text; }

// Edits check structure only; a site that became blocked later stays in the
// layout and renders as "Blocked now". The add form and import refuse blocked sites.
async function save(next, blockedNames = [], redraw = true) {
  const checked = validateLayout(next, blockedNames);
  if (!checked.ok) { say(checked.error); return false; }
  layout = checked.layout;
  await chrome.storage.local.set({ layout });
  if (redraw) render();
  return true;
}

// The Mac apps the helper can open, asked for once per page.
let appList = null;
async function loadApps() {
  if (!appList) {
    try {
      const r = await chrome.runtime.sendNativeMessage(HOST, { cmd: "apps" });
      appList = r && r.ok && Array.isArray(r.apps) ? r.apps.filter((a) => typeof a === "string") : [];
    } catch {
      appList = [];
    }
  }
  return appList;
}

/** Fill an app <select>; a current app missing from the list stays chosen. */
async function fillApps(select, current = "") {
  const apps = await loadApps();
  const names = current && !apps.includes(current) ? [current, ...apps] : apps;
  select.replaceChildren(new Option("Choose an app", ""), ...names.map((a) => new Option(a, a)));
  select.value = current;
  if (!apps.length) say("The app list is empty: is the hostblock helper installed?");
}

async function openApp(app) {
  try {
    const r = await chrome.runtime.sendNativeMessage(HOST, { cmd: "open", app });
    if (!r || !r.ok) say((r && r.error) || "That app did not open.");
  } catch {
    say("The hostblock helper is not installed.");
  }
}

function move(i, step) {
  const tiles = [...layout.tiles];
  const j = i + step;
  if (j < 0 || j >= tiles.length) return;
  [tiles[i], tiles[j]] = [tiles[j], tiles[i]];
  save({ version: 1, tiles });
}

const ICONS = {
  site: "M8 2.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11zM2.5 8h11M8 2.5c2 2 2 9 0 11M8 2.5c-2 2-2 9 0 11",
  app: "M5.5 2.5h5a3 3 0 0 1 3 3v5a3 3 0 0 1-3 3h-5a3 3 0 0 1-3-3v-5a3 3 0 0 1 3-3z",
};

function kindLabel(kind, text) {
  const span = document.createElement("span");
  span.className = "tile-kind";
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[kind]);
  svg.append(path);
  span.append(svg, text);
  return span;
}

// A note is edited in place: its fields already show the new text, so saving
// does not redraw (a redraw would take the cursor out of the next field).
function updateTile(i, change) {
  const tiles = layout.tiles.map((t, k) => (k === i ? { ...t, ...change } : t));
  return save({ version: 1, tiles }, [], false);
}

function tileNode(t, i) {
  const el = document.createElement("article");
  el.className = "tile";
  el.dataset.kind = t.kind;
  el.dataset.index = String(i);

  const title = document.createElement("h2");
  title.textContent = t.title;
  if (t.kind === "site" && isBlockedUrl(t.url, names)) {
    el.classList.add("is-blocked");
    el.append(title);
    const sub = document.createElement("p");
    sub.className = "tile-sub";
    sub.textContent = "Blocked now";
    el.append(sub);
  } else if (t.kind === "site") {
    const a = document.createElement("a");
    a.href = t.url;
    a.className = "tile-link";
    a.append(kindLabel("site", "Website"), title);
    const host = document.createElement("p");
    host.className = "tile-sub";
    host.textContent = new URL(t.url).hostname.replace(/^www\./, "");
    a.append(host);
    el.append(a);
  } else if (t.kind === "app") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "tile-link";
    const img = document.createElement("img");
    img.className = "tile-icon";
    img.alt = "";
    img.width = 48;
    img.height = 48;
    if (icons[t.app]) img.src = icons[t.app];
    else img.dataset.pending = t.app;
    b.append(img, title);
    const sub = document.createElement("p");
    sub.className = "tile-sub";
    sub.textContent = "Open app";
    b.append(sub);
    b.addEventListener("click", () => openApp(t.app));
    el.append(b);
    if (editing) {
      const pick = document.createElement("select");
      pick.className = "app-pick";
      pick.setAttribute("aria-label", "App to open");
      fillApps(pick, t.app);
      pick.addEventListener("change", () => {
        if (!pick.value) return;
        const title = t.title === t.app ? pick.value : t.title;
        save({ version: 1, tiles: layout.tiles.map((x, k) => (k === i ? { ...x, app: pick.value, title } : x)) });
      });
      el.append(pick);
    }
  } else if (editing) {
    const head = document.createElement("input");
    head.className = "note-title";
    head.maxLength = 60;
    head.placeholder = "Title (optional)";
    head.value = t.title;
    head.setAttribute("aria-label", "Note title");
    head.addEventListener("change", () => updateTile(i, { title: head.value.trim() }));
    const area = document.createElement("textarea");
    area.className = "note-input";
    area.maxLength = 500;
    area.rows = 4;
    area.value = t.text;
    area.setAttribute("aria-label", "Note text");
    area.addEventListener("change", () => updateTile(i, { text: area.value }));
    el.append(head, area);
  } else {
    if (t.title) el.append(title);
    const p = document.createElement("p");
    p.className = "tile-text";
    p.textContent = t.text;
    el.append(p);
  }

  if (editing) {
    el.draggable = true;
    const bar = document.createElement("div");
    bar.className = "tile-edit";
    for (const [label, fn] of [
      ["Move up", () => move(i, -1)],
      ["Move down", () => move(i, 1)],
      ["Remove", () => save({ version: 1, tiles: layout.tiles.filter((_, k) => k !== i) })],
    ]) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.addEventListener("click", fn);
      bar.append(b);
    }
    el.append(bar);
    el.addEventListener("dragstart", (e) => e.dataTransfer.setData("text/plain", String(i)));
    el.addEventListener("dragover", (e) => e.preventDefault());
    el.addEventListener("drop", (e) => {
      e.preventDefault();
      const raw = e.dataTransfer.getData("text/plain");
      const from = Number(raw);
      if (!/^\d+$/.test(raw) || from >= layout.tiles.length || from === i) return;
      const tiles = [...layout.tiles];
      const [moved] = tiles.splice(from, 1);
      tiles.splice(i, 0, moved);
      save({ version: 1, tiles });
    });
  }
  return el;
}

// Ask the helper once per app for its own icon, then keep it in storage.
async function loadIcons() {
  const wanted = [...new Set(layout.tiles.filter((t) => t.kind === "app" && !icons[t.app]).map((t) => t.app))];
  if (!wanted.length) return;
  for (const app of wanted) {
    try {
      const r = await chrome.runtime.sendNativeMessage(HOST, { cmd: "icon", app });
      if (r && r.ok && typeof r.png === "string" && /^[A-Za-z0-9+/=]+$/.test(r.png)) icons[app] = `data:image/png;base64,${r.png}`;
    } catch { return; }   // no helper: keep the plain look
  }
  const keep = new Set(layout.tiles.filter((t) => t.kind === "app").map((t) => t.app));
  icons = Object.fromEntries(Object.entries(icons).filter(([k]) => keep.has(k)));
  await chrome.storage.local.set({ icons });
  for (const img of document.querySelectorAll("img.tile-icon[data-pending]")) {
    const src = icons[img.dataset.pending];
    if (src) { img.src = src; delete img.dataset.pending; }
  }
}

function render() {
  const grid = $("grid");
  grid.replaceChildren(...layout.tiles.map(tileNode));
  if (!layout.tiles.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No tiles yet. Choose Edit, then Add a tile.";
    grid.append(empty);
  }
  document.body.classList.toggle("editing", editing);
  for (const u of unglass) u();
  unglass = [...grid.querySelectorAll(".tile")].map((el) => applyGlass(el));
  loadIcons();
  $("edit-toggle").textContent = editing ? "Done" : "Edit";
  $("edit-toggle").setAttribute("aria-pressed", String(editing));
  for (const id of ["add-tile", "export", "import-label"]) $(id).hidden = !editing;
}

function showForm(show) {
  const form = $("tile-form");
  form.hidden = !show;
  if (show) { form.reset(); syncKind(); form.elements.title.focus(); }
}

function syncKind() {
  const kind = $("tile-form").elements.kind.value;
  for (const l of $("tile-form").querySelectorAll("label[data-for]")) l.hidden = l.dataset.for !== kind;
  if (kind === "app") fillApps($("tile-form").elements.app);
}

async function addFromForm(e) {
  e.preventDefault();
  const f = e.target.elements;
  const kind = f.kind.value;
  const tile = { id: newTileId(), kind, title: f.title.value.trim() };
  if (kind === "site") tile.url = f.url.value.trim();
  if (kind === "app") {
    if (!f.app.value) { say("Choose an app."); return; }
    tile.app = f.app.value;
    tile.title ||= tile.app;
  }
  if (kind === "note") tile.text = f.text.value;
  if (kind !== "note" && !tile.title) { say("Give the tile a title."); return; }
  if (kind === "note" && !tile.text.trim()) { say("Write the note text."); return; }
  if (kind === "site" && isBlockedUrl(tile.url, names)) { say("That site is blocked, so it cannot be a tile."); return; }
  if (await save({ version: 1, tiles: [...layout.tiles, tile] })) { showForm(false); say("Tile added."); }
}

function exportLayout() {
  const blob = new Blob([JSON.stringify(layout, null, 2) + "\n"], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "hostblock-layout.json";
  a.click();
  URL.revokeObjectURL(a.href);
}

async function importLayout(e) {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  if (file.size > MAX_IMPORT) { say("That file is too large to be a layout."); return; }
  let obj;
  try { obj = JSON.parse(await file.text()); } catch { say("That file is not a layout file."); return; }
  if (await save(obj, names)) say("Layout imported.");
}

async function start() {
  const from = new URLSearchParams(location.search).get("from") || "";
  const store = await chrome.storage.local.get(["layout", "blocked", "icons"]);
  icons = store.icons && typeof store.icons === "object" ? store.icons : {};
  names = (store.blocked && Array.isArray(store.blocked.names)) ? store.blocked.names : [];
  chrome.storage.onChanged.addListener((change, area) => {
    if (area !== "local" || !change.blocked) return;
    const next = change.blocked.newValue;
    names = next && Array.isArray(next.names) ? next.names : [];
    render();
  });
  if (from) {
    $("blocked-name").textContent = `${from.replace(/^www\./, "")} is blocked`;
    document.title = `${from.replace(/^www\./, "")} is blocked`;
  }
  const opens = opensAtText(store.blocked && store.blocked.until ? store.blocked.until[from] : null);
  $("opens-at").textContent = opens;
  $("opens-at").hidden = !opens;

  const saved = store.layout ? validateLayout(store.layout, []) : null;
  layout = saved && saved.ok ? saved.layout : STARTER;

  $("edit-toggle").addEventListener("click", () => { editing = !editing; showForm(false); render(); });
  $("add-tile").addEventListener("click", () => showForm(true));
  $("tile-cancel").addEventListener("click", () => showForm(false));
  $("tile-form").addEventListener("submit", addFromForm);
  $("tile-form").elements.kind.addEventListener("change", syncKind);
  $("export").addEventListener("click", exportLayout);
  $("import").addEventListener("change", importLayout);
  render();
  applyGlass(document.querySelector(".intro"));
  setTimeout(() => document.body.classList.add("settled"), 700);
}

start();
