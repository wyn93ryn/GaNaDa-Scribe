"use strict";
const $ = (id) => document.getElementById(id);
const state = { queue: { items: [] }, view: null, here: 0, jumped: 0, refreshed: {}, all: [], bookmarks: [], folders: [], id: null, lesson: null, lines: [], fixes: [], sections: [], breaks: [], revision: "", settings: null, player: null, embed: false, touched: 0, visit: 0 };
const rows = new Map(); // line id -> <li>

// ---------- helpers ----------
function make(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children);
  return el;
}
function label(id, icon, text, title) { // a button with an icon: a short name, and the whole explanation on hover
  const button = $(id);
  button.querySelector("use").setAttribute("href", `#i-${icon}`);
  button.querySelector("span").textContent = text;
  setTitle(button, title);
}
async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch("/api" + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body && JSON.stringify(body) });
  } catch {
    throw new Error("The app isn't running any more. Start GaNaDa-Scribe again, then reload this page.");
  }
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw Object.assign(new Error(data?.message || (typeof data?.detail === "string" ? data.detail : "That didn't work. Check what you entered and try again.")), { code: data?.code });
  return data;
}
function showError(error) {
  $("alert").textContent = error ? error.message : "";
  $("alert").hidden = !error;
}
const attempt = (action) => async (event) => {
  event?.preventDefault?.();
  try { showError(null); await action(event); } catch (e) { showError(e); }
};
function clock(seconds) {
  const s = Math.floor(seconds), two = (n) => String(n).padStart(2, "0");
  return `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}
function parseClock(text) {
  if (!/^\d+(:[0-5]?\d){1,2}$/.test(text.trim())) return NaN;
  return text.trim().split(":").reduce((total, part) => total * 60 + Number(part), 0);
}
function span(seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60)), h = Math.floor(minutes / 60), m = minutes % 60;
  return [h && `${h} h`, m && `${m} min`].filter(Boolean).join(" ");
}
function highlighted(text, query) {
  const parts = [], lower = text.toLowerCase(), q = query.toLowerCase();
  let at = 0;
  for (let i; q && (i = lower.indexOf(q, at)) >= 0; at = i + q.length) parts.push(text.slice(at, i), make("mark", { textContent: text.slice(i, i + q.length) }));
  return [...parts, text.slice(at)];
}

// ---------- lesson list ----------
const STATUS = { new: "Loading captions…", no_captions: "No captions", running: "Recognizing…", interrupted: "Stopped", failed: "Needs attention" };
let lessonTimer;
async function refreshLessons() {
  clearTimeout(lessonTimer);
  const [all, bookmarks, folders, { kept }, queue] = await Promise.all([api("/lessons"), api("/bookmarks"), api("/folders"), api("/notes"), api("/queue")]);
  clearTimeout(lessonTimer); // another call may have been under way
  Object.assign(state, { all, bookmarks, folders, queue });
  drawBookmark();
  drawTree();
  if (!$("home").hidden) drawHome().catch(showError);
  $("tree-note").hidden = !kept.length;
  $("tree-note").textContent = `${kept.length} ${kept.length === 1 ? "file was" : "files were"} left alone, because you changed ${kept.length === 1 ? "it" : "them"}. See Settings.`;
  if (queue.busy || all.some((l) => l.status === "new" || l.status === "running")) lessonTimer = setTimeout(() => refreshLessons().catch(showError), 5000);
  return all;
}

// ---------- the tree of folders, playlists and lessons ----------
const MARKS = "marks"; // the key of the bookmarks' folder
const opened = new Set(JSON.parse(localStorage.getItem("tree") || "[]")); // keys of the open folders
const byName = new Intl.Collator("ko", { numeric: true, sensitivity: "base" });
const folderOf = (id) => state.folders.find((f) => f.items.includes(id))?.id ?? null;
const keepOpened = () => localStorage.setItem("tree", JSON.stringify([...opened]));
function treeNodes() { // everything, as nested nodes
  const nodes = new Map(state.folders.map((f) => [f.id, { kind: "folder", id: f.id, key: `f:${f.id}`, name: f.name, folder: f.parent, children: [] }]));
  const top = { children: [] }, into = (id) => (nodes.get(id) ?? top).children, playlists = new Map();
  for (const l of state.all) if (l.playlist_id && !playlists.has(l.playlist_id)) {
    const node = { kind: "playlist", id: l.playlist_id, key: `p:${l.playlist_id}`, name: l.playlist, channel: l.channel, folder: folderOf(l.playlist_id), children: [] };
    playlists.set(l.playlist_id, node);
  }
  for (const node of [...nodes.values()].sort((a, b) => byName.compare(a.name, b.name))) into(node.folder).push(node);
  for (const node of [...playlists.values()].sort((a, b) => byName.compare(a.name, b.name))) into(node.folder).push(node);
  for (const lesson of state.all) {
    const folder = folderOf(lesson.video_id), home = folder === null ? playlists.get(lesson.playlist_id) : null;
    (home ? home.children : into(folder)).push({ kind: "lesson", id: lesson.video_id, key: lesson.video_id, name: lesson.title, lesson, folder, home: home?.id });
  }
  return top.children;
}
const lessonsIn = (node) => node.kind === "lesson" ? [node.lesson] : node.children.flatMap(lessonsIn);
function trail(nodes, wanted) { // the keys of what is around a node, itself last
  for (const node of nodes) {
    if (node.key === wanted) return [node.key];
    const below = node.children && trail(node.children, wanted);
    if (below) return [node.key, ...below];
  }
  return null;
}
function reveal(key) { // opens what is around it
  for (const k of trail(treeNodes(), key)?.slice(0, -1) ?? []) opened.add(k);
  keepOpened();
}
const treeButton = (key) => $("tree").querySelector(`[data-id="${CSS.escape(key)}"]`);
function showInTree(key) {
  reveal(key);
  opened.add(key);
  keepOpened();
  drawTree();
  treeButton(key)?.focus();
  treeButton(key)?.scrollIntoView({ block: "nearest" });
}
// Several rows can be picked: Shift takes all from the last one clicked, Ctrl one more.
const picked = new Set(); // their keys
let pickedFrom = null;
const treeRows = () => [...$("tree").querySelectorAll(".row")].filter((r) => r.node);
function drawPicked() {
  for (const row of treeRows()) {
    row.classList.toggle("picked", picked.has(row.node.key));
    row.querySelector(".open").setAttribute("aria-selected", picked.has(row.node.key));
  }
}
function pickOnly(key) { picked.clear(); if (key) picked.add(key); pickedFrom = key ?? pickedFrom; drawPicked(); }
function pickTo(key) {
  const keys = treeRows().map((r) => r.node.key), to = keys.indexOf(key), from = keys.includes(pickedFrom) ? keys.indexOf(pickedFrom) : keys.includes(state.id) ? keys.indexOf(state.id) : to;
  pickOnly();
  pickedFrom = keys[from];
  for (const k of keys.slice(Math.min(from, to), Math.max(from, to) + 1)) picked.add(k);
  drawPicked();
}
function pickedLessons() { // in the order of the tree
  const anyIn = (node) => (node.children ?? []).some((x) => picked.has(x.key) || anyIn(x));
  // An open folder that was passed over on the way to some of its lessons stands for those, not for all in it.
  const walk = (nodes) => nodes.flatMap((node) => picked.has(node.key) && !anyIn(node) ? lessonsIn(node) : walk(node.children ?? []));
  return walk(treeNodes());
}
$("tree").addEventListener("click", (e) => {
  const open = e.target.closest(".open"), node = open?.closest(".row").node;
  if (!open) return;
  if (!node || !(e.shiftKey || e.ctrlKey || e.metaKey)) { pickOnly(); pickedFrom = node?.key ?? null; return; } // opens it as usual
  e.preventDefault();
  e.stopPropagation();
  if (e.shiftKey) return pickTo(node.key);
  if (!picked.delete(node.key)) picked.add(node.key);
  pickedFrom = node.key;
  drawPicked();
}, true);
$("tree").oncontextmenu = (e) => {
  const row = e.target.closest(".row"), node = row?.node;
  if (!node) return;
  e.preventDefault();
  if (!picked.has(node.key)) pickOnly(node.key);
  const at = new DOMRect(e.clientX, e.clientY), button = row.querySelector(".open");
  const open = () => {
    if (picked.size < 2) return openPlaceMenu(node, button, at);
    const n = pickedLessons().length;
    $("pick-title").textContent = `${many(n, "lesson")} selected`;
    $("pick-recognize").hidden = !n;
    openBeside($("pick-menu"), button, at);
  };
  // On Linux this comes when the button goes down, and letting go of it would close the menu again.
  if (e.buttons & 2) addEventListener("pointerup", () => setTimeout(open), { once: true }); else open();
};
$("pick-recognize").onclick = () => { $("pick-menu").hidePopover(); openSeveral(pickedLessons(), true); };
$("pick-clear").onclick = () => { $("pick-menu").hidePopover(); pickOnly(); };

let dragged = null;
function drawTree() {
  if (dragged) return; // it is drawn after the drop
  const focused = $("tree").contains(document.activeElement) && document.activeElement.dataset.id, rows = [];
  const add = (row, level, key) => {
    row.style.setProperty("--level", level);
    row.setAttribute("role", "none");
    row.draggable = !!row.node;
    const main = row.querySelector(".open");
    main.setAttribute("role", "treeitem");
    main.setAttribute("aria-level", level + 1);
    main.dataset.id = key;
    for (const b of row.querySelectorAll("button")) b.tabIndex = -1;
    rows.push(row);
  };
  const walk = (nodes, level) => {
    for (const node of nodes) {
      if (node.kind === "lesson") { const row = lessonRow(node.lesson); row.node = node; add(row, level, node.key); continue; }
      const inside = lessonsIn(node), fresh = inside.filter((l) => l.is_new).length;
      const row = branchRow(node.key, node.kind, node.kind === "folder" ? "folder" : "list", node.name, `${inside.length}${fresh ? `, ${fresh} new` : ""}`, node.channel,
        ...(node.kind === "playlist" ? [refreshButton(node.id, node.name)] : []), menuButton(node));
      row.node = node;
      add(row, level, node.key);
      if (state.refreshed[node.id]) rows.push(make("p", { textContent: state.refreshed[node.id], role: "status" }));
      if (opened.has(node.key)) walk(node.children, level + 1);
    }
  };
  walk(treeNodes(), 0);
  if (state.bookmarks.length) {
    add(branchRow(MARKS, "folder", "mark", "Bookmarks", state.bookmarks.length), 0, MARKS);
    if (opened.has(MARKS)) for (const mark of state.bookmarks) add(bookmarkRow(mark, state.all.filter((l) => l.playlist_id === mark.id).length), 1, `open:${mark.id}`);
  }
  $("tree").replaceChildren(...rows);
  const shown = new Set(treeRows().map((r) => r.node.key));
  for (const key of picked) if (!shown.has(key)) picked.delete(key); // nothing is picked that can't be seen
  drawPicked();
  $("collapse").disabled = !opened.size;
  (treeButton(state.id) ?? $("tree").querySelector(".open"))?.setAttribute("tabindex", 0);
  if (focused) (treeButton(focused) ?? $("tree").querySelector(".open"))?.focus();
}
function branchRow(key, kind, icon, name, count, channel, ...buttons) {
  const open = make("button", { className: "open", onclick: () => toggleBranch(key) }, make("span", { className: "twist", textContent: "›" }), iconOf(icon),
    make("span", {}, name, " ", make("span", { className: "count", textContent: count })));
  if (channel) open.title = channel;
  open.setAttribute("aria-expanded", opened.has(key));
  return make("div", { className: `row ${kind}` }, open, ...buttons);
}
function iconOf(name) {
  const [svg, use] = ["svg", "use"].map((tag) => document.createElementNS("http://www.w3.org/2000/svg", tag));
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}
function toggleBranch(key, open = !opened.has(key)) {
  if (open) opened.add(key); else opened.delete(key);
  keepOpened();
  drawTree();
}
$("collapse").onclick = () => { opened.clear(); keepOpened(); drawTree(); };
const focusRow = (e) => { // Tab reaches one row and its buttons; the arrow keys reach the others
  const row = e.target.closest(".row");
  for (const b of $("tree").querySelectorAll('[tabindex="0"]')) if (b.closest(".row") !== row) b.tabIndex = -1;
  for (const b of row?.querySelectorAll("button") ?? []) b.tabIndex = 0;
};
$("tree").addEventListener("focusin", focusRow);
$("tree").onkeydown = (e) => {
  const row = e.target.closest(".row");
  if (!row || e.altKey || e.ctrlKey || e.metaKey) return;
  const all = [...$("tree").querySelectorAll(".row")], at = all.indexOf(row), main = row.querySelector(".open"), level = (r) => Number(r.style.getPropertyValue("--level"));
  const isOpen = main.getAttribute("aria-expanded"), go = (r) => r?.querySelector(".open").focus();
  if (e.shiftKey && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    const next = all[at + (e.key === "ArrowDown" ? 1 : -1)];
    if (next?.node && row.node) { if (!picked.size) pickedFrom = row.node.key; go(next); pickTo(next.node.key); }
  } else if (e.key === "Escape" && picked.size && !document.querySelector(":popover-open")) pickOnly(); // an open menu closes first
  else if (e.key === "ArrowDown") go(all[at + 1]);
  else if (e.key === "ArrowUp") go(all[at - 1]);
  else if (e.key === "Home") go(all[0]);
  else if (e.key === "End") go(all.at(-1));
  else if (e.key === "ArrowRight") { if (isOpen === "false") toggleBranch(main.dataset.id, true); else if (isOpen === "true" && all[at + 1] && level(all[at + 1]) > level(row)) go(all[at + 1]); }
  else if (e.key === "ArrowLeft") { if (isOpen === "true") toggleBranch(main.dataset.id, false); else go(all.slice(0, at).findLast((r) => level(r) < level(row))); }
  else if (e.key === "F2") row.querySelector(".menu")?.click();
  else return;
  e.preventDefault();
};

// ---------- moving things in the tree ----------
const isInside = (id, folder) => { // whether a folder is this one or somewhere in it
  for (let at = id; at !== null; at = state.folders.find((f) => f.id === at)?.parent ?? null) if (at === folder) return true;
  return false;
};
function canMove(node, to) { // to: a folder's id, or null for the top level or a lesson's own playlist
  return to !== node.folder && !(node.kind === "folder" && to !== null && isInside(to, node.id));
}
async function move(node, to) {
  await api(node.kind === "folder" ? `/folders/${node.id}/place` : `/items/${encodeURIComponent(node.id)}/place`, "PUT", { folder_id: to });
  if (to !== null) opened.add(`f:${to}`);
  await refreshLessons();
  reveal(node.key);
  drawTree();
}
function dropPlace(target) { // undefined where it can't be dropped
  const node = target.closest?.(".row")?.node;
  let to;
  if (!node) to = target.closest?.(".row") ? undefined : null; // the empty space is the top level; bookmarks take nothing
  else if (node.kind === "folder") to = node.id;
  else if (node.kind === "playlist") to = dragged.kind !== "lesson" ? node.folder : node.id === dragged.lesson.playlist_id ? null : undefined;
  else to = node.home ? (node.home === dragged.lesson?.playlist_id ? null : undefined) : node.folder;
  return to !== undefined && canMove(dragged, to) ? to : undefined;
}
const clearDrop = () => { for (const x of $("lessons").querySelectorAll(".into")) x.classList.remove("into"); };
$("lessons").ondragstart = (e) => {
  const node = e.target.closest?.(".row")?.node;
  if (!node) return e.preventDefault();
  dragged = node;
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", node.name);
  e.target.closest(".row").classList.add("dragged");
};
$("lessons").ondragover = (e) => {
  if (!dragged) return;
  clearDrop();
  const to = dropPlace(e.target);
  if (to === undefined) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
  (to === null ? $("tree-head") : treeButton(`f:${to}`)?.closest(".row"))?.classList.add("into");
};
$("lessons").ondrop = (e) => {
  if (!dragged) return;
  e.preventDefault();
  const node = dragged, to = dropPlace(e.target);
  endDrag();
  if (to !== undefined) attempt(() => move(node, to))();
};
function endDrag() { dragged = null; clearDrop(); drawTree(); }
$("lessons").ondragend = () => { if (dragged) endDrag(); };

const menuButton = (node) => {
  const button = smallButton("⋯", node.kind === "folder" ? `Rename, move or delete ${node.name}` : `Move ${node.name}`, `menu:${node.key}`, (e) => openPlaceMenu(node, e.currentTarget));
  button.classList.add("menu");
  return button;
};
let placing = null; // what the menu is about; null when making a folder at the top level
function openPlaceMenu(node, button, at) {
  placing = node;
  const isFolder = node?.kind === "folder", choices = [];
  $("place-recognize").hidden = !node || !lessonsIn(node).length;
  $("place-title").textContent = node?.name ?? "New folder";
  $("folder-rename").hidden = $("folder-delete").hidden = !isFolder;
  if (isFolder) $("folder-rename").querySelector("input").value = node.name;
  const walk = (parent, level) => {
    for (const f of state.folders.filter((x) => x.parent === parent).sort((a, b) => byName.compare(a.name, b.name))) {
      if (isFolder && f.id === node.id) continue; // nor anything in it
      choices.push([f.name, f.id, level]);
      walk(f.id, level + 1);
    }
  };
  if (node) { choices.push([node.kind === "lesson" && node.lesson.playlist_id ? "In its playlist" : "Top level", null, 0]); walk(null, 1); }
  $("place-choices").replaceChildren(...(choices.length > 1 ? [make("p", { className: "hint", textContent: "Move to" })] : []), ...(choices.length > 1 ? choices : []).map(([name, id, level]) => {
    const row = make("label", {}, make("input", { type: "radio", name: "place", checked: id === node.folder, onchange: placed(() => move(node, id)) }), ` ${name}`);
    row.style.paddingLeft = `${level * 0.9}rem`;
    return row;
  }));
  const name = $("place-new").querySelector("input");
  $("place-new").reset();
  name.placeholder = !node ? "Name" : isFolder ? "New folder inside" : "Move to a new folder";
  name.setAttribute("aria-label", name.placeholder);
  $("place-error").hidden = true;
  openBeside($("place-menu"), button, at);
  if (!node) name.focus();
}
// Problems are shown inside the menu, and it stays open.
const placed = (action) => async (event) => {
  event?.preventDefault?.();
  $("place-error").hidden = true;
  try { await action(event); $("place-menu").hidePopover(); } catch (e) { $("place-error").textContent = e.message; $("place-error").hidden = false; }
};
$("folder-rename").onsubmit = placed(async () => { await api(`/folders/${placing.id}`, "PATCH", { name: $("folder-rename").querySelector("input").value }); await refreshLessons(); });
$("folder-delete").onclick = placed(async () => { await api(`/folders/${placing.id}`, "DELETE"); opened.delete(placing.key); await refreshLessons(); });
$("place-new").onsubmit = placed(async () => {
  const node = placing, parent = node?.kind === "folder" ? node.id : null;
  const { id } = await api("/folders", "POST", { name: $("place-new").querySelector("input").value, parent });
  if (parent !== null) opened.add(node.key);
  if (node && parent === null) await move(node, id); else await refreshLessons();
  keepOpened();
});
$("folder-new").onclick = (e) => openPlaceMenu(null, e.currentTarget);

// ---------- bookmarks ----------
const linkTo = (id, kind) => `https://www.youtube.com/${kind === "playlist" ? "playlist?list" : "watch?v"}=${id}`;
function bookmarkRow(mark, count) {
  const open = make("button", { className: "open", onclick: attempt(() => openBookmark(mark, open)) }, mark.title,
    make("small", { textContent: (mark.kind === "playlist" ? "Playlist" : "Video") + (!mark.video_id ? ", not added yet" : count ? `, ${count} ${count === 1 ? "lesson" : "lessons"}` : "") }));
  return make("div", { className: "row lesson mark" }, open,
    smallButton("×", `Remove bookmark: ${mark.title}`, `remove:${mark.id}`, attempt(() => removeBookmark(mark.id))));
}
async function openBookmark(mark, button) {
  if (mark.video_id && mark.kind === "playlist") return showInTree(`p:${mark.id}`);
  if (mark.video_id) {
    $("search").value = "";
    if (location.hash === `#${mark.video_id}`) show("lesson"); else location.hash = mark.video_id;
    return;
  }
  button.disabled = true;
  button.querySelector("small").textContent = "Adding…";
  try { await addLink(linkTo(mark.id, mark.kind)); } catch (e) { await refreshLessons(); throw e; }
  if (mark.kind === "playlist") showInTree(`p:${mark.id}`);
}
async function removeBookmark(id) {
  await api(`/bookmarks/${encodeURIComponent(id)}`, "DELETE");
  await refreshLessons();
}
const isSaved = (id) => state.bookmarks.some((b) => b.id === id);
function drawBookmark() {
  $("star").hidden = !state.lesson;
  if (!state.lesson) return;
  const { video_id, playlist_id, playlist } = state.lesson;
  const video = isSaved(video_id), list = !!playlist_id && isSaved(playlist_id);
  const label = playlist_id ? "Bookmark this video or its playlist" : video ? "Remove bookmark" : "Bookmark this video";
  $("star").classList.toggle("saved", video || list);
  setTitle($("star"), label);
  $("star").setAttribute("aria-label", playlist_id && (video || list) ? `${label} (${[video && "video", list && "playlist"].filter(Boolean).join(" and ")} saved)` : label);
  $("star-video").checked = video;
  $("star-playlist").checked = list;
  $("star-playlist-name").textContent = `Playlist: ${playlist}`;
}
async function setBookmark(id, kind, on) {
  try {
    if (on) await api("/bookmarks", "POST", { url: linkTo(id, kind) }); else await api(`/bookmarks/${encodeURIComponent(id)}`, "DELETE");
  } finally { await refreshLessons(); } // also puts the tick back if saving failed
}
$("star").onclick = attempt(async () => {
  const { video_id, playlist_id } = state.lesson;
  if (!playlist_id) return setBookmark(video_id, "video", !isSaved(video_id));
  openBeside($("star-menu"), $("star"));
});
$("star-video").onchange = attempt(() => setBookmark(state.lesson.video_id, "video", $("star-video").checked));
$("star-playlist").onchange = attempt(() => setBookmark(state.lesson.playlist_id, "playlist", $("star-playlist").checked));
$("mark-link").onclick = attempt(async () => {
  if (!$("add").reportValidity()) return;
  const button = $("mark-link");
  button.disabled = true;
  try {
    const { warning } = await api("/bookmarks", "POST", { url: $("url").value });
    $("url").value = "";
    await refreshLessons();
    if (warning) showError(new Error(warning));
  } finally { button.disabled = false; }
});

function lessonRow(lesson) {
  const status = lesson.status === "new" && lesson.error ? "Couldn't load captions" : lesson.status === "interrupted" && lesson.pending.length ? `Stopped at ${clock(lesson.pending[0][0])}` : STATUS[lesson.status], waits = lesson.status !== "running" && state.queue.items.some((x) => x.video_id === lesson.video_id && !x.problem);
  const button = make("button", { className: "open", onclick: () => { if (location.hash === `#${lesson.video_id}` && state.id === lesson.video_id) show("lesson"); else location.hash = lesson.video_id; } }, lesson.title,
    make("small", {}, ...(lesson.is_new ? [make("b", { textContent: "New" }), ", "] : []), span(lesson.duration) + (waits ? ", waiting" : status ? `, ${status.charAt(0).toLowerCase()}${status.slice(1)}` : "")));
  if (lesson.video_id === state.id) button.setAttribute("aria-current", "true");
  const row = make("div", { className: "row lesson" }, button);
  row.append(menuButton({ kind: "lesson", id: lesson.video_id, key: lesson.video_id, name: lesson.title, lesson, folder: folderOf(lesson.video_id) }));
  return row;
}

const CHECKING = "Checking YouTube…";
function refreshButton(id, title) {
  const button = smallButton("↻", `Check ${title} for new videos`, `refresh:${id}`, attempt(async () => {
    state.refreshed[id] = CHECKING;
    try {
      await refreshLessons();
      const { new: found } = await api(`/playlists/${encodeURIComponent(id)}/refresh`, "POST");
      state.refreshed[id] = !found.length ? "No new videos." : `${found.length} new ${found.length === 1 ? "video" : "videos"} added.`;
    } catch (e) { delete state.refreshed[id]; throw e; } finally { await refreshLessons(); }
  }));
  button.disabled = state.refreshed[id] === CHECKING;
  return button;
}

function smallButton(text, label, id, onclick) {
  const button = make("button", { textContent: text, title: label, className: "small", onclick });
  button.setAttribute("aria-label", label);
  button.dataset.id = id;
  return button;
}
function openBeside(menu, button, at) { // at: where a right-click was
  if (at) menu.hidePopover();
  menu.togglePopover({ source: button });
  const box = at ?? button.getBoundingClientRect(), fit = (at, size, room) => Math.max(8, Math.min(at, room - size - 8));
  menu.style.top = `${fit(box.bottom + 6, menu.offsetHeight, innerHeight)}px`;
  menu.style.left = `${fit(box.left, menu.offsetWidth, innerWidth)}px`;
}
function show(section) {
  for (const id of ["home", "results", "lesson", "settings"]) $(id).hidden = id !== section;
}

// ---------- the opening page ----------
const recent = () => { try { return JSON.parse(localStorage.getItem("recent")) ?? []; } catch { return []; } }; // ids of the lessons opened last
const many = (n, one, more = `${one}s`) => `${n.toLocaleString("en")} ${n === 1 ? one : more}`;
function lessonLink(lesson, ...about) {
  return make("li", {}, make("button", { onclick: () => { location.hash = lesson.video_id; } }, make("span", { textContent: lesson.title, lang: "ko" }),
    make("small", { textContent: about.filter(Boolean).join(", ") })));
}
async function showHome() {
  if (correcting) { await keepChanges(); stopCorrecting(); }
  state.player?.pauseVideo?.();
  $("search").value = "";
  if (location.hash) history.pushState(null, "", location.pathname);
  show("home");
  await drawHome();
}
async function drawHome() {
  const { done, notes } = await api("/home"), { all } = state, byId = new Map(all.map((l) => [l.video_id, l]));
  const total = (lessons, of) => lessons.reduce((sum, l) => sum + of(l), 0), heard = (l) => l.recognized.reduce((sum, [a, b]) => sum + b - a, 0);
  const readable = (l) => !!done[l.video_id]?.readable, long = (seconds) => seconds ? span(seconds) : "–";
  const fill = (id, items) => { $(id).hidden = !items.length; $(id).querySelector("ul, tbody").replaceChildren(...items); };
  $("home-empty").hidden = all.length > 0;
  $("home-numbers").hidden = !all.length;
  const corrected = total(all, (l) => done[l.video_id]?.corrected ?? 0);
  $("home-numbers").replaceChildren(...[
    ["Lessons", all.length, long(total(all, (l) => l.duration))],
    ["Recognized speech", long(total(all, heard)), `in ${many(all.filter((l) => l.recognized.length).length, "lesson")}`],
    ["Readable versions", all.filter(readable).length, corrected ? `${many(corrected, "line")} corrected by you` : "No lines corrected yet"],
    ["Markdown notes", notes.files.length, notes.on ? "Kept up to date" : "Not updated: turned off"],
  ].map(([name, number, about]) => make("div", {}, make("dt", { textContent: name }), make("dd", { textContent: number }), make("dd", { textContent: about }))));

  drawQueue();
  fill("home-recent", recent().map((id) => byId.get(id)).filter(Boolean).slice(0, 5).map((l) => lessonLink(l, l.playlist, span(l.duration))));
  const problem = (l) => l.status === "running" ? "" /* in the waiting list above */ : l.status === "interrupted" ? (l.pending.length ? `Recognition stopped at ${clock(l.pending[0][0])}` : "Recognition stopped")
    : l.status === "failed" || (l.status === "new" && l.error) ? l.error || "Something went wrong" : l.status === "no_captions" ? "No captions yet: use Recognize" : l.is_new ? "New in its playlist" : "";
  const todo = all.filter(problem);
  fill("home-todo", todo.slice(0, 5).map((l) => lessonLink(l, problem(l))));
  if (todo.length > 5) $("home-todo").querySelector("ul").append(make("li", { className: "hint", textContent: `And ${todo.length - 5} more in the lesson list.` }));

  const lines = [];
  const row = (name, icon, lessons, level, onclick) => {
    const cell = make("td", {}, make(onclick ? "button" : "span", onclick ? { onclick, title: "Show it in the lesson list" } : {}, iconOf(icon), make("span", { textContent: name })));
    cell.style.setProperty("--level", level);
    lines.push(make("tr", {}, cell, ...[lessons.length, long(total(lessons, (l) => l.duration)), long(total(lessons, heard)), lessons.filter(readable).length || "–"].map((x) => make("td", { textContent: x }))));
  };
  const walk = (nodes, level) => {
    for (const node of nodes) if (node.kind !== "lesson") {
      row(node.name, node.kind === "folder" ? "folder" : "list", lessonsIn(node), level, () => showBranch(node.key));
      walk(node.children, level + 1);
    }
  };
  const nodes = treeNodes(), loose = nodes.filter((n) => n.kind === "lesson").map((n) => n.lesson);
  walk(nodes, 0);
  if (loose.length) row("Not in a folder", "text", loose, 0);
  if (state.bookmarks.length) lines.push(make("tr", {}, make("td", { colSpan: 5 }, make("button", { onclick: () => showBranch(MARKS), title: "Show them in the lesson list" }, iconOf("mark"), make("span", { textContent: many(state.bookmarks.length, "bookmark") })))));
  fill("home-folders", lines);

  $("home-notes").querySelector("p").textContent = notes.error || (notes.on ? `Every lesson is kept as a Markdown file in ${notes.folder}. Changed last:` : `Markdown files are turned off in Settings. The ones already made are in ${notes.folder}.`);
  $("home-notes").querySelector("ul").replaceChildren(...notes.files.filter((f) => byId.has(f.video_id)).slice(0, 5).map((f) =>
    lessonLink({ video_id: f.video_id, title: f.name }, byId.get(f.video_id).playlist, new Date(f.changed * 1000).toLocaleString("en", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }))));
}
// ---------- the waiting list ----------
const MODELS = { best: "Best", accurate: "Accurate", fast: "Fast" };
function drawQueue() {
  const { current, items, paused, reason } = state.queue, byId = new Map(state.all.map((l) => [l.video_id, l])), box = $("home-queue");
  const small = (icon, title, act) => {
    const button = make("button", { className: "only", title, onclick: attempt(async () => { await act(); await refreshLessons(); }) }, iconOf(icon));
    button.setAttribute("aria-label", title);
    return button;
  };
  const open = (id, about) => lessonLink(byId.get(id) ?? { video_id: id, title: id }, about).firstChild;
  const rows = items.map((x, i) => {
    const title = byId.get(x.video_id)?.title ?? x.video_id, part = x.start === null ? "the rest" : x.start < 1 && x.end >= (byId.get(x.video_id)?.duration ?? 0) - 1 ? "whole lesson" : `${clock(x.start)}–${clock(x.end)}`;
    return make("li", {}, open(x.video_id, x.problem || `${i + 1}. ${part}, ${MODELS[x.model]}`),
      ...(i && !x.problem ? [small("first", `Do next: ${title}`, () => api(`/queue/${x.id}/first`, "PUT"))] : []), small("remove", `Remove from the waiting list: ${title}`, () => api(`/queue/${x.id}`, "DELETE")));
  });
  if (current) {
    const p = current.progress, done = p?.done > 0 ? `${Math.floor((p.done / p.total) * 100)}% recognized${p.eta === null ? "" : `, about ${span(p.eta)} left`}` : "Preparing…";
    rows.unshift(make("li", {}, open(current.video_id, p?.stopping ? "Stopping…" : `Now: ${done}`)));
  }
  box.hidden = !state.all.length;
  box.querySelector("ol").replaceChildren(...rows);
  box.querySelector("p").textContent = paused && items.length ? reason || "Paused. What is running goes on, and nothing new begins."
    : rows.length ? "" : "Nothing is being recognized. Choose lessons to recognize them one after another.";
  $("queue-pause").hidden = !items.length && !paused;
  label("queue-pause", paused ? "play" : "pause", paused ? "Continue" : "Pause", paused ? "Go on with the waiting list" : "Begin nothing new. What is running goes on");
}
$("queue-pause").onclick = attempt(async () => { await api("/queue", "PUT", { paused: !state.queue.paused }); await refreshLessons(); });
let several = []; // the lessons to choose from
function openSeveral(lessons, chosen = false) {
  const waiting = new Set(state.queue.items.map((x) => x.video_id)), wanted = new Set(lessons.map((l) => l.video_id)), groups = new Map();
  const walk = (nodes, path) => { // from the top of the tree down, which is also the order they are recognized in
    for (const node of nodes) {
      if (node.children) walk(node.children, [...path, node.name]);
      else if (wanted.has(node.id)) { const name = path.join(" › ") || "Other lessons"; groups.set(name, [...(groups.get(name) ?? []), node.lesson]); }
    }
  };
  walk(treeNodes(), []);
  const left = (l) => l.duration - l.recognized.reduce((sum, [a, b]) => sum + b - a, 0);
  several = [];
  $("several-list").replaceChildren(...[...groups].flatMap(([name, some]) => [make("h3", { textContent: name }), ...some.map((l) => {
    const why = l.status === "running" ? "being recognized" : waiting.has(l.video_id) ? "waiting" : left(l) < 1 ? "recognized" : "";
    const box = make("input", { type: "checkbox", value: l.video_id, disabled: !!why, checked: chosen && !why });
    several.push({ box, left: left(l) });
    return make("label", {}, box, make("span", { textContent: l.title, lang: "ko" }), make("small", { textContent: why || span(left(l)) }));
  })]));
  $("several-form").elements.model.value = state.queue.model;
  drawSeveral();
  $("several").showModal();
}
function drawSeveral() {
  const free = several.filter((x) => !x.box.disabled), chosen = free.filter((x) => x.box.checked), seconds = chosen.reduce((sum, x) => sum + x.left, 0) * state.queue.speeds[$("several-form").elements.model.value];
  $("several-all").checked = free.length > 0 && chosen.length === free.length;
  $("several-all").indeterminate = chosen.length > 0 && chosen.length < free.length;
  $("several-all").disabled = !free.length;
  $("several-time").textContent = !free.length ? "There is nothing left to recognize here." : !chosen.length ? "Choose at least one lesson."
    : `${many(chosen.length, "lesson")}. Takes about ${seconds > 172800 ? `${Math.round(seconds / 86400)} days` : span(seconds)} on this computer${state.queue.busy ? ", after what is running and waiting now" : ""}.`;
  $("several-start").disabled = !chosen.length;
}
$("several-form").oninput = (e) => {
  if (e.target === $("several-all")) for (const { box } of several) if (!box.disabled) box.checked = $("several-all").checked;
  drawSeveral();
};
$("several-cancel").onclick = () => $("several").close();
$("several-form").onsubmit = attempt(async () => {
  $("several").close();
  const { skipped } = await api("/queue", "POST", { video_ids: several.filter((x) => x.box.checked && !x.box.disabled).map((x) => x.box.value), model: $("several-form").elements.model.value });
  await showHome();
  await refreshLessons();
  $("home-queue").scrollIntoView({ block: "nearest" });
  if (skipped) throw new Error(`${many(skipped, "lesson was", "lessons were")} not added, because you corrected captions there, or nothing was left to recognize. To recognize one anyway, open it and choose Recognize.`);
});
$("queue-add").onclick = () => openSeveral(state.all);
$("place-recognize").onclick = () => { $("place-menu").hidePopover(); openSeveral(lessonsIn(placing), true); };
$("waiting-remove").onclick = attempt(async () => {
  for (const x of state.waiting) await api(`/queue/${x.id}`, "DELETE");
  await Promise.all([refresh(), refreshLessons()]);
});
function drawWaiting() {
  const first = state.waiting[0];
  $("waiting").hidden = !first;
  if (first) $("waiting-text").textContent = first.problem || `In the waiting list, at place ${first.place}. It begins by itself${state.queue.paused ? " once you continue the list on the home page" : ""}.`;
}
function showBranch(key) { // the list may be hidden
  if (ui("sidebar") === "off") $("sidebar").click();
  showInTree(key);
}
$("home-button").onclick = attempt(showHome);

// ---------- one lesson ----------
let pollTimer;
async function openLesson(id, at = null) {
  const visit = ++state.visit;
  clearTimeout(pollTimer);
  closePlayer();
  keepChanges().catch(showError);
  stopCorrecting();
  $("correct").hidden = $("task").hidden = $("waiting").hidden = true;
  Object.assign(state, { id, lesson: null, lines: [], fixes: [], sections: [], breaks: [], revision: "", view: null, here: 0, jumped: 0 });
  rows.clear();
  $("lines").replaceChildren();
  $("find").value = $("found").textContent = "";
  around = false;
  $("only-found").hidden = true;
  $("original").checked = false;
  $("title").textContent = "Loading…";
  $("note").textContent = $("legend").textContent = "";
  $("star-menu").hidePopover();
  $("channel").hidden = $("star").hidden = $("polish").hidden = $("refine").hidden = $("smooth-label").hidden = $("polish-text").hidden = $("outline").hidden = $("show-outline").hidden = $("overview").hidden = $("check").hidden = $("review").hidden = $("job").hidden = $("saves").hidden = $("original-label").hidden = $("recognize").disabled = true;
  $("strip-done").replaceChildren();
  $("strip-pauses").replaceChildren();
  $("strip-left").replaceChildren();
  $("strip-hours").replaceChildren();
  show("lesson");
  for (const b of $("tree").querySelectorAll(".open")) b.toggleAttribute("aria-current", b.dataset.id === id);
  try { await refresh(); } catch (e) {
    if (visit !== state.visit) return; // another lesson was opened meanwhile
    $("title").textContent = "Couldn't open this lesson";
    throw e;
  }
  if (visit !== state.visit) return;
  localStorage.setItem("recent", JSON.stringify([id, ...recent().filter((x) => x !== id)].slice(0, 8)));
  if (state.lesson.embeddable && ui("video") === "on") openPlayer(id, at);
  if (at !== null) goTo(at);
  refreshLessons().then(() => { if (visit !== state.visit) return; reveal(id); drawTree(); treeButton(id)?.scrollIntoView({ block: "nearest" }); }).catch(showError);
}
async function refresh() {
  clearTimeout(pollTimer);
  const visit = state.visit;
  const query = new URLSearchParams({ captions_only: $("original").checked, revision: state.revision });
  const data = await api(`/lessons/${state.id}?${query}`);
  if (visit !== state.visit) return;
  const before = state.lesson?.status;
  state.lesson = data.lesson;
  state.revision = data.revision;
  Object.assign(state, { waiting: data.waiting, audio: data.audio, task: data.task, fixes: data.fixes, sections: data.sections, breaks: data.breaks, outlineMissing: data.outline_missing });
  if (data.lines) { state.lines = data.lines; drawLines(); }
  drawLesson(data.progress);
  drawBookmark();
  drawPolish(data.polish, data.refining);
  drawHeads();
  drawFixes(data.check);
  drawCorrecting();
  drawTask();
  drawWaiting();
  if (before && before !== data.lesson.status) refreshLessons().catch(showError);
  if (data.lesson.status === "running" || data.waiting.some((x) => !x.problem) || data.check?.running || data.polish?.running || data.task?.running) poll(visit);
}
function poll(visit) {
  pollTimer = setTimeout(() => refresh().catch((e) => { if (visit === state.visit) { showError(e); poll(visit); } }), 2000);
}
function stoppedText() { // what was asked for and isn't recognized yet
  const parts = state.lesson.pending.reduce((all, [a, b]) => { // neighbours count as one
    if (all.length && a - all.at(-1)[1] < 1) all.at(-1)[1] = b; else all.push([a, b]);
    return all;
  }, []);
  if (!parts.length) return "";
  return `Not recognized yet: ${parts.slice(0, 3).map(([a, b]) => `${clock(a)}–${clock(b)}`).join(", ")}${parts.length > 3 ? `, and ${parts.length - 3} more` : ""}.`;
}
function drawLesson(progress) {
  state.progress = progress;
  const { title, duration, status, error, recognized, pending, has_captions, video_id } = state.lesson;
  $("title").textContent = title;
  $("channel").hidden = !state.lesson.channel;
  $("channel").firstChild.textContent = state.lesson.channel;
  if (state.lesson.channel_url) $("channel").firstChild.href = state.lesson.channel_url; else $("channel").firstChild.removeAttribute("href");
  $("save-md").href = `/api/lessons/${video_id}/export?format=md&smooth=${isSmooth()}`;
  $("save-txt").href = `/api/lessons/${video_id}/export?format=txt&smooth=${isSmooth()}`;
  $("save-srt").href = `/api/lessons/${video_id}/export?format=srt&smooth=${isSmooth()}`;
  $("saves").hidden = !state.lines.length;
  $("original-label").hidden = !(has_captions && recognized.length);
  $("recognize").disabled = status === "running" || status === "new";

  drawStrip();

  const running = status === "running", stuck = status === "interrupted" || status === "failed" || (status === "new" && error);
  $("job").hidden = !running && !stuck;
  $("bar").hidden = !running;
  $("job-button").disabled = running && !!progress?.stopping;
  if (running) {
    if (progress?.done > 0) { $("bar").max = progress.total; $("bar").value = progress.done; } else $("bar").removeAttribute("value");
    $("job-text").textContent = !(progress?.done > 0) ? "Preparing audio and speech model…"
      : `${Math.floor((progress.done / progress.total) * 100)}% recognized${progress.eta === null ? "" : `, about ${span(progress.eta)} left`}`;
    if (progress?.stopping) $("job-text").textContent = "Stopping… This can take a few minutes while the current sentence finishes.";
    label("job-button", "stop", "Stop", "Stop recognizing. What is done so far is kept, and the next lesson in the waiting list begins");
  } else if (stuck) {
    $("job-text").textContent = [error, stoppedText()].filter(Boolean).join(" ") || "Recognition stopped before the end. The finished part is saved.";
    if (status === "new") label("job-button", "again", "Retry", "Try loading the captions again");
    else label("job-button", "play", "Resume", pending.length ? `Resume from ${clock(pending[0][0])}` : "Resume recognizing");
  }
  $("note").textContent = status === "no_captions" && !state.lines.length
    ? "This video has no Korean captions. Choose Recognize to turn its speech into text." + (state.lesson.playlist_id ? " If it is new, YouTube may still add them: ↻ beside the playlist checks again." : "") : "";
  const [legend, about] = recognized.length && has_captions ? ["▎recognized speech", "Lines with a colored edge come from speech recognition. The rest are YouTube's captions."]
    : state.lines.some((l) => l.source === "auto") ? ["Automatic captions", "Auto-generated by YouTube. Where they read badly, drag across the time bar to recognize that part again."] : ["", ""];
  $("legend").textContent = legend;
  $("legend").title = about;
}

// ---------- readable version ----------
const isSmooth = () => $("smooth").checked && !$("original").checked && state.lines.some((l) => l.smooth !== null);
const shown = (line) => isSmooth() && line.smooth !== null && !line.edited ? line.smooth : line.text;
const readableLeft = () => state.lines.some((l) => l.smooth === null && !l.edited) || state.outlineMissing;
function drawPolish(polish, refining) {
  const running = !!polish?.running, some = state.lines.some((l) => l.smooth !== null);
  const left = readableLeft(), unfit = !state.lines.length || $("original").checked || state.lesson.status === "running";
  $("polish").hidden = running ? refining : unfit;
  $("refine").hidden = running ? !refining : unfit;
  if (running) label("refine", "stop", "Stop refining", "Stop. The sentences checked so far are kept, and the next try continues from there");
  else label("refine", "refine", "Refine", "Have Claude check every sentence, with web searches, and correct the text of the Markdown");
  $("refine").dataset.running = running ? "true" : "";
  if (running) label("polish", "stop", "Stop readable", "Stop making the readable version");
  else label("polish", "text", "Readable", `${!some ? "Make a" : left ? "Finish the" : "Redo the"} readable version with Claude`);
  $("polish").dataset.running = running ? "true" : "";
  $("smooth-label").hidden = !some || $("original").checked;
  $("polish-text").textContent = !running ? polish?.message || ""
    : `${refining ? "Refining the text" : "Making a readable version"}. ${polish.stage || "Starting"}${polish.total > 1 ? `: ${polish.done} of ${polish.total}` : ""}…`;
  $("polish-text").hidden = !$("polish-text").textContent;
}
function polishTime() {
  const looks = new Set(state.lines.map((l) => Math.floor(l.start / 180))).size, letters = state.lines.reduce((n, l) => n + l.text.length, 0);
  $("polish-time").textContent = `Takes about ${span(60 + (letters / 6000) * 40 + ($("slides").checked ? looks * 28 : 0))}. You can close the window meanwhile.`;
}
$("slides").onchange = polishTime;
$("polish-cancel").onclick = () => $("polish-dialog").close();
$("polish").onclick = attempt(async () => {
  if (!$("polish").dataset.running) { polishTime(); return $("polish-dialog").showModal(); }
  await api(`/lessons/${state.id}/polish/stop`, "POST");
  await refresh();
});
$("refine").onclick = attempt(async () => {
  if ($("refine").dataset.running) { await api(`/lessons/${state.id}/polish/stop`, "POST"); return refresh(); }
  const letters = state.lines.reduce((n, l) => n + l.text.length, 0), first = readableLeft();
  $("refine-first").hidden = !first;
  $("refine-time").textContent = `Takes about ${span(60 + (letters / 4000) * 60 + (first ? 60 + (letters / 6000) * 40 : 0))}. You can close the window meanwhile.`;
  $("refine-dialog").showModal();
});
$("refine-cancel").onclick = () => $("refine-dialog").close();
$("refine-form").onsubmit = attempt(async () => {
  $("refine-dialog").close();
  $("smooth").checked = true;
  await api(`/lessons/${state.id}/refine`, "POST");
  await refresh();
});
$("polish-form").onsubmit = attempt(async () => {
  $("polish-dialog").close();
  $("smooth").checked = true;
  await api(`/lessons/${state.id}/polish`, "POST", { slides: $("slides").checked, style: $("polish-form").elements.style.value });
  await refresh();
});
$("smooth").onchange = () => { find(); drawHeads(); drawLesson(state.progress); };
function drawHeads() {
  // Topics and breaks go above the first visible line that starts at or after them.
  const items = $("original").checked ? [] : [
    ...state.breaks.map(([a, b]) => ({ at: b, tag: "p", text: a === 0 ? `No speech for the first ${span(b)}` : `Pause: ${span(b - a)} (${clock(a)}–${clock(b)})` })),
    ...state.sections.map((s) => ({ at: s.start, tag: "h3", text: s.title }))].sort((x, y) => x.at - y.at);
  let i = 0;
  for (const line of state.lines) {
    const li = rows.get(line.id), here = [];
    if (!li) continue;
    if (shown(line)) while (i < items.length && items[i].at <= line.start) here.push(items[i++]);
    const old = li.querySelector(".heads"), key = JSON.stringify(here);
    if ((old?.dataset.key || "[]") === key) continue;
    old?.remove();
    if (!here.length) continue;
    const box = make("div", { className: "heads" }, ...here.map((x) => make(x.tag, { textContent: x.text, lang: x.tag === "p" ? "en" : "ko" })));
    box.dataset.key = key;
    li.prepend(box);
  }
  const outline = $("outline"), key = JSON.stringify(state.sections);
  drawOutline();
  if (outline.dataset.key === key) return;
  outline.dataset.key = key;
  outline.querySelector("ol").replaceChildren(...state.sections.map((s) => make("li", {}, make("button", { onclick: () => goTo(s.start) },
    make("span", { className: "time", textContent: clock(s.start) }), make("span", {}, make("b", { textContent: s.title }), " ", make("small", { textContent: s.summary }))))));
}

// ---------- outline beside the transcript ----------
function drawOutline() {
  const some = state.sections.length > 0, open = some && localStorage.getItem("panel") !== "";
  $("show-outline").hidden = !some;
  $("outline").hidden = !open;
  $("show-outline").setAttribute("aria-pressed", String(open));
}
$("show-outline").onclick = () => { localStorage.setItem("panel", $("outline").hidden ? "outline" : ""); drawOutline(); };

// ---------- unclear words ----------
function drawFixes(check) {
  const unclear = state.lines.filter((l) => l.unclear).length, count = state.fixes.length, running = !!check?.running;
  $("check").hidden = !unclear && !running;
  if (running) label("check", "stop", "Stop check", "Stop checking unclear lines");
  else label("check", "check", `Check ${unclear}`, `Check ${unclear} unclear ${unclear === 1 ? "line" : "lines"}. Sends this lesson's title, these lines and the lines around them to Claude, which searches the web`);
  $("check").dataset.running = running ? "true" : "";
  const found = count ? `${count} suggested ${count === 1 ? "fix" : "fixes"}.` : "";
  const progress = running ? `Checking unclear words with Claude: ${check.done} of ${check.total} lines done.` : check?.message || "";
  $("review-text").textContent = `${progress} ${found}`.trim();
  $("review").hidden = !$("review-text").textContent;
  $("next-fix").hidden = $("accept-all").hidden = !count;
  const byLine = Map.groupBy(state.fixes, (f) => f.line_id);
  for (const [id, li] of rows) {
    li.classList.toggle("unclear", !!li.line.unclear);
    li.classList.toggle("checked", !!li.line.checked);
    const fixes = byLine.get(id) || [], key = fixes.map((f) => f.id).join();
    const old = li.querySelector(".fixes");
    if ((old?.dataset.key || "") === key) continue; // keeps the focus where it is
    old?.remove();
    if (!fixes.length) continue;
    const box = make("div", { className: "fixes" }, ...fixes.map(fixRow));
    box.dataset.key = key;
    li.append(box);
  }
}
function fixRow(fix) {
  const row = make("div", { className: "fix" }, make("b", { textContent: `${fix.wrong} → ${fix.right}` }), make("span", { lang: "en", textContent: fix.reason }));
  if (fix.source) row.append(make("a", { href: fix.source, target: "_blank", rel: "noreferrer", textContent: "Source" }));
  row.append(make("button", { textContent: "Accept", onclick: () => settle([fix.id], true) }), make("button", { textContent: "Reject", onclick: () => settle([fix.id], false) }));
  return row;
}
const settle = (ids, accept) => attempt(async () => {
  const id = state.id;
  await api(`/lessons/${id}/fixes`, "POST", { ids, accept });
  if (id === state.id) await reload();
})();
async function reload() { state.revision = ""; await refresh(); } // the lines themselves have changed
$("check").onclick = attempt(async () => {
  await api(`/lessons/${state.id}/check${$("check").dataset.running ? "/stop" : ""}`, "POST");
  await refresh();
});
$("accept-all").onclick = () => settle(state.fixes.map((f) => f.id), true);
let lastFix = null;
$("next-fix").onclick = () => {
  const ids = [...new Set(state.fixes.map((f) => f.line_id))];
  lastFix = ids[(ids.indexOf(lastFix) + 1) % ids.length];
  const line = rows.get(lastFix)?.line;
  if (line) goTo(line.start);
};

// ---------- transcript lines ----------
function lineRow(line) {
  const li = make("li", { className: line.source === "stt" ? "stt" : "" });
  const time = make("a", { className: "time", textContent: clock(line.start), target: "lesson-video", rel: "noreferrer",
    href: `https://www.youtube.com/watch?v=${state.id}&t=${Math.floor(line.start)}s`,
    title: state.embed ? "Play from here" : "Open YouTube at this moment" });
  time.onclick = (e) => {
    if (!state.player?.seekTo) return;
    e.preventDefault();
    state.touched = 0;
    state.player.seekTo(line.start, true);
    state.player.playVideo();
  };
  const text = make("span", { className: "text", textContent: shown(line) });
  li.append(time, text);
  li.onclick = (e) => { if (e.target.closest("a, button, textarea")) return;
    select(li, line);
    if (onlyFound() && getSelection().isCollapsed) { showAround(li); cueVideo(line.start); }
  };
  li.ondblclick = (e) => { if (e.target === text) edit(li, line); };
  li.line = line;
  return li;
}
function select(li, line) {
  const old = $("lines").querySelector(".selected");
  if (old === li) return;
  if (old) { old.classList.remove("selected"); old.querySelector(":scope > button")?.remove(); }
  li.classList.add("selected");
  if (!li.querySelector("textarea")) li.append(editButton(li, line));
}
const editButton = (li, line) => make("button", { textContent: "Edit", onclick: () => edit(li, line) });
let saving = null; // the correction that is being saved
function edit(li, line) {
  if (correcting) return attempt(async () => { await keepChanges(); if (correcting) correctLine(line.id); })();
  if (li.querySelector("textarea")) return;
  const text = li.querySelector(".text");
  li.querySelector(":scope > button")?.remove();
  const old = shown(line), readable = isSmooth() && line.smooth !== null && !line.edited;
  const box = make("textarea", { value: old, rows: 2 });
  box.setAttribute("aria-label", "Correct this line");
  const lesson = state.id;
  let closed = false;
  const close = (stay = true) => { // stay: the keyboard goes back to the lines, not to what was clicked
    closed = true;
    box.replaceWith(text);
    if (li.classList.contains("selected") && !li.querySelector(":scope > button")) li.append(editButton(li, line));
    if (stay) $("lines").focus({ preventScroll: true });
  };
  const save = async (stay) => {
    const value = box.value.replace(/\s+/g, " ").trim();
    if (value === old || (!value && !stay)) return close(stay);
    if (!value) return showError(new Error("A line can't be empty. Press Escape to keep the old text."));
    box.disabled = true;
    try {
      await api(`/lessons/${lesson}/lines/${line.id}`, "PATCH", { text: value, readable });
      line[readable ? "smooth" : "text"] = value;
      text.textContent = value;
      showError(null);
      close(stay);
      if (lesson === state.id) await reload();
    } catch (error) {
      if (!closed) { box.disabled = false; box.setAttribute("aria-invalid", "true"); if (stay) box.focus(); }
      setTimeout(() => showError(error), stay ? 0 : 400); // after the click that left the box, which clears old messages
    }
  };
  box.onkeydown = (e) => {
    if (e.isComposing) return; // Enter is finishing a Korean syllable
    if (e.key === "Escape") return close();
    if (e.key !== "Enter" || e.shiftKey) return;
    e.preventDefault();
    saving = save(true);
  };
  // A click elsewhere saves the line and closes it. Going to another window leaves it open.
  box.onblur = () => { if (!closed && !box.disabled && document.hasFocus()) saving = save(false); };
  text.replaceWith(box);
  box.focus();
}
function drawLines() {
  // Keep existing rows, so scrolling, selection and an open correction are undisturbed.
  const list = $("lines"), wanted = new Set(state.lines.map((l) => l.id));
  for (const [id, li] of rows) if (!wanted.has(id) && !li.querySelector("textarea")) { li.remove(); rows.delete(id); }
  let next = list.firstChild;
  for (const line of state.lines) {
    while (next && !wanted.has(next.line.id)) next = next.nextSibling;
    let li = rows.get(line.id);
    if (li) Object.assign(li.line, line);
    if (li && li === next) { next = next.nextSibling; continue; }
    if (!li) { li = lineRow(line); rows.set(line.id, li); }
    list.insertBefore(li, next);
  }
  find();
}
let around = false; // whether the lines between the found ones are shown too
const onlyFound = () => !around && $("find").value.trim() !== "";
function showAround(li) { // the line stays where it is, and the ones around it appear
  const top = li.getBoundingClientRect().top, keep = () => { $("lines").scrollTop += li.getBoundingClientRect().top - top; };
  state.jumped = Date.now();
  around = true;
  find();
  keep();
  requestAnimationFrame(() => { keep(); requestAnimationFrame(keep); }); // rows above now have real heights
  reach(li.line.start);
}
function find() {
  const query = $("find").value.trim();
  let count = 0;
  for (const li of rows.values()) {
    const text = li.querySelector(".text");
    if (!text) continue; // being corrected
    const words = shown(li.line);
    const match = words && (!query || words.toLowerCase().includes(query.toLowerCase()));
    li.hidden = around ? !words : !match;
    if (match) count++;
    if (query && match) text.replaceChildren(...highlighted(words, query));
    else if (text.childElementCount || text.textContent !== words) text.textContent = words;
  }
  $("found").textContent = query ? `${count} ${count === 1 ? "line" : "lines"}` : "";
  $("only-found").hidden = !query || !around || !count;
}
function lineAt(seconds) {
  let low = 0, high = state.lines.length;
  while (low < high) { const mid = (low + high) >> 1; if (state.lines[mid].start <= seconds) low = mid + 1; else high = mid; }
  return state.lines[Math.max(0, low - 1)];
}
function goTo(seconds) {
  let line = lineAt(seconds + 0.01), li = line && rows.get(line.id);
  if (!li) return;
  state.jumped = Date.now();
  reach(seconds);
  if (li.hidden) { around = true; find(); }
  while (li.hidden && li.nextSibling) li = li.nextSibling; // its text is part of another line
  line = li.line;
  li.scrollIntoView({ block: "center" });
  requestAnimationFrame(() => li.scrollIntoView({ block: "center" })); // rows above now have real heights
  select(li, line);
}

// ---------- correcting by ear ----------
const sound = $("sound");
let correcting = null; // { id, box, text, back, smooth }: the line that is open, and the lines before it
let soundEnd = 0;
function hear(line) {
  if (!state.audio) return;
  if (sound.dataset.id !== state.id) { sound.src = `/api/lessons/${state.id}/audio`; sound.dataset.id = state.id; }
  state.player?.pauseVideo?.();
  sound.currentTime = Math.max(0, line.start - 0.2);
  soundEnd = line.end + 0.3;
  sound.play().catch(() => {}); // another line was played meanwhile, or onerror tells
}
setInterval(() => { if (!sound.paused && sound.currentTime >= soundEnd) sound.pause(); }, 40);
sound.onerror = () => { if (sound.dataset.id) { delete sound.dataset.id; showError(new Error("This lesson's audio couldn't be played.")); } };
const onlyUnclear = () => $("correct-which").value === "unclear";
const isTodo = (line) => line.text && (onlyUnclear() ? line.unclear : !line.checked);
function drawCorrecting() {
  $("correct").hidden = !!correcting || !state.lines.length || $("original").checked;
  $("correcting").hidden = !correcting;
  $("hear").hidden = !state.audio;
  $("get-audio").hidden = !!state.audio;
  $("get-audio").disabled = !!state.task?.running || state.lesson?.status === "running";
  const checked = state.lines.filter((l) => l.checked).length, unclear = state.lines.filter((l) => l.unclear).length;
  $("correct-count").textContent = onlyUnclear() ? `${unclear} unclear left` : `${checked} of ${state.lines.length} checked`;
}
function closeLine() {
  sound.pause();
  correcting?.box?.replaceWith(correcting.text);
  if (correcting) correcting.box = null;
}
function correctLine(id, back = false) {
  const li = rows.get(id);
  if (!li || !correcting) return;
  if (!back && correcting.id && correcting.id !== id) correcting.back.push(correcting.id);
  closeLine();
  const { line } = li, text = li.querySelector(".text"), box = make("textarea", { value: line.text, rows: 2, onkeydown: correctKey });
  if (!text) return; // it is open for an ordinary correction
  box.setAttribute("aria-label", "What was said in this line");
  goTo(line.start);
  li.querySelector(":scope > button")?.remove();
  text.replaceWith(box);
  Object.assign(correcting, { id, box, text });
  box.focus({ preventScroll: true });
  hear(line);
}
async function nextLine() { // the first one after this that is still to do
  const at = state.lines.findIndex((l) => l.id === correcting.id), next = state.lines.slice(at + 1).find(isTodo);
  if (next) return correctLine(next.id);
  const unclear = onlyUnclear();
  await finishCorrecting();
  $("note").textContent = unclear ? "No unclear lines after this one." : "Every line after this one is checked.";
}
async function saveLine() {
  const { id, box } = correcting, video = state.id, value = box.value.replace(/\s+/g, " ").trim();
  if (!value) throw new Error("A line can't be empty. Press Alt+↓ to skip it.");
  if (box.disabled) return false;
  box.disabled = true;
  try { await api(`/lessons/${video}/lines/${id}/checked`, "PUT", { text: value }); } catch (e) { box.disabled = false; box.focus(); throw e; }
  if (video !== state.id) return false;
  for (const line of [state.lines.find((l) => l.id === id), rows.get(id)?.line]) {
    if (!line) continue;
    if (line.text !== value) Object.assign(line, { text: value, edited: true, smooth: null });
    Object.assign(line, { checked: true, unclear: false });
  }
  state.fixes = state.fixes.filter((f) => f.line_id !== id);
  const li = rows.get(id);
  if (correcting?.id === id && li) correcting.text.textContent = shown(li.line); // shown again when the box closes
  li?.querySelector(".fixes")?.remove();
  li?.classList.remove("unclear");
  li?.classList.add("checked");
  return correcting?.id === id;
}
async function keepChanges() { // before the open line closes in any other way than Enter
  const { id, box } = correcting ?? {}, value = box?.value.replace(/\s+/g, " ").trim();
  if (value && value !== rows.get(id).line.text) await saveLine();
}
const correctKey = (e) => {
  const { box, id, back } = correcting ?? {}, stop = () => { e.preventDefault(); e.stopPropagation(); };
  if (!box) return;
  if (e.altKey && e.key === "Enter") { stop(); return hear(rows.get(id).line); }
  if (e.isComposing) return; // the key is finishing a Korean syllable
  if (e.key === "Escape") { stop(); return finishCorrecting(); }
  const down = e.altKey && e.key === "ArrowDown", up = e.altKey && e.key === "ArrowUp";
  if (!down && !up && (e.key !== "Enter" || e.shiftKey)) return;
  stop();
  const changed = box.value.replace(/\s+/g, " ").trim() !== rows.get(id).line.text;
  attempt(async () => {
    if ((!down && !up || changed) && !await saveLine()) return;
    if (up) { if (back.length) correctLine(back.pop(), true); else correctLine(id, true); } else await nextLine();
    if (correcting) drawCorrecting();
  })();
};
function stopCorrecting() {
  if (!correcting) return;
  closeLine();
  const { smooth } = correcting;
  correcting = null;
  if (smooth) { $("smooth").checked = true; find(); }
  drawHeads();
  drawCorrecting();
  $("lines").focus({ preventScroll: true });
}
const finishCorrecting = attempt(async () => { await keepChanges(); stopCorrecting(); await reload(); });
$("correct").onclick = attempt(async () => {
  await saving;
  const open = $("lines").querySelector("textarea");
  if (open) { open.focus(); throw new Error("Finish the correction that is open first: Enter saves it, Escape cancels."); }
  const smooth = $("smooth").checked && isSmooth();
  if (smooth) $("smooth").checked = false; // what was said, not the readable version
  $("find").value = "";
  $("note").textContent = "";
  correcting = { id: null, box: null, text: null, back: [], smooth };
  find();
  drawHeads();
  drawCorrecting();
  startCorrecting();
});
function startCorrecting() { // at the line being read, or the next one to do
  const from = $("lines").querySelector(".selected")?.line.start ?? state.here;
  const line = state.lines.find((l) => l.start >= from - 0.01 && isTodo(l)) ?? state.lines.find(isTodo);
  if (line) return correctLine(line.id);
  stopCorrecting();
  $("note").textContent = onlyUnclear() ? "There are no unclear lines left." : "Every line is checked.";
}
$("correct-which").value = localStorage.getItem("correct-which") || "all";
$("correct-which").onchange = attempt(async () => {
  localStorage.setItem("correct-which", $("correct-which").value);
  await keepChanges();
  if (correcting) { drawCorrecting(); startCorrecting(); }
});
$("correct-done").onclick = finishCorrecting;
$("hear").onclick = () => { if (correcting?.id) { hear(rows.get(correcting.id).line); correcting.box?.focus({ preventScroll: true }); } };
$("get-audio").onclick = attempt(async () => { await api(`/lessons/${state.id}/audio`, "POST"); await refresh(); });

// ---------- work that leaves the transcript alone: getting audio, comparing ----------
function drawTask() {
  const { task } = state, comparing = task?.kind === "compare";
  $("task").hidden = !task || (!task.running && !task.message && !comparing);
  if ($("task").hidden) return;
  $("task-text").textContent = !task.running ? task.message || "The comparison is finished."
    : task.stopping ? "Stopping… This can take a few minutes while the current sentence finishes."
    : !comparing ? "Getting the audio…"
    : `Comparing. ${task.total ? `${Math.floor((task.done / task.total) * 100)}% done` : "Preparing"}${task.eta === null ? "" : `, about ${span(task.eta)} left`}…`;
  $("task-button").hidden = !task.running && !comparing;
  $("task-button").disabled = task.stopping;
  if (task.running) label("task-button", "stop", "Stop", comparing ? "Stop comparing. What is measured so far is kept" : "Stop getting the audio");
  else label("task-button", "chart", "Results", "Show the accuracy of each choice");
}
$("task-button").onclick = attempt(async () => {
  if (!state.task.running) return openAccuracy();
  await api(`/lessons/${state.id}/stop`, "POST");
  await refresh();
});
let measured = null;
const percentRight = (score) => score === null ? "–" : `${(score * 100).toFixed(1)}%`;
const QUALITY = { accurate: "Accurate and Best", fast: "Fast" };
async function openAccuracy() {
  const id = state.id, m = await api(`/lessons/${id}/accuracy`);
  if (id !== state.id) return;
  measured = m;
  const rowOf = (name, score, seconds, use) => make("tr", {}, make("td", { textContent: name }), make("td", { textContent: percentRight(score) }),
    make("td", { textContent: span(seconds) }), make("td", {}, ...(use ? [use] : [])));
  $("accuracy-text").textContent = m.seconds ? `You have checked ${span(m.seconds)} of speech without gaps.`
    : "Nothing to measure yet. Choose Correct, then Every line, and check at least one minute without skipping a line. About 10 minutes gives a result you can rely on.";
  $("accuracy-table").hidden = !m.seconds;
  $("accuracy-table").querySelector("tbody").replaceChildren(
    ...(m.before === null ? [] : [rowOf("The text before you checked it", m.before, m.seconds)]),
    ...(m.captions === null ? [] : [rowOf("YouTube's captions", m.captions, m.captions_seconds)]),
    ...m.trials.map((t) => {
      const inUse = (t.model === "fast") === (m.model === "fast") && t.terms === m.terms;
      const name = `${QUALITY[t.model]}, ${!t.terms ? "no course terms" : t.terms === m.terms ? "with course terms" : `with older terms (${t.terms.slice(0, 30)}…)`}`;
      return rowOf(name, t.score, t.seconds, inUse ? make("span", { className: "hint", textContent: "In use" })
        : make("button", { type: "button", textContent: "Use", title: "Recognize with this from now on", onclick: attempt(() => useChoice(t)) }));
    }));
  $("compare-choices").hidden = $("compare-hint").hidden = $("compare-time").hidden = $("compare-start").hidden = !m.seconds;
  $("plain-label").hidden = !m.terms;
  $("compare-hint").textContent = m.terms ? "Your lesson isn't changed."
    : "Your lesson isn't changed. This course has no course terms yet. Add them under Recognize to see how much they help.";
  compareTime();
  if (!$("accuracy").open) $("accuracy").showModal();
}
async function useChoice(t) {
  if (t.terms !== measured.terms && !confirm(t.terms ? "Your current course terms will be replaced by the older ones. Go on?" : "This removes the course terms of this course. Go on?")) return;
  await api(`/lessons/${state.id}/settings`, "PUT", { terms: t.terms, model: t.model === "accurate" && measured.model === "best" ? "best" : t.model });
  await openAccuracy();
}
const chosenModels = () => [...$("compare").querySelectorAll("[name=model]:checked")].map((x) => x.value);
function compareTime() {
  const { seconds, terms, speeds, trials } = measured, plain = terms && $("plain").checked;
  let left = 0;
  for (const model of chosenModels()) for (const t of plain ? [terms, ""] : [terms])
    left += Math.max(0, seconds - (trials.find((x) => x.model === model && x.terms === t)?.seconds ?? 0)) * speeds[model];
  $("compare-time").textContent = !chosenModels().length ? "Choose at least one quality." : left < 1 ? "These are measured already." : `Takes about ${span(left)}. You can close the window meanwhile.`;
  $("compare-start").disabled = left < 1 || !!state.task?.running || state.lesson.status === "running";
}
$("compare").onchange = compareTime;
$("open-accuracy").onclick = attempt(openAccuracy);
$("accuracy-close").onclick = () => $("accuracy").close();
$("compare").onsubmit = attempt(async () => {
  $("accuracy").close();
  await api(`/lessons/${state.id}/compare`, "POST", { models: chosenModels(), without_terms: $("plain").checked });
  await refresh();
});

// ---------- time bar ----------
const CLOSEST = 60; // seconds shown when zoomed in all the way
const STEPS = [5, 10, 30, 60, 300, 600, 1800, 3600];
const view = () => state.view ?? [0, state.lesson.duration];
const isZoomed = () => state.view !== null;
function setView(start, size) {
  const all = state.lesson.duration;
  size = Math.max(Math.min(CLOSEST, all), size);
  start = Math.max(0, Math.min(start, all - size));
  state.view = size >= all - 0.5 ? null : [start, start + size];
  drawStrip();
}
function zoom(factor, around) { // keeps `around` where it is on the bar
  const [a, b] = view(), size = Math.max(Math.min(CLOSEST, state.lesson.duration), Math.min(state.lesson.duration, (b - a) * factor));
  setView(around - (around - a) * (size / (b - a)), size);
}
function zoomBy(factor) { // around the line being read, when it can be seen
  const [a, b] = view();
  zoom(factor, state.here >= a && state.here <= b ? state.here : (a + b) / 2);
}
function reach(seconds) { // keep the line being read on a zoomed bar
  state.here = seconds;
  const [a, b] = view();
  if (isZoomed() && !drag && (seconds < a || seconds > b)) setView(seconds - (b - a) * 0.1, b - a); else drawHere();
}
function drawHere() {
  const [a, b] = view();
  $("strip-here").hidden = state.here < a || state.here > b;
  $("strip-here").style.left = `${((state.here - a) / (b - a)) * 100}%`;
}
function drawStrip() {
  if (!state.lesson) return;
  const [a, b] = view(), all = state.lesson.duration, percent = (t) => `${((t - a) / (b - a)) * 100}%`;
  const bars = (parts) => parts.filter(([from, to]) => to > a && from < b).map(([from, to]) => {
    const bar = make("i"); bar.style.left = percent(Math.max(a, from)); bar.style.width = `${((Math.min(b, to) - Math.max(a, from)) / (b - a)) * 100}%`; return bar;
  });
  $("strip-done").replaceChildren(...bars(state.lesson.recognized));
  $("strip-pauses").replaceChildren(...bars(state.breaks));
  $("strip-left").replaceChildren(...bars(state.lesson.pending));
  const room = Math.max(3, Math.floor(($("strip").clientWidth || 800) / 75)); // ticks that fit
  const step = STEPS.find((s) => (b - a) / s <= room) ?? 3600 * Math.ceil((b - a) / 3600 / room), ticks = [];
  for (let t = Math.ceil(a / step) * step; t < b - (b - a) * 0.03; t += step) {
    const tick = make("span", { textContent: step >= 3600 ? `${t / 3600} h` : step >= 60 ? clock(t).slice(0, -3) : clock(t) });
    tick.style.left = percent(t);
    ticks.push(tick);
  }
  $("strip-hours").replaceChildren(...ticks);
  $("overview").hidden = !isZoomed();
  $("overview-part").style.left = `${(a / all) * 100}%`;
  $("overview-part").style.width = `${((b - a) / all) * 100}%`;
  $("zoom-out").disabled = $("zoom-whole").disabled = !isZoomed();
  $("zoom-in").disabled = b - a <= CLOSEST;
  drawHere();
}
$("zoom-in").onclick = () => zoomBy(0.5);
$("zoom-out").onclick = () => zoomBy(2);
$("zoom-whole").onclick = () => setView(0, state.lesson.duration);
$("strip").addEventListener("wheel", (e) => {
  if (!state.lesson) return;
  e.preventDefault();
  const pixels = e.deltaMode ? 33 : 1, [a, b] = view(), across = e.shiftKey ? e.deltaX || e.deltaY : e.deltaX;
  if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) setView(a + (across * pixels / $("strip").clientWidth) * (b - a), b - a);
  else zoom(1.0025 ** (e.deltaY * pixels), stripTime(e));
}, { passive: false });
$("overview").onpointerdown = (e) => { $("overview").setPointerCapture(e.pointerId); moveOverview(e); };
$("overview").onpointermove = (e) => { if ($("overview").hasPointerCapture(e.pointerId)) moveOverview(e); };
function moveOverview(e) {
  const box = $("overview").getBoundingClientRect(), [a, b] = view();
  if (isZoomed()) setView(((e.clientX - box.left) / box.width) * state.lesson.duration - (b - a) / 2, b - a);
}
new ResizeObserver(drawStrip).observe($("strip"));

let drag = null;
const stripTime = (e) => {
  const box = $("strip").getBoundingClientRect(), [a, b] = view();
  return a + Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * (b - a);
};
$("strip").onpointerdown = (e) => {
  if (!state.lesson || e.button) return;
  $("strip").setPointerCapture(e.pointerId);
  drag = { x: e.clientX, from: stripTime(e) };
};
$("strip").onpointermove = (e) => {
  if (!state.lesson) return;
  $("strip").title = clock(stripTime(e));
  if (!drag || Math.abs(e.clientX - drag.x) < 5) return;
  const [from, to] = [drag.from, stripTime(e)].sort((x, y) => x - y), [a, b] = view();
  $("strip").title = `${clock(from)}–${clock(to)}`;
  $("strip-drag").hidden = false;
  $("strip-drag").style.left = `${((from - a) / (b - a)) * 100}%`;
  $("strip-drag").style.width = `${((to - from) / (b - a)) * 100}%`;
};
$("strip").onpointerup = (e) => {
  if (!drag) return;
  const { from, x } = drag, to = stripTime(e);
  drag = null;
  $("strip-drag").hidden = true;
  if (Math.abs(e.clientX - x) < 5) return goTo(to);
  if (!$("recognize").disabled) openDialog(Math.min(from, to), Math.max(from, to));
};
$("strip").onpointercancel = () => { drag = null; $("strip-drag").hidden = true; };
let marking = false;
$("lines").onscroll = () => {
  if (marking) return;
  marking = true;
  requestAnimationFrame(() => {
    marking = false;
    if (Date.now() - state.jumped < 600) return; // the chosen moment is marked already
    const box = $("lines").getBoundingClientRect();
    const li = document.elementFromPoint(box.left + 20, box.top + 12)?.closest("#lines li");
    if (li && state.lesson) reach(li.line.start);
  });
};
for (const type of ["wheel", "touchmove", "pointerdown"]) $("lines").addEventListener(type, () => { state.touched = Date.now(); }, { passive: true });

// ---------- recognizing a part ----------
function estimate() {
  const a = parseClock($("from").value), b = parseClock($("to").value), end = Math.floor(state.lesson.duration);
  const problem = Number.isNaN(a) || Number.isNaN(b) ? "Write times like 1:20:00."
    : b <= a ? "The end must be after the start."
    : b > end ? `This lesson ends at ${clock(end)}.` : "";
  const done = state.lesson.recognized.reduce((n, [x, y]) => n + Math.max(0, Math.min(b, y) - Math.max(a, x)), 0), left = b - a - done > 1 ? b - a - done : 0; // 0: all of it is done again
  const speed = state.settings.speeds[$("part").elements.model.value];
  $("estimate").textContent = problem || `${left < b - a && left ? `${span(left)} of this isn't recognized yet, and` : `${span(b - a)} of speech`} takes about ${span((left || b - a) * speed)} on this computer.`;
  $("begin").disabled = Boolean(problem);
  return [a, b];
}
async function openDialog(from, to) {
  const lesson = state.id;
  try { state.settings = await api(`/lessons/${lesson}/settings`); } catch (e) { return showError(e); }
  if (lesson !== state.id) return;
  $("from").value = clock(from);
  $("to").value = clock(to);
  $("terms").value = state.settings.terms;
  $("part").elements.model.value = state.settings.model;
  $("suggest-error").hidden = true;
  state.queue = await api("/queue");
  $("begin").textContent = state.queue.busy ? "Add to the waiting list" : "Start recognizing";
  estimate();
  $("dialog").showModal();
}
$("recognize").onclick = () => {
  const chosen = $("lines").querySelector(".selected")?.line.start, left = state.lesson.pending[0];
  if (chosen === undefined && left) return openDialog(left[0], left[1]); // where it was stopped
  const from = chosen ?? 0;
  openDialog(from, Math.min(from + 600, state.lesson.duration));
};
$("whole").onclick = () => { $("from").value = clock(0); $("to").value = clock(state.lesson.duration); estimate(); };
$("part").oninput = estimate;
$("suggest").onclick = async () => {
  const id = state.id, button = $("suggest");
  button.disabled = true;
  button.textContent = "Searching…";
  $("suggest-error").hidden = true;
  try {
    const { terms } = await api(`/lessons/${id}/suggest-terms`, "POST");
    if (id !== state.id) return;
    const all = [...$("terms").value.split(","), ...terms].map((t) => t.trim()).filter(Boolean);
    $("terms").value = [...new Set(all)].join(", ");
  } catch (e) { $("suggest-error").textContent = e.message; $("suggest-error").hidden = false; }
  finally { button.disabled = false; button.textContent = "Suggest terms"; }
};
$("cancel").onclick = () => $("dialog").close();
$("part").onsubmit = attempt(async () => {
  const id = state.id, [start, end] = estimate();
  if ($("begin").disabled) return;
  $("dialog").close();
  await api(`/lessons/${id}/settings`, "PUT", { terms: $("terms").value, model: $("part").elements.model.value });
  const whole = end === Math.floor(state.lesson.duration);
  const part = { start, end: whole ? state.lesson.duration : end };
  try { await api(`/lessons/${id}/recognize`, "POST", part); } catch (e) {
    if (e.code !== "has_corrections" && e.code !== "already_done") throw e;
    if (!confirm(e.message)) return;
    await api(`/lessons/${id}/recognize`, "POST", { ...part, replace: true });
  }
  if (id !== state.id) return;
  $("original").checked = false;
  await Promise.all([refresh(), refreshLessons()]);
  goTo(start);
});
$("job-button").onclick = attempt(async () => {
  await api(`/lessons/${state.id}/${state.lesson.status === "running" ? "stop" : "resume"}`, "POST");
  await Promise.all([refresh(), refreshLessons()]);
});

// ---------- video ----------
let youtubeApi;
function loadYouTubeApi() {
  return youtubeApi ??= new Promise((resolve, reject) => {
    window.onYouTubeIframeAPIReady = resolve;
    const script = make("script", { src: "https://www.youtube.com/iframe_api" });
    script.onerror = () => { youtubeApi = null; reject(); };
    document.head.append(script);
  });
}
function cueVideo(seconds) { // moves the video there, and lets it play only if it was playing
  const { player } = state;
  if (!player?.getPlayerState) return;
  if ([1, 2, 3].includes(player.getPlayerState())) player.seekTo(seconds, true);
  else player.cueVideoById({ videoId: state.id, startSeconds: seconds });
}
async function openPlayer(id, at = null) {
  const visit = state.visit;
  try { await loadYouTubeApi(); } catch { return; } // offline: the transcript still works
  if (visit !== state.visit) return;
  $("video").hidden = false;
  state.embed = true;
  state.player = new YT.Player("player", { videoId: id, playerVars: { start: Math.floor(at ?? 0) }, events: { onError: () => { if (visit === state.visit) closePlayer(); } } });
}
function closePlayer() {
  try { state.player?.destroy?.(); } catch { /* it never finished loading */ }
  state.player = null;
  state.embed = false;
  $("video").hidden = true;
  $("video").replaceChildren(make("div", { id: "player" }));
}
let now = null;
setInterval(() => {
  const seconds = state.player?.getCurrentTime?.();
  const line = seconds > 0 && state.lines.length ? lineAt(seconds) : null;
  const li = line ? rows.get(line.id) : null;
  if (li === now) return;
  now?.classList.remove("now");
  li?.classList.add("now");
  now = li;
  if (li && ui("follow") === "on" && Date.now() - state.touched > 5000) li.scrollIntoView({ block: "center" });
}, 250);

// ---------- search and adding ----------
let searchTimer, searchCount = 0;
async function search() {
  const query = $("search").value.trim(), count = ++searchCount;
  if (!query) return location.hash && state.id ? show("lesson") : showHome();
  const hits = await api(`/search?q=${encodeURIComponent(query)}`);
  if (count !== searchCount) return;
  $("results-title").textContent = !hits.length ? `No lesson contains “${query}”`
    : hits.length === 200 ? `First 200 lines with “${query}”` : `${hits.length} ${hits.length === 1 ? "line" : "lines"} with “${query}”`;
  const out = [];
  let lesson;
  for (const hit of hits) {
    if (hit.video_id !== lesson) { lesson = hit.video_id; out.push(make("h3", { textContent: hit.title })); }
    const text = make("span", { lang: "ko" }, ...highlighted(hit.line.text, query));
    out.push(make("button", { onclick: () => openHit(hit, query) }, make("span", { className: "time", textContent: clock(hit.line.start) }), text));
  }
  $("hits").replaceChildren(...out);
  show("results");
}
const openHit = (hit, query) => attempt(async () => {
  if (state.id === hit.video_id && state.lesson) {
    if (!location.hash) history.pushState(null, "", `#${hit.video_id}`); // from the opening page
    $("original").checked = false;
    show("lesson");
    await refresh();
    cueVideo(hit.line.start);
  } else {
    history.pushState(null, "", `#${hit.video_id}`);
    await openLesson(hit.video_id, hit.line.start);
    if (state.id !== hit.video_id) return;
  }
  $("find").value = query; // marks the words in the lesson
  around = true;
  find();
  goTo(hit.line.start);
})();
$("search").onclick = attempt(async () => { if ($("search").value.trim() && $("results").hidden) await search(); }); // back to the results
$("search").oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(attempt(search), 250); };
$("find").oninput = () => { around = false; find(); };
$("only-found").onclick = () => { around = false; find(); $("lines").querySelector(".selected")?.scrollIntoView({ block: "center" }); };
$("original").onchange = attempt(refresh);
async function addLink(url) {
  const { video_id, warning } = await api("/links", "POST", { url });
  $("url").value = $("search").value = "";
  await refreshLessons();
  if (location.hash !== `#${video_id}`) history.pushState(null, "", `#${video_id}`); // unlike setting the hash, keeps the warning
  await openLesson(video_id);
  if (warning) showError(new Error(warning));
}
$("add").onsubmit = attempt(async () => {
  const button = $("add").querySelector("button"), name = button.querySelector("span");
  button.disabled = true;
  name.textContent = "Adding…";
  try { await addLink($("url").value); } finally { button.disabled = false; name.textContent = "Add"; }
});
window.onhashchange = attempt(async () => {
  const id = location.hash.slice(1);
  if (id) { $("search").value = ""; await openLesson(id); } else await showHome();
});
// ---------- settings ----------
let behind = "lesson"; // what the settings cover
async function openSettings() {
  if (!$("settings").hidden) return closeSettings();
  behind = ["home", "results", "lesson"].find((id) => !$(id).hidden) ?? "home";
  show("settings");
  $("settings-title").parentElement.querySelector("button").focus();
  showNotes(await api("/notes"));
  const fonts = await api("/fonts");
  for (const id of ["ui-font", "ui-text-font"]) for (const font of fonts) if (![...$(id).options].some((o) => o.value === font)) $(id).add(new Option(font));
}
function closeSettings() { show(behind); if (behind === "home") drawHome().catch(showError); drawStrip(); $("open-settings").focus(); }
function changed() {
  applyTheme();
  applyUi();
  showUi();
  if (!state.lesson) return;
  if (ui("video") === "off") closePlayer(); else if (!state.player && state.lesson.embeddable) openPlayer(state.id);
}
$("ui").oninput = (e) => {
  const { id, type, checked, value } = e.target;
  localStorage.setItem(id, type === "checkbox" ? (checked ? "on" : "off") : value);
  changed();
};
$("ui").onsubmit = (e) => e.preventDefault();
$("ui-reset").onclick = () => {
  for (const key of ["theme-mode", "theme-light", "theme-dark", ...Object.keys(UI).map((name) => `ui-${name}`)]) localStorage.removeItem(key);
  localStorage.removeItem("shortcuts");
  showThemes();
  showKeys();
  tell("");
  changed();
};
function showNotes({ on, folder, in_folders, error, kept }) {
  $("notes-in-folders").checked = in_folders;
  $("notes-on").checked = on;
  $("notes-folder").value = folder;
  $("notes-text").textContent = error || (!on ? "Files that are already there stay."
    : kept.length ? `Not updated, because the file was changed outside this app: ${kept.join(", ")}. Move or rename that file to get a new one.`
    : "Files are updated when a lesson changes. A file you change yourself is left alone.");
}
$("notes").onchange = attempt(async () => showNotes(await api("/notes", "PUT", { on: $("notes-on").checked, folder: $("notes-folder").value, in_folders: $("notes-in-folders").checked })));
$("notes").onsubmit = (e) => { e.preventDefault(); $("notes-folder").blur(); };
$("open-settings").onclick = attempt(openSettings);
$("open-about").onclick = attempt(async () => {
  $("about").showModal();
  $("about-version").textContent = (await api("/about")).version;
});
$("settings-done").onclick = closeSettings;
$("settings").onkeydown = (e) => { if (e.key === "Escape") closeSettings(); };
$("sidebar").onclick = () => { localStorage.setItem("ui-sidebar", ui("sidebar") === "on" ? "off" : "on"); changed(); };
showThemes();
showUi();
showKeys();
addEventListener("storage", showKeys); // another window changed them
new EventSource("/api/alive"); // the desktop app quits once no page is connected
attempt(async () => {
  const lessons = await refreshLessons();
  const id = location.hash.slice(1); // a page that is loaded again stays where it was
  if (lessons.some((l) => l.video_id === id)) await openLesson(id); else await showHome();
})();
