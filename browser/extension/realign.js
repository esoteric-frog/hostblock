import { HOST, STARTER, isBlockedUrl, newTileId, opensAtText, validateLayout } from "./lib.js";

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

function say(text) { $("message").textContent = text; }

// Edits check structure only; a site that became blocked later stays in the
// layout and renders as "Blocked now". The add form and import refuse blocked sites.
async function save(next, blockedNames = []) {
  const checked = validateLayout(next, blockedNames);
  if (!checked.ok) { say(checked.error); return false; }
  layout = checked.layout;
  await chrome.storage.local.set({ layout });
  render();
  return true;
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
    a.append(title);
    const host = document.createElement("p");
    host.className = "tile-sub";
    host.textContent = new URL(t.url).hostname.replace(/^www\./, "");
    a.append(host);
    el.append(a);
  } else if (t.kind === "app") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "tile-link";
    b.append(title);
    const sub = document.createElement("p");
    sub.className = "tile-sub";
    sub.textContent = "Open app";
    b.append(sub);
    b.addEventListener("click", () => openApp(t.app));
    el.append(b);
  } else {
    el.append(title);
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
}

async function addFromForm(e) {
  e.preventDefault();
  const f = e.target.elements;
  const kind = f.kind.value;
  const tile = { id: newTileId(), kind, title: f.title.value.trim() };
  if (kind === "site") tile.url = f.url.value.trim();
  if (kind === "app") tile.app = f.app.value.trim();
  if (kind === "note") tile.text = f.text.value;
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
  const store = await chrome.storage.local.get(["layout", "blocked"]);
  names = (store.blocked && Array.isArray(store.blocked.names)) ? store.blocked.names : [];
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
}

start();
